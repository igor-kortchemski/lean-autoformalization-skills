#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The readings to take before a wave of launches, in one command: each pool's room, this machine's workers, idle channels.

Run it at setup and before each wave (the profile's checklist) and act on its last lines. Use
`--pools` with no names for local counts only, or list the configured pools, such as `--pools codex`.
With the option omitted, all quota readers are enabled. It calls no model:
- Open Math OS: the team's weekly quota, through the bundled `openmathos_quota.py` (needs the Platform key);
- Codex: each account of the accounts file, or the default login, through the bundled `codex_quota.py`;
- Claude worker accounts: the `claude-workers` launcher's `state`, when it is installed (cached readings: their
  date is shown), and its API pools, billed per token: the money left of each month's budget;
- Gemini: the pool's weekly and five-hour windows, through `agy usage --json`, when `agy` is installed;
then counts on this machine, from every campaign, the Codex workers (Kimi through Open Math OS, or on a Codex
account), the Claude workers, the Gemini workers of `gemini_worker.py`, the Lean processes and the VM slots of runs not known to have finished, and names
the channels that have room and run nothing, the compiling-worker places left under the machine cap (none while
the Lean processes running reach `--lean-cap`, since editors, reviewers and the coordinator's builds compile too),
and where an overflow goes. Room is in percentage points above the pool's floor. When `ps` or `pgrep` fails,
those counts are "unknown", never zero, and no compile place is advised.

With `--plan PLAN`, it lists the work in flight in `--project` (default: the current directory): attempt folders
under `.orchestration` with no `exit-status` (running or interrupted, from their `process.json`, as
`codex_worker.py status` decides) and those that finished after the plan's last modification, VM run folders
whose `usage.json` is missing or not complete or whose `run.json` awaits a follow-up, and the other Git worktrees
with commits not merged into the current branch or with uncommitted or untracked files (workers never commit);
then those whose folder path, task name, worktree or branch name does not appear in the plan's text, since a
resumption or a compaction keeps only what the plan names. It gives no "ready" verdict: a name in the plan does
not show that the plan says enough.

The coordinator's own Claude account is not read here: `claude -p /usage` gives it (no model call). Advisory:
it always exits with 0.
"""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CLAUDE_FLOORS = {"five_hour": 5, "seven_day": 10}
CODEX_FLOORS = {"five-hour": 5, "weekly": 10}
QUOTA_POOLS = ("open-math-os", "codex", "claude-workers", "gemini")
STALE_HOURS = 12  # a cached Claude-worker reading older than this is shown, not used


def sibling(name):
    """A script of this folder, loaded as a module (run as `python3 -I`, the folder is not on sys.path)."""
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def run_json(command, timeout):
    """(parsed JSON, None), or (None, a short error)."""
    try:
        found = subprocess.run(command, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, str(error)[:160]
    try:
        return json.loads(found.stdout), None
    except ValueError:
        return None, (found.stderr.strip() or found.stdout.strip() or f"exit {found.returncode}")[:160]


def open_math(floor):
    data, error = run_json([sys.executable, "-I", str(HERE / "openmathos_quota.py"), "--json"], 60)
    if error:
        return {"error": error}
    week = [w for w in data.get("windows", []) if w.get("window") == "weekly"]
    try:
        left = float(week[0]["remaining_percent_exact"])
    except (IndexError, KeyError, TypeError, ValueError):
        return {"error": "no readable weekly window"}
    return {"remaining_percent": round(left, 1), "room": round(left - floor, 1), "resets_at": week[0].get("resets_at")}


def gemini(agy, floor_weekly, floor_five_hour):
    """The Gemini pool from `agy usage --json`: percent left of each window and the room above the floors."""
    try:
        found = subprocess.run([agy, "usage", "--json"], capture_output=True, text=True, timeout=60,
                               stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return {"absent": True}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"error": str(error)[:160]}
    try:
        text = json.loads(found.stdout).get("response", "")
    except ValueError:
        text = found.stdout
    windows = dict(re.findall(r"^Gemini Models\t(Weekly|Five Hour) Limit Remaining\t(\d+(?:\.\d+)?)%", text, re.M))
    if found.returncode != 0 or set(windows) != {"Weekly", "Five Hour"}:
        return {"error": (found.stderr.strip() or text.strip() or f"exit {found.returncode}")[:160]}
    weekly, five = float(windows["Weekly"]), float(windows["Five Hour"])
    return {"weekly": weekly, "five_hour": five,
            "room": round(min(weekly - floor_weekly, five - floor_five_hour), 1)}


def codex_room(report, floors):
    windows = [w for limit in report.get("limits", []) for w in limit.get("windows", [])]
    rooms = [w["remaining_percent"] - floors.get(w["window"], 0) for w in windows
             if w.get("remaining_percent") is not None]
    return (min(rooms) if rooms else None), bool(report.get("server_block"))


def codex(accounts, codex_bin):
    script = str(HERE / "codex_quota.py")
    if Path(accounts).expanduser().is_file():
        data, error = run_json([sys.executable, "-I", script, "--all", "--json", "--accounts", accounts,
                                "--codex", codex_bin], 300)
        if error:
            return [{"name": "accounts file", "error": error}]
        floors, rows = data.get("floor_percent") or CODEX_FLOORS, []
        for account in data.get("accounts", []):
            if account.get("error") or not account.get("reading"):
                rows.append({"name": account.get("name"), "error": account.get("error", "unreadable")})
                continue
            room, block = codex_room(account["reading"], floors)
            rows.append({"name": account["name"], "room": room, "server_block": block})
        return rows
    data, error = run_json([sys.executable, "-I", script, "--json", "--codex", codex_bin], 120)
    if error:
        return [{"name": "default login", "error": error}]
    room, block = codex_room(data, CODEX_FLOORS)
    return [{"name": "default login", "room": room, "server_block": block}]


def claude_workers(launcher):
    path = Path(launcher).expanduser()
    if not path.is_file():
        return []  # the claude-workers skill is not installed
    data, error = run_json([sys.executable, "-I", str(path), "state"], 60)
    if error:
        return [{"name": "claude-workers", "error": error}]
    rows = []
    for name, account in (data.get("accounts") or {}).items():
        if account.get("kind") == "api":  # billed per token, used only when no subscription account can take a worker
            rows.append({"name": name, "kind": "api", "left_usd": account.get("left_usd"),
                         "budget_usd": account.get("monthly_budget_usd"), "enabled": account.get("enabled", True),
                         "active": account.get("active", 0), "ceiling": account.get("ceiling"),
                         "blocked": name in (account.get("blocks") or {})})
            continue
        quota = account.get("quota") or {}
        rooms = [100 * (1 - w["utilization"]) - CLAUDE_FLOORS[k] for k, w in (quota.get("windows") or {}).items()
                 if k in CLAUDE_FLOORS and isinstance(w, dict) and w.get("utilization") is not None]
        # The launcher itself never sends work to the coordinator's own organization; `state` does not say
        # which account that is, so no note relies on it.
        rows.append({"name": name, "room": round(min(rooms), 1) if rooms else None,
                     "observed_at": quota.get("observed_at"), "stale": stale(quota.get("observed_at")),
                     "active": account.get("active", 0), "ceiling": account.get("ceiling"),
                     "blocked": name in (account.get("blocks") or {}),
                     # The launcher's own verdict: a window at its floor holds until it resets.
                     "below_floor": account.get("below_floor")})
    return rows


def stale(observed_at, hours=STALE_HOURS):
    """True when a cached reading is older than HOURS, or has no readable date."""
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(observed_at)
    except (TypeError, ValueError):
        return True
    return age.total_seconds() > hours * 3600


def parse_ps(text):
    """Workers by kind, from `ps -axo pgid=,command=`: one per process group."""
    groups = {}
    for line in text.splitlines():
        pgid, _, command = line.strip().partition(" ")
        if "codex exec" in command and "--output-last-message" in command:
            groups[pgid] = ("kimi" if 'model_provider="openmathos"' in command else "codex",
                            "read-only" not in command)
        elif re.search(r"(^|/)agy -p ", command) and "--log-file" in command:  # gemini_worker.py
            groups[pgid] = ("gemini", "--mode accept-edits" in command)
        elif "claude -p" in command and "--restricted" in command:
            tools = command.split("--tools", 1)[1].split()[0] if "--tools " in command else ""
            groups.setdefault(pgid, ("claude", "Bash" in tools))
    counts = {"kimi": 0, "codex": 0, "claude": 0, "gemini": 0, "compiling": 0}
    for kind, compiles in groups.values():
        counts[kind] += 1
        counts["compiling"] += compiles
    return counts


def machine():
    """Workers by kind and Lean processes on this machine; None (unknown) where `ps` or `pgrep` failed."""
    counts = dict.fromkeys(("kimi", "codex", "claude", "gemini", "compiling", "lean"))
    try:
        found = subprocess.run(["ps", "-axo", "pgid=,command="], capture_output=True, text=True)
        if found.returncode == 0:
            counts.update(parse_ps(found.stdout))
        lean = subprocess.run(["pgrep", "-x", "lean"], capture_output=True, text=True)
        if lean.returncode in (0, 1):  # pgrep exits with 1 when no process matches
            counts["lean"] = len(lean.stdout.split())
    except OSError:
        pass
    return counts


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def live_slots(slots_dir):
    """VM slot files whose run is not known to have finished locally (read only: `vm_worker.py` prunes them)."""
    live = 0
    for slot in Path(slots_dir).expanduser().glob("*.json"):
        run_dir = (read_json(slot) or {}).get("run_dir")
        run = read_json(Path(run_dir) / "run.json") if run_dir else None
        usage = read_json(Path(run_dir) / "usage.json") if run_dir else None
        done = (isinstance(run, dict) and not run.get("awaiting_follow_up") and isinstance(usage, dict)
                and usage.get("complete"))
        live += not done
    return live


def in_flight(root, since=None):
    """(what, names) for each piece of work in flight under ROOT, and what could not be read.

    With SINCE (the plan's modification time), an attempt that finished after it is listed with no name, since
    the plan cannot yet record what became of it."""
    items, unread, codex_worker = [], [], sibling("codex_worker")
    for parent, dirs, files in os.walk(root / ".orchestration"):
        dirs[:] = sorted(d for d in dirs if d not in (".git", ".lake"))
        here = Path(parent)
        where = str(here.relative_to(root))
        if re.fullmatch(r"attempt-\d+", here.name):
            dirs[:] = []
            if "exit-status" not in files:
                try:
                    state = codex_worker.inspect(here)[1]["state"]
                except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
                    state = f"unverified ({error})"
                items.append((f"Codex attempt {where}: {state}", [where, here.parent.name]))
            elif since is not None and (here / "exit-status").stat().st_mtime > since:
                code = (here / "exit-status").read_text().strip()
                items.append((f"Codex attempt {where}: finished (exit {code}) after the plan's last update; record "
                              f"what became of it", []))
        elif "run.json" in files:
            run, usage = read_json(here / "run.json") or {}, read_json(here / "usage.json")
            why = ("awaits a follow-up" if run.get("awaiting_follow_up") else "no usage.json" if usage is None
                   else None if usage.get("complete") else "usage.json not complete")
            if why:
                items.append((f"VM run {where}: {why}", [where]))
    try:
        listing = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True,
                                 text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return items, unread + ["Git worktrees not read (not a Git repository?)"]
    for block in listing.split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        path, branch = fields.get("worktree"), fields.get("branch", "").removeprefix("refs/heads/")
        if not path or Path(path).resolve() == root.resolve():
            continue  # the project's own checkout: the coordinator's work in progress
        ahead = subprocess.run(["git", "-C", str(root), "rev-list", "--count", f"HEAD..refs/heads/{branch}"],
                               capture_output=True, text=True).stdout.strip() if branch else ""
        # Workers never commit: a finished worker's changes are uncommitted files in its worktree.
        dirty = subprocess.run(["git", "-C", path, "status", "--porcelain"], capture_output=True, text=True)
        changed = len(dirty.stdout.splitlines()) if dirty.returncode == 0 else None
        why = [f"{ahead} commits not merged into the current branch"] if ahead not in ("", "0") else []
        why += ([f"{changed} uncommitted or untracked files"] if changed else
                ["status unreadable"] if changed is None and Path(path).is_dir() else [])
        if why:
            items.append((f"worktree {path}" + (f", branch {branch}" if branch else "") + ": " + "; ".join(why),
                          [n for n in (branch, path, Path(path).name) if n]))
    return items, unread


def plan_check(root, plan):
    """The work in flight under ROOT, each marked by whether one of its names appears in the plan's text."""
    try:
        text, since = plan.read_text(encoding="utf-8", errors="replace"), plan.stat().st_mtime
    except OSError:
        text, since = "", None
    items, unread = in_flight(root, since)
    if since is None:
        unread = unread + [f"plan {plan} unreadable: nothing counts as named"]
    return {"project": str(root), "plan": str(plan), "unread": unread,
            "in_flight": [{"what": what, "named": any(name in text for name in names)} for what, names in items]}


def env_int(name, default):
    """A positive integer from the environment (a machine's own setting), else the default."""
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value > 0 else default


def notes(r, cap, vm_cap, lean_cap=4, gemini_max=2):
    """What the readings say for this wave, most important first."""
    out, om, here = [], r["open_math"], r["machine"]
    gem = r.get("gemini", {"absent": True})
    best = max((a["room"] for a in r["codex"] if a.get("room") is not None and not a.get("server_block")),
               default=None)
    if "error" in om:
        out.append(f"Open Math OS quota unreadable ({om['error']}): no Kimi launch until a reading; its work "
                   f"waits, on no other route")
    elif "room" in om and om["room"] <= 0:
        reset = f" ({om['resets_at']})" if om.get("resets_at") else ""
        out.append(f"Open Math OS is at or below its floor: launch no Kimi worker; running ones finish (stopped "
                   f"below 2%); its work waits for the reset{reset}, on no other route")
    elif "room" in om:
        out.append(f"Open Math OS is above its floor ({om['room']} points; best Codex account: {best}); "
                   f"use only the routes chosen in the plan")
        if here["kimi"] == 0 and r["vm_slots"] == 0:
            out.append("no Kimi worker is running (none through Codex, no VM slot held): Open Math OS is idle")
    readable = [a for a in r["codex"] if a.get("room") is not None]
    if readable and len(readable) == len(r["codex"]) and all(a["room"] < 0 or a["server_block"] for a in readable):
        out.append("every Codex account is below a floor or blocked: no Luna, Sol or Astra"
                   + ("; routine nodes may go to Gemini Neon high, hard nodes to Gemini Carbon high, and GPT's "
                      "reviews to a read-only Gemini (gemini_worker.py)" if gem.get("room", 0) > 0 else ""))
    if "error" in gem:
        out.append(f"Gemini pool unreadable ({gem['error']}): no Gemini launch until a reading")
    elif "room" in gem and gem["room"] <= 0:
        out.append(f"Gemini pool at or below its floor ({gem['weekly']}% of the week, {gem['five_hour']}% of five "
                   f"hours left): launch no Gemini worker")
    elif "room" in gem and (here.get("gemini") or 0) >= gemini_max:
        out.append(f"{here['gemini']} Gemini workers running, the most allowed at once ({gemini_max}): no new one")
    for a in r["claude_workers"]:
        if a.get("room") and a["room"] > 0 and not a.get("stale") and not a.get("active") \
                and not a.get("blocked"):
            out.append(f"Claude worker account {a['name']} has room ({a['room']} points, reading of "
                       f"{a['observed_at']}) and runs nothing: long Claude batches can go there")
    subscriptions = [a for a in r["claude_workers"] if a.get("kind") != "api" and "error" not in a]
    pools = [a for a in r["claude_workers"] if a.get("kind") == "api"]
    usable = [a for a in pools if a.get("enabled") and not a.get("blocked") and (a.get("left_usd") or 0) >= 1]
    if pools and subscriptions and all(a.get("blocked") or a.get("below_floor") for a in subscriptions):
        if usable:
            out.append("every Claude worker account is blocked or below a floor: Claude worker launches go to the "
                       "API pools, billed per token (" + "; ".join(f"{a['name']} {a['left_usd']} USD left"
                                                               for a in usable)
                       + "); pass --no-api to wait for an account instead")
        else:
            out.append("every Claude worker account is blocked or below a floor, and no API pool can take a worker: "
                       "no Claude worker now")
    for a in pools:
        if a.get("blocked"):
            out.append(f"API pool {a['name']} is blocked: once its key or credit is fixed, `claude_worker.py doctor` "
                       f"clears it")
        elif a.get("enabled") and (a.get("left_usd") or 0) < 1:
            out.append(f"API pool {a['name']} has used its monthly budget ({a['budget_usd']} USD)")
    overflow = "wait for a place or use a configured worker node"
    if om.get("room", 0) > 0:
        overflow += f"; a configured VM has {max(vm_cap - r['vm_slots'], 0)} of {vm_cap} slots free for short tasks"
    if here["compiling"] is None:
        out.append("this machine's worker count is unknown (`ps` failed): no free compile place can be "
                   "advised; count the running workers before launching")
    elif here["compiling"] >= cap:
        out.append(f"machine cap reached ({here['compiling']} of {cap} compiling workers): {overflow}")
    elif here["lean"] is not None and here["lean"] >= lean_cap:
        # Editors, native reviewers and the coordinator's own builds compile too, outside the worker count.
        out.append(f"Lean cap reached ({here['lean']} of {lean_cap} Lean processes) although "
                   f"{cap - here['compiling']} of {cap} worker places are free: start no compiling worker now; "
                   f"go through the build gate where there is one, or {overflow}")
    else:
        out.append(f"{cap - here['compiling']} of {cap} compiling-worker places free, "
                   f"{'unknown' if here['lean'] is None else here['lean']} of {lean_cap} Lean processes running")
    missing = [item["what"] for item in r.get("in_flight", []) if not item["named"]]
    if missing:
        out.append(f"missing from the plan ({len(missing)}): {'; '.join(missing)}. Record each one's task, "
                   f"location and next action in the plan: a resumption or a compaction keeps only what it names")
    return out


def check(args):
    r = {"observed_at": datetime.now().astimezone().isoformat(timespec="minutes"),
         "open_math": open_math(args.open_math_floor) if "open-math-os" in args.pools else {"absent": True},
         "codex": codex(args.accounts, args.codex) if "codex" in args.pools else [],
         "claude_workers": claude_workers(args.claude_workers) if "claude-workers" in args.pools else [],
         "machine": machine(), "vm_slots": live_slots(args.slots_dir),
         "gemini": gemini(args.agy, args.gemini_floor_weekly, args.gemini_floor_five_hour)
         if "gemini" in args.pools else {"absent": True}}
    if args.plan:
        r.update(plan_check(Path(args.project).resolve(), Path(args.plan)))
    r["notes"] = notes(r, args.cap, args.vm_cap, args.lean_cap, args.gemini_max)
    return r


def known(count):
    return "unknown" if count is None else count


def show(r, cap, vm_cap):
    om = r["open_math"]
    print(f"Wave check, {r['observed_at']} (room: points above each pool's floor)")
    if not om.get("absent"):
        print("Open Math OS: " + (f"{om['remaining_percent']}% of the week left, room {om['room']}"
                                  if "room" in om else f"unreadable ({om['error']})"))
    if r["codex"]:
        print("Codex: " + "; ".join(f"{a['name']} " + (f"unreadable ({a['error']})" if "error" in a else
                                                        f"room {a['room']}" + (" SERVER BLOCK" if a["server_block"] else ""))
                                    for a in r["codex"]))
    accounts = [a for a in r["claude_workers"] if a.get("kind") != "api"]
    pools = [a for a in r["claude_workers"] if a.get("kind") == "api"]
    if accounts:
        print("Claude workers: " + "; ".join(
            f"{a['name']} " + (f"unreadable ({a['error']})" if "error" in a else
                               f"room {a['room']} ({'STALE ' if a['stale'] else ''}reading of {a['observed_at']}), "
                               f"{a['active']} of {a['ceiling']} running"
                               + (", BELOW ITS FLOOR" if a.get("below_floor") else "")
                               + (", BLOCKED" if a["blocked"] else ""))
            for a in accounts))
    if pools:
        print("Claude API pools (fallback, billed per token): " + "; ".join(
            f"{a['name']} {a['left_usd']} of {a['budget_usd']} USD left this month, "
            f"{a['active']} of {a['ceiling']} running"
            + ("" if a["enabled"] else ", DISABLED") + (", BLOCKED" if a["blocked"] else "")
            for a in pools))
    gem = r.get("gemini", {"absent": True})
    if not gem.get("absent"):
        print("Gemini: " + (f"unreadable ({gem['error']})" if "error" in gem else
                            f"{gem['weekly']}% of the week and {gem['five_hour']}% of five hours left, room {gem['room']}"))
    m = r["machine"]
    print(f"This machine, all campaigns: {known(m['kimi'])} Kimi, {known(m['codex'])} Codex, {known(m['claude'])} "
          f"Claude, {known(m.get('gemini'))} Gemini workers; {known(m['compiling'])} of {cap} compiling workers; {known(m['lean'])} Lean processes; "
          f"VM slots {r['vm_slots']} of {vm_cap}")
    if "in_flight" in r:
        print(f"In flight in {r['project']}:" + ("" if r["in_flight"] else " nothing found"))
        for item in r["in_flight"]:
            print(f"  {item['what']}" + ("" if item["named"] else " [not in the plan]"))
        for problem in r["unread"]:
            print(f"  {problem}")
    for note in r["notes"]:
        print(f"-> {note}")
    print("The coordinator's own Claude account is not read here: `claude -p /usage` gives it (no model call).")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pools", nargs="*", choices=QUOTA_POOLS, default=QUOTA_POOLS,
                        help="read only these quota pools (no names: local counts only; omitted: all pools)")
    parser.add_argument("--accounts", default="~/.config/lean-orchestrator/codex-accounts.json",
                        help="Codex accounts file (as for codex_worker.py); the default login without it")
    parser.add_argument("--codex", default="codex", help="Codex CLI executable")
    parser.add_argument("--claude-workers", default="~/.claude/skills/claude-workers/scripts/claude_worker.py",
                        help="the claude-workers launcher")
    parser.add_argument("--cap", type=int, default=env_int("LEAN_WORKER_CAP", 5),
                        help="compiling workers on this machine (default LEAN_WORKER_CAP, else 5)")
    parser.add_argument("--vm-cap", type=int, default=4, help="VM workers across campaigns (default 4)")
    parser.add_argument("--lean-cap", type=int, default=env_int("LEAN_PROCESS_CAP", 4),
                        help="Lean processes at once on this machine, all sources (default LEAN_PROCESS_CAP, else 4)")
    parser.add_argument("--slots-dir", default="~/.cache/lean-orchestrator/vm-slots", help="vm_worker.py slots")
    parser.add_argument("--open-math-floor", type=float, default=5, help="Open Math OS weekly floor (default 5)")
    parser.add_argument("--agy", default="agy", help="Antigravity CLI executable (the Gemini pool)")
    parser.add_argument("--gemini-floor-weekly", type=float, default=10, help="Gemini weekly floor (default 10)")
    parser.add_argument("--gemini-floor-five-hour", type=float, default=5, help="Gemini five-hour floor (default 5)")
    parser.add_argument("--gemini-max", type=int, default=2, help="Gemini workers at once (default 2)")
    parser.add_argument("--plan", help="the campaign plan: list the work in flight that it does not name")
    parser.add_argument("--project", default=".", help="with --plan, the project root (default: current directory)")
    parser.add_argument("--json", action="store_true", help="print the readings and notes as JSON")
    args = parser.parse_args()
    r = check(args)
    if args.json:
        print(json.dumps(r, indent=1))
    else:
        show(r, args.cap, args.vm_cap)
    return 0


if __name__ == "__main__":
    sys.exit(main())

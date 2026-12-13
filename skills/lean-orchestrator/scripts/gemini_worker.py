#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Launch, inspect and cancel one attempt of a Gemini worker (`agy`, the Antigravity CLI).

`launch` reads the Gemini pool with `agy usage --json` and launches nothing (exit 75) when less than
`--floor-weekly` (10%) of its weekly window or `--floor-five-hour` (5%) of its five-hour window remains,
or when the pool cannot be read. It launches nothing either (exit 9) while `--max-parallel` (4) Gemini
attempts started by this launcher, from any campaign on the machine, are running; slot files under
`--slots-dir` record them. With `--wait-slot MINUTES` it waits that long for a slot first, checking every
10 seconds, and reads the pool again after a wait. It appends to a first brief the standard rules of
`codex_worker.py` (editing or read-only variant), a rule against ending on a plan, a line naming the only
commands the worker may run and, with `--add-dir`, the `cd` each command needs (`agy` starts its shell
in the alphabetically first of its folders, which may be an added one), unless `--no-footer` is given.
It then runs, in the worker's working directory (`--cd`) and in its own process session:

    agy -p BRIEF --model MODEL --mode accept-edits|plan --settings PERMISSIONS
        --output-format json --print-timeout ... --log-file ATTEMPT/agy.log [--add-dir DIR]...

PERMISSIONS allows exactly the commands given with `--allow-command` (an `agy` rule `command(...)`
each, matched by token prefix, such as `lean-build MyLib.Node`); any other command, and any edit in
`plan` mode, is refused by `agy` itself, which then goes on and reports the refusal on stderr: the
launcher lists those notices in `settings.json` (`soft_denied`). `agy` runs without `--sandbox`,
which would hide Lake and the Mathlib cache; the permission rules are the limit.

The attempt directory receives `brief.md`, `response.json` (the JSON `agy` prints), `stderr.log`,
`agy.log`, `result.md` (the response text), `process.json`, `exit-status` and `settings.json` (model
requested, `agy`'s status, turns, duration and tokens, the pool before and after, the wait for a slot,
gate waits, the time limit, soft-denied actions, a void result). `agy` reports one turn in print mode
whatever the work done, so `num_turns` cannot tell an attempt that stopped after a plan. The time limit (`--max-minutes`, 45 by default) does not
count waits at a build gate, as in `codex_worker.py`, whose process handling this launcher reuses.
`status` and `cancel` work as in `codex_worker.py`. All three print JSON. Exit codes: `launch` returns
`agy`'s code, 124 at the time limit, 75 below a quota floor or with the pool unreadable, 9 with every
slot taken, 2 when a check before the start fails, 126 or 127 when `agy` cannot run; `cancel` returns
0 when nothing of the attempt remains, 2 when processes survive, 3 when it cannot verify the attempt.
Standard library only.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

_spec = importlib.util.spec_from_file_location("codex_worker", Path(__file__).with_name("codex_worker.py"))
cw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cw)

QUOTA_FLOOR_EXIT = 75
SLOTS_FULL_EXIT = 9
SLOT_POLL_SECONDS = 10
MODES = {"edit": "accept-edits", "read-only": "plan"}
USAGE_LINE = re.compile(r"^Gemini Models\t(Weekly|Five Hour) Limit Remaining\t(\d+(?:\.\d+)?)%", re.M)


def gemini_pool(agy, timeout=60):
    """{'weekly': percent left, 'five_hour': percent left} of the Gemini pool, from `agy usage --json`."""
    try:
        done = subprocess.run([agy, "usage", "--json"], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"agy usage failed: {error}") from error
    if done.returncode != 0:
        raise RuntimeError(f"agy usage exited with {done.returncode}: {done.stderr.strip()[:200]}")
    try:
        text = json.loads(done.stdout).get("response", "")
    except ValueError:
        text = done.stdout
    found = {kind: float(value) for kind, value in USAGE_LINE.findall(text)}
    if set(found) != {"Weekly", "Five Hour"}:
        raise RuntimeError(f"no Gemini windows in agy usage: {text.strip()[:200]!r}")
    return {"weekly": found["Weekly"], "five_hour": found["Five Hour"]}


def live_slots(slots_dir):
    """Slot files of Gemini attempts still running (their recorded process alive with its start time)."""
    live = []
    for slot in slots_dir.glob("*.json"):
        try:
            record = json.loads(slot.read_text())
        except (OSError, ValueError):
            continue
        if cw.start_time(record.get("pid", -1)) == record.get("started"):
            live.append(slot)
        else:
            with contextlib.suppress(OSError):
                slot.unlink()
    return live


def footer(mode, allowed, workdir=None, add_dir=()):
    rules = cw.FOOTER["read-only" if mode == "read-only" else "edit"]
    commands = ", ".join(f"`{c}`" for c in allowed) if allowed else "none"
    text = (rules.rstrip("\n") + "\n- Do not stop after a plan or a single step: work until the task is done or you "
            "are blocked. Your final message is the handoff, not an announcement of next steps.\n"
            f"- The only shell commands available to you: {commands} (matched by prefix). "
            "Any other command is refused.\n")
    if add_dir and workdir is not None:
        text += (f"- Your shell may start in another of your folders: run each command as `cd {workdir} && "
                 "COMMAND`.\n")
    return text


def build_command(args, attempt, text):
    permissions = {"permissions": {"allow": [f"command({c})" for c in args.allow_command]}}
    cmd = [args.agy, "-p", text, "--model", args.model, "--mode", MODES[args.mode],
           "--settings", json.dumps(permissions), "--output-format", "json",
           "--print-timeout", f"{int(2 * args.max_minutes + 5)}m" if args.max_minutes else "0s",
           "--log-file", str(attempt / "agy.log")]
    for directory in args.add_dir:
        cmd += ["--add-dir", str(Path(directory).expanduser().resolve())]
    return cmd


def pool_checked(args):
    """(pool, None) when the Gemini pool is above its floors, or (None, the exit code after reporting why)."""
    try:
        pool = gemini_pool(args.agy)
    except RuntimeError as error:
        return None, cw.fail(f"Gemini pool unknown, nothing launched: {error}", QUOTA_FLOOR_EXIT)
    if pool["weekly"] < args.floor_weekly or pool["five_hour"] < args.floor_five_hour:
        return None, cw.fail(f"Gemini pool below its floor ({pool['weekly']}% of the week, {pool['five_hour']}% of "
                             f"five hours left; floors {args.floor_weekly}% and {args.floor_five_hour}%): nothing "
                             f"launched", QUOTA_FLOOR_EXIT, pool=pool)
    return pool, None


def launch(args):
    task_dir = Path(args.task_dir).resolve()
    brief = Path(args.brief).resolve() if args.brief else task_dir / "brief.md"
    workdir = Path(args.cd).resolve() if args.cd else Path.cwd()
    for what, path, test in (("task directory", task_dir, Path.is_dir), ("working directory", workdir, Path.is_dir),
                             ("brief", brief, Path.is_file)):
        if not test(path):
            return cw.fail(f"{what} not found: {path}")
    if args.mode == "edit" and not args.allow_command:
        return cw.fail("an editing attempt needs at least one --allow-command (its check)")
    before, failure = pool_checked(args)
    if failure is not None:
        return failure
    try:
        cw.process_table()
    except cw.InspectionError as error:
        return cw.fail(f"process inspection unavailable, nothing launched: {error}")
    slots_dir = Path(args.slots_dir).expanduser()
    slots_dir.mkdir(parents=True, exist_ok=True)
    wait_began = time.monotonic()
    wait_until, slot_waited = wait_began + 60 * max(0.0, args.wait_slot), False
    while True:
        lock = open(slots_dir / ".lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
        taken = live_slots(slots_dir)
        if len(taken) < args.max_parallel:
            break
        lock.close()
        moment = time.monotonic()
        if moment >= wait_until:
            spent = f", after waiting {round(moment - wait_began)} s" if slot_waited else ""
            return cw.fail(f"{len(taken)} Gemini attempts already running (at most {args.max_parallel}){spent}: "
                           f"nothing launched", SLOTS_FULL_EXIT, running=[s.stem for s in taken])
        if not slot_waited:
            print(f"gemini_worker: {len(taken)} Gemini attempts running (at most {args.max_parallel}): waiting up "
                  f"to {args.wait_slot:g} min for a slot", file=sys.stderr)
        slot_waited = True
        time.sleep(min(SLOT_POLL_SECONDS, wait_until - moment))
    slot_wait = round(time.monotonic() - wait_began) if slot_waited else 0
    if slot_waited:  # the pool may have dropped while others ran
        before, failure = pool_checked(args)
        if failure is not None:
            lock.close()
            return failure
    try:
        attempt = cw.next_attempt(task_dir)
    except RuntimeError as error:
        lock.close()
        return cw.fail(str(error))
    text = brief.read_text()
    with_footer = not args.no_footer
    if with_footer:
        text = text.rstrip("\n") + "\n" + footer(args.mode, args.allow_command, workdir, args.add_dir)
    (attempt / "brief.md").write_text(text)
    cmd = build_command(args, attempt, text)
    env = {k: v for k, v in os.environ.items() if k != "OPENMATHOS_PLATFORM_KEY"}
    wait_file = None
    try:
        cw.GATE_WAIT_DIR.mkdir(parents=True, exist_ok=True)
        wait_file = cw.GATE_WAIT_DIR / f"{os.getpid()}-{time.time_ns()}.jsonl"
        env["LEAN_GATE_WAIT_FILE"] = str(wait_file)
    except OSError as error:
        print(f"gemini_worker: no gate-wait file ({error}): waits at a build gate count against the limit",
              file=sys.stderr)
    tree_before = cw.tree_state(workdir) if args.mode == "edit" else None
    began_wall = time.time()
    try:
        with open(attempt / "response.json", "w") as out, open(attempt / "stderr.log", "w") as err:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, cwd=workdir,
                                    env=env, start_new_session=True)
    except OSError as error:
        lock.close()
        code = 126 if isinstance(error, PermissionError) else 127
        cw.write_atomic(attempt / "exit-status", f"{code}\n")
        print(json.dumps({"attempt_dir": str(attempt), "exit_code": code, "error": str(error)}))
        return code
    slot = slots_dir / f"{proc.pid}.json"
    try:
        started = cw.start_time(proc.pid)
        if started is None:
            raise cw.InspectionError("the worker just started has no start time")
        record = {"attempt_dir": str(attempt), "pid": proc.pid, "pgid": proc.pid, "started": started,
                  "launcher_pid": os.getpid(),
                  "launched_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                  "workdir": str(workdir), "command": [c if c != text else "<brief.md>" for c in cmd]}
        cw.write_atomic(attempt / "process.json", json.dumps(record, indent=2) + "\n")
        cw.write_atomic(slot, json.dumps({"pid": proc.pid, "started": started, "attempt_dir": str(attempt)}))
    except (cw.InspectionError, OSError) as error:
        cw.stop_own(proc, args.grace)
        cw.write_atomic(attempt / "exit-status", "2\n")
        lock.close()
        return cw.fail(f"worker stopped: its launch could not be recorded ({error})", attempt_dir=str(attempt))
    lock.close()

    def forward(signum, _frame):
        cw.stop_own(proc, args.grace)

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, forward)
    code, timed_out = 1, False
    limit = 60 * args.max_minutes if args.max_minutes else None
    began = time.monotonic()
    deadline = began + limit if limit else None
    try:
        while True:
            try:
                code = proc.wait(timeout=None if deadline is None else max(0.0, deadline - time.monotonic()))
                break
            except InterruptedError:
                continue
            except subprocess.TimeoutExpired:
                extended = min(cw.gate_waited(wait_file, began_wall, time.time()), limit) if wait_file else 0
                if began + limit + extended > time.monotonic():
                    deadline = min(max(began + limit + extended, time.monotonic() + 30), began + 2 * limit)
                    continue
                timed_out = True
                cw.stop_own(proc, args.grace)
                code = proc.wait()
                break
        code = 124 if timed_out else (128 - code if code < 0 else code)
    finally:
        if proc.poll() is None:
            cw.stop_own(proc, args.grace)
            code = proc.wait()
            code = 128 - code if code < 0 else code
        cw.write_atomic(attempt / "exit-status", f"{code}\n")
        with contextlib.suppress(OSError):
            slot.unlink()
    waited = cw.gate_waited(wait_file, began_wall, time.time()) if wait_file else 0.0
    if wait_file:
        with contextlib.suppress(OSError):
            if wait_file.exists():
                (attempt / "gate-waits.jsonl").write_bytes(wait_file.read_bytes())
            wait_file.unlink(missing_ok=True)
    try:
        response = json.loads((attempt / "response.json").read_text())
    except (OSError, ValueError):
        response = {}
    message = response.get("response", "") if isinstance(response, dict) else ""
    (attempt / "result.md").write_text(message + ("\n" if message and not message.endswith("\n") else ""))
    stderr_text = (attempt / "stderr.log").read_text(errors="replace")
    denied = [line.strip() for line in stderr_text.splitlines()
              if re.search(r"denied|not allowed|requires approval|permission", line, re.I)]
    void = None
    if tree_before is not None and not timed_out:
        void = cw.tree_state(workdir) == tree_before and len(message.encode()) < cw.VOID_RESULT_BYTES
        if void:
            print(f"gemini_worker: void result: no file changed and a final message of {len(message.encode())} "
                  f"bytes (retry it once)", file=sys.stderr)
    try:
        after = gemini_pool(args.agy)
    except RuntimeError as error:
        after = {"error": str(error)}
    settings = {
        "requested": {"model": args.model, "mode": args.mode, "agy_mode": MODES[args.mode],
                      "allow_command": args.allow_command, "add_dir": args.add_dir, "brief_footer": with_footer,
                      "max_minutes": args.max_minutes or None},
        "agy": {k: response.get(k) for k in ("status", "conversation_id", "num_turns", "duration_seconds", "usage")}
               if isinstance(response, dict) else {},
        "pool_before": before, "pool_after": after, "slot_wait_seconds": slot_wait,
        "time_limit_reached": timed_out, "gate_wait_seconds": round(waited),
        "time_limit_extended_by": (round(max(0.0, deadline - began - limit)) if limit and deadline is not None
                                   else 0),
        "soft_denied": denied, "void_result": void,
    }
    cw.write_atomic(attempt / "settings.json", json.dumps(settings, indent=2) + "\n")
    print(json.dumps({"attempt_dir": str(attempt), "exit_code": code, "time_limit_reached": timed_out,
                      "agy_status": settings["agy"].get("status"),
                      **({"soft_denied": denied} if denied else {}),
                      **({"void_result": True} if void else {}),
                      "result": str(attempt / "result.md"), "pool_after": after}))
    return code


def inspect(attempt):
    """(record, state), as in codex_worker.py, for an `agy` process whose command names this attempt."""
    status_file, record_file = attempt / "exit-status", attempt / "process.json"
    record = json.loads(record_file.read_text()) if record_file.exists() else None
    if status_file.exists():
        return record, {"state": "finished", "exit_code": int(status_file.read_text().strip())}
    if record is None:
        return None, {"state": "unverified", "note": "no process record: the launch failed or was cut short; "
                                                     "check for an agy process of this attempt by hand"}
    live_cmd = cw.command_line(record["pid"])
    ours = live_cmd is not None and "agy" in live_cmd and str(attempt) in live_cmd
    if ours and cw.start_time(record["pid"]) == record["started"]:
        return record, {"state": "running"}
    if ours:
        return record, {"state": "unverified", "note": "a process with this attempt's command is alive but its "
                                                       "start time differs from the record; nothing is signalled"}
    return record, {"state": "interrupted", "note": "no exit-status and the recorded process is gone or reused"}


def status(args):
    attempt = cw.attempt_dir(args)
    if attempt is None:
        return cw.fail("no attempt found")
    try:
        cw.process_table()
    except cw.InspectionError as error:
        return cw.unverified(attempt, error, 0, leftover_processes=None)
    record, state = inspect(attempt)
    left = cw.leftovers(attempt, record) if record and state["state"] in ("finished", "interrupted") else {}
    print(json.dumps({"attempt_dir": str(attempt), **state, "leftover_processes": left}))
    return 0


def cancel(args):
    attempt = cw.attempt_dir(args)
    if attempt is None:
        return cw.fail("no attempt found")
    try:
        cw.process_table()
    except cw.InspectionError as error:
        return cw.unverified(attempt, error, 3, surviving_processes=None)
    record, state = inspect(attempt)
    if state["state"] == "unverified":
        print(json.dumps({"attempt_dir": str(attempt), "before": state["state"], **state,
                          "surviving_processes": None}))
        return 3
    if state["state"] == "running":
        survivors = cw.stop_tree(record["pid"], record["pgid"], args.grace)
        deadline = time.monotonic() + args.grace
        while not (attempt / "exit-status").exists() and time.monotonic() < deadline:
            if cw.command_line(record["launcher_pid"]) is None:
                break
            time.sleep(0.5)
    else:
        survivors = cw.leftovers(attempt, record, args.grace) if record else {}
    _, final = inspect(attempt)
    print(json.dumps({"attempt_dir": str(attempt), "before": state["state"], **final,
                      "surviving_processes": survivors}))
    return 0 if not survivors else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("launch", help="start one Gemini attempt and wait for it")
    run.add_argument("--task-dir", required=True)
    run.add_argument("--brief", help="brief file (default: TASK_DIR/brief.md)")
    run.add_argument("--cd", metavar="DIR", help="worker's working directory, e.g. its worktree (default: current)")
    run.add_argument("--model", default="gemini-4-neon-high",
                     help="an `agy models` id, effort included (default gemini-4-neon-high)")
    run.add_argument("--mode", choices=sorted(MODES), default="edit",
                     help="edit (agy accept-edits) or read-only (agy plan: no edit)")
    run.add_argument("--allow-command", action="append", default=[], metavar="COMMAND",
                     help="a command the worker may run, matched by token prefix, e.g. 'lean-build MyLib.Node' "
                          "(repeatable; required for an editing attempt)")
    run.add_argument("--add-dir", action="append", default=[], metavar="DIR",
                     help="a further directory the worker may read (repeatable)")
    run.add_argument("--max-minutes", type=float, default=45,
                     help="stop the worker after this many minutes (0: none), not counting waits at a build gate "
                          "(by at most as much again); the launcher then exits with 124")
    run.add_argument("--floor-weekly", type=float, default=10,
                     help="launch nothing below this share of the Gemini weekly window (the user's floor)")
    run.add_argument("--floor-five-hour", type=float, default=5,
                     help="launch nothing below this share of the Gemini five-hour window (the user's floor)")
    run.add_argument("--max-parallel", type=int, default=4,
                     help="Gemini attempts of this launcher running at once on the machine (the user's limit)")
    run.add_argument("--wait-slot", type=float, default=0, metavar="MINUTES",
                     help="with every slot taken, wait up to this long for one (checked every 10 s) before "
                          "exiting with 9 (default 0: exit at once)")
    run.add_argument("--slots-dir", default="~/.cache/lean-orchestrator/gemini-slots")
    run.add_argument("--agy", default="agy", help="Antigravity CLI executable")
    run.add_argument("--no-footer", action="store_true",
                     help="do not append the standard rules to the brief (for a brief that already has them)")
    run.add_argument("--grace", type=float, default=20)
    for name, helptext in (("status", "report the state of an attempt"),
                           ("cancel", "stop an attempt and its builds")):
        p = sub.add_parser(name, help=helptext)
        where = p.add_mutually_exclusive_group(required=True)
        where.add_argument("--attempt-dir")
        where.add_argument("--task-dir", help="use its latest attempt")
        p.add_argument("--grace", type=float, default=20)
    args = parser.parse_args()
    return {"launch": launch, "status": status, "cancel": cancel}[args.action](args)


if __name__ == "__main__":
    sys.exit(main())

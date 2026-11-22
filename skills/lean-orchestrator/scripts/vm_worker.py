#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Launch, follow, stop and collect one Open Math OS VM worker without the browser.

Unofficial and unsupported: not endorsed by Open Math OS, and it may break or be refused at any time.

`launch` wakes the team VM if it sleeps, creates a new project with model training off (and checks it), then
opens the team VM's runtime and does what the web app does for a new chat: `conversation.say` with the brief
and the model settings, then `conversation.ensure` and `sessions.create`. It refuses to launch when less than 5%
of the team's weekly quota remains (the floor) or the quota cannot be read, and when `--max-vm-workers` (4)
runs launched by this script, from any campaign of this user, are still running: each run holds a slot file in
`--slots-dir` until it ends. It appends to the brief the standard rules every VM run needs (workspace
isolation, the toolchain setup, the timing log, interim handoff copies, cleanup, the final print), unless
`--no-footer` is given for a brief that already has them. After a launch it starts a guard, a detached
`wait --guard` (log in `RUN_DIR/wait.log`), so that the run's caps hold even when nobody follows it; a `wait`
run for the launch's turn attaches to a live guard and ends with its exit code (`--no-guard` starts none).
`wait` follows the run through `session_history` and interrupts it on its own input-token cap and time limit
(both set at launch: 20 million tokens and 45 minutes by default; `wait` can override them), a loop, the
quota floor, an unreadable quota or history, or any unexpected error. `wait` ends
with the turn: for a follow-up, start `wait --follow-up` first; it takes a slot again (exit 9 at the cap,
nothing to send then), waits for the message, sent in the browser, and counts its caps from its start. If
that `wait` stops before the turn ends, run `wait` again without `--follow-up` and it resumes (with it, the
same happens while the turn runs, but once the turn has ended it waits for a further message). `stop` interrupts the run. `fetch` downloads the project's handoff/
folder and compares each file with the SHA-256 the agent printed, when it printed one. `status` prints one
line. `wait` and `status` save the run's own token counts in `RUN_DIR/usage.json`; everything else about a run
is kept in `RUN_DIR/run.json`.

The Platform key (`nuc_oc_…`) is read from OPENMATHOS_PLATFORM_KEY or the macOS Keychain item of that name and
is never printed, nor the runtime ticket. The runtime protocol is the web app's own and is not documented. The
script speaks IPC 6 over the WebSocket subprotocol `agent-vm-runtime-v1` and was tested on runtime 0.56.0; the
runtime version is the web app's release number. When the platform runs another release with the same IPC
version, the script opens the runtime with that version, says so on stderr and records it in run.json; it
stops when the IPC version or the subprotocol changes. To make that safe, `launch` reads the chat back after
sending the brief: its first message must be the brief with the model and effort sent, and the first model
call must run that model at that effort; otherwise the run is interrupted (exit 5). When no model call has
appeared within `--verify-seconds`, or when `launch` failed after the brief was sent, `wait` finishes the check,
and interrupts the run (exit 5) if it is still unconfirmed 10 minutes after the brief was sent. `runtime` prints
the platform's runtime version
and whether this script can drive it, and launches nothing. Exit codes: 0 done (or, for `launch`, started),
2 time limit, 3 token or loop cap (run interrupted), 4 quota or history unreadable (`launch`: nothing
launched; `wait`: run interrupted), 5 runtime changed (another IPC version or subprotocol: nothing sent; or
the launch check failed: run interrupted; use the browser route of the VM guide until the script is updated),
6 a limit was reached but the interruption failed (the run may still be spending: stop it), 7 quota floor
(`launch`: nothing launched; `wait`: run interrupted), 8 unexpected error in `wait` (run interrupted), 9 the
cap on running VM workers (nothing launched; for `wait --follow-up`, no slot: send nothing), 1 other errors,
including a VM that is asleep or not ready when `stop` reaches it; when `launch` fails after the brief was sent,
it says so: the agent may be running. `fetch` skips a listed file whose name is not a plain file name.
Standard library and curl only.
"""
import argparse
import base64
import fcntl
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import socket
import ssl
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote

HOST = "os.openmathmodel.org"
BASE = f"https://{HOST}/v1"
KEY_NAME = "OPENMATHOS_PLATFORM_KEY"
# IPC and PROTOCOL are the contract this client implements; TESTED_RUNTIME is the last web-app release it was
# tested on (0.52.0 to 0.56.0 changed no payload; 0.56.0 refuses an older release with 426).
TESTED_RUNTIME, IPC, PROTOCOL = "0.56.0", 6, "agent-vm-runtime-v1"
RUNTIME_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,31}$")
DEFAULT_VERIFY_SECONDS = 120  # the first model call came 2–16 s after the brief in 25 chats
SESSION_NAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")


class Exit(RuntimeError):
    """An error with its own exit code (see above)."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


DEFAULT_MAX_INPUT_TOKENS = 20_000_000
DEFAULT_MAX_MINUTES = 45  # the time limit of a run, stored at launch; `wait --max-minutes` overrides it

# Appended to every brief (unless --no-footer): the rules every VM run needs, so that no brief omits them.
FOOTER = """
---
Standard rules of every run on this VM (appended by the launcher):

- Workspace: work only in the one fresh directory under the home directory that this brief names. Read nothing
  else, except the platform's preinstalled toolchain and `/opt/mathlib` (never write there) and this project's
  own `handoff/` folder. Never reuse a toolchain or package directory from an earlier run's workspace.
- Setup: extract the archive in the workspace. Compare `lean --version` with `lean-toolchain`, and
  `git -c safe.directory='*' -C /opt/mathlib rev-parse HEAD` with the Mathlib `rev` in `lake-manifest.json`; a
  matching version number is not enough, the commit must be identical.
  - Identical: `mkdir -p .lake/packages`, then `cp -a "$(readlink -f /opt/mathlib)" .lake/packages/mathlib`
    (copy the versioned directory, never the link), check `test ! -L .lake/packages/mathlib`, then
    `chmod -R u+w .lake/packages/mathlib/.lake/packages`, move its packages up with
    `mv .lake/packages/mathlib/.lake/packages/* .lake/packages/`, set each Git package's `origin` to the
    manifest's `url`, check that each `HEAD` equals the manifest's `rev`, and check with
    `lake build --no-build Mathlib` (exit 0 when nothing needs rebuilding). A command that would write through
    `/opt` is a recipe error: stop and use the other route.
  - Different, or a check fails: install `elan` in an isolated `HOME`/`ELAN_HOME` inside the workspace and run
    `lake exe cache get`.
  Then build the statements file to confirm the hole count, and record in the log which route was taken.
- Log: `date -u` at the start, at `setup_done`, at each build (start, end, PASS/FAIL) and at each statement
  proved.
- Handoff: copy the owned files and the log into `handoff/` in this project's own folder (the one the Files
  panel shows) as soon as a target is proved, after each further one, and at least every 10 minutes of work,
  with a few lines on the state of the proof: a cap can stop the run at any moment.
- Helpers: put your helper lemmas in a namespace named after your node, or make them `private`.
- An approach counts only once it has been tried in Lean and has failed to compile or to close the goal; a
  plan, or a judgement that the task is hard, is not one. Do not stop before the owned module builds or two such
  approaches have failed; then stop and log a diagnosis (the target, the approaches tried, the compiler
  evidence).
- Cleanup: after the last handoff copy, delete the workspace, one directory per tool call.
- Last step: print each handoff file (`sha256sum`, then `cat`, in chunks of 400 lines with `sed -n` above
  30,000 bytes), then end the turn with no further tool call, not even `true`.
"""


def keychain_secret(service):
    try:
        found = subprocess.run(["security", "find-generic-password", "-a", os.environ.get("USER", ""),
                                "-s", service, "-w"], capture_output=True, text=True)
    except OSError:
        return None
    return found.stdout.strip() if found.returncode == 0 else None


def platform_key():
    key = os.environ.get(KEY_NAME) or keychain_secret(KEY_NAME)
    if not key:
        raise RuntimeError(f"no {KEY_NAME} in the environment or the Keychain")
    return key


def post(operation, body, timeout=60):
    """POST BODY to a Platform operation with curl and return the HTTP status and the answer's text; the
    authorization header goes through stdin."""
    found = subprocess.run(
        ["curl", "-sS", "-m", str(timeout), "-X", "POST", "-H", "@-", "-H", "Content-Type: application/json",
         "--data-binary", json.dumps(body), "-w", "\n%{http_code}", f"{BASE}/{operation}"],
        input=f"Authorization: Bearer {platform_key()}\n", capture_output=True, text=True)
    if found.returncode != 0:
        raise RuntimeError(f"{operation}: curl failed: {found.stderr.strip()[:200]}")
    text, _, status = found.stdout.rpartition("\n")
    return status, text


def call(operation, body, timeout=60):
    """POST BODY to a Platform operation and return its JSON answer; any status but 200 is an error."""
    status, text = post(operation, body, timeout)
    if status != "200":
        raise RuntimeError(f"{operation} answered {status}: {text[:300]}")
    return json.loads(text)


def team_id(given):
    if given:
        return given
    orgs = call("orgs", {}).get("orgs", [])
    if len(orgs) != 1:
        raise RuntimeError(f"the key's owner has {len(orgs)} teams; pass --team")
    return orgs[0]["id"]


def weekly_remaining(team):
    """Percent of the team's weekly quota window that remains, or raise."""
    windows = call("org_model_usage", {"team": team}, timeout=30).get("windows", [])
    week = [w for w in windows if w.get("window") == "week"]
    try:
        spent, limit = float(week[0]["spent_usd"]), float(week[0]["limit_usd"])
    except (IndexError, KeyError, TypeError, ValueError):
        raise RuntimeError("the weekly quota window is missing or unreadable")
    if limit <= 0:
        raise RuntimeError("the weekly quota window reports no limit")
    return 100 * (limit - spent) / limit  # exact at the reserve: 90 spent of 100 leaves 10.0, not 9.999...


def projects(team):
    rows, after = [], None
    while True:
        page = call("org_projects", {"team": team, "limit": 100, **({"after": after} if after else {})})
        rows += page.get("projects", [])
        after = page.get("next")
        if not after or not page.get("projects"):
            return rows


def history(team, project, session):
    records, after = [], None
    while True:
        body = {"team": team, "project": project, "session": session, "limit": 200}
        if after is not None:
            body["after"] = after
        page = call("session_history", body)
        records += page.get("records", [])
        after = page.get("next")
        if after is None or not page.get("records"):
            return records


class VersionRequired(RuntimeError):
    """`open` refused the requested runtime version (HTTP 426) and named the release the VM runs."""

    def __init__(self, version, text):
        super().__init__(f"open answered 426: {text[:300]}")
        self.version = version


def open_vm(team, version, wake, ticket=True, tries=150):
    """POST /v1/open as the web app does, waiting while the VM is preparing.

    A VM that is waking answers 202 until it is ready (seen on 11 November 2026), or 200 with the state
    "preparing": poll every 2 s, about five minutes at most, and return the last answer."""
    body = {"team": team, "version": version, "ipc_version": IPC, "wake": wake, "ticket": ticket}
    for attempt in range(tries):
        status, text = post("open", body, timeout=120)
        if status == "202":
            opened = {"state": "preparing"}
        elif status == "200":
            opened = json.loads(text)
        elif status == "426":
            named = re.search(r"\b(\d+\.\d+\.\d+)\b", text)
            raise VersionRequired(named and named.group(1), text)
        else:
            raise RuntimeError(f"open answered {status}: {text[:300]}")
        if opened.get("state") != "preparing" or attempt == tries - 1:
            return opened
        time.sleep(2)


def open_current(team, wake, ticket=True):
    """Open at the tested release; when the VM runs another one and says so (426), open at that one.

    Since runtime 0.56.0 (13 November 2026) `open` at an older release answers 426 "This VM runs Open Math OS
    0.56.0; update the app." instead of answering with its version: the IPC version is checked by the caller."""
    try:
        return open_vm(team, TESTED_RUNTIME, wake, ticket)
    except VersionRequired as refused:
        if not refused.version or not RUNTIME_VERSION.fullmatch(refused.version) \
                or refused.version == TESTED_RUNTIME:
            raise Exit(f"runtime changed: {refused}: nothing was sent", 5)
        return open_vm(team, refused.version, wake, ticket)


def wake_vm(team):
    """Wake the team's VM and wait until it is ready: `project_create` answers 409 "asleep" while it sleeps."""
    opened = open_current(team, True, ticket=False)
    if opened.get("state") != "ready":
        raise RuntimeError(f"the VM did not wake: state {opened.get('state')}; nothing was launched")


WARNED = set()


def negotiate(team, wake):
    """Open the runtime at the version the platform runs, provided it speaks our IPC version.

    Returns the answer of `open` and the runtime version used."""
    opened = open_current(team, wake)
    version, ipc = opened.get("version"), opened.get("ipc_version")
    if ipc is None:
        # No IPC version is what an asleep or not yet ready VM answers (see `runtime`), not a protocol change.
        raise RuntimeError(f"the VM is not ready (state {opened.get('state')}, no IPC version reported): "
                           f"it may be asleep; nothing was sent")
    if ipc != IPC:
        raise Exit(f"runtime changed: the platform runs runtime {version} / IPC {ipc}; this script speaks "
                   f"IPC {IPC} (tested on runtime {TESTED_RUNTIME}): nothing was sent", 5)
    if version == TESTED_RUNTIME:
        return opened, version
    if not isinstance(version, str) or not RUNTIME_VERSION.fullmatch(version):
        raise Exit(f"runtime changed: the platform reports no usable runtime version ({str(version)[:40]!r}): "
                   f"nothing was sent", 5)
    # Another release with the same IPC version: ask for the version the platform runs, as its web app does.
    opened = open_vm(team, version, wake)
    if opened.get("version") != version or opened.get("ipc_version") != IPC:
        raise Exit(f"runtime changed: asked for runtime {version} / IPC {IPC}, the platform answered "
                   f"{opened.get('version')} / IPC {opened.get('ipc_version')}: nothing was sent", 5)
    if version not in WARNED:
        WARNED.add(version)
        print(f"vm_worker: the platform runs runtime {version}, not the tested {TESTED_RUNTIME} (IPC {IPC} "
              f"unchanged): continuing; `launch` checks the chat against what it sent", file=sys.stderr)
    return opened, version


# A minimal client for the runtime WebSocket: binary frames of newline-delimited JSON.
class Runtime:
    def __init__(self, team, wake=True):
        opened, self.version = negotiate(team, wake)
        if opened.get("state") != "ready" or not opened.get("ticket"):
            raise RuntimeError(f"the VM is not ready: state {opened.get('state')}")
        path = f"/v1/runtime/{quote(opened['environment'])}?ticket={quote(opened['ticket'], safe='')}"
        cafile = "/etc/ssl/cert.pem" if os.path.exists("/etc/ssl/cert.pem") else None
        raw = socket.create_connection((HOST, 443), timeout=60)
        self.sock = ssl.create_default_context(cafile=cafile).wrap_socket(raw, server_hostname=HOST)
        nonce = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n"
                           f"Sec-WebSocket-Protocol: {PROTOCOL}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self._exact(1)
        lines = head.decode(errors="replace").split("\r\n")
        if " 101 " not in lines[0] or not any(l.lower() == f"sec-websocket-protocol: {PROTOCOL}"
                                              for l in lines):
            raise Exit(f"runtime changed: runtime {self.version} refused the subprotocol {PROTOCOL}: "
                       f"{lines[0]}", 5)
        self.buffer, self.next_id = b"", 1
        self.write((json.dumps({"nucleus_key": platform_key()}) + "\n").encode())

    def _exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise RuntimeError("runtime connection closed")
            data += chunk
        return data

    def _send(self, payload, opcode=0x2):
        mask, n = os.urandom(4), len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _frame(self):
        b1, b2 = self._exact(2)
        opcode, n = b1 & 0x0F, b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._exact(8))[0]
        mask = self._exact(4) if b2 & 0x80 else None
        data = self._exact(n)
        return opcode, bytes(b ^ mask[i % 4] for i, b in enumerate(data)) if mask else data

    def write(self, line):
        # Like the web app: a long line goes out as several binary messages of at most 64 KiB.
        for start in range(0, len(line), 65536):
            self._send(line[start:start + 65536])

    def request(self, op, **fields):
        rid, self.next_id = self.next_id, self.next_id + 1
        self.write((json.dumps({"op": op, "id": rid, **fields}) + "\n").encode())
        while True:
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == rid:
                    if "ok" in msg:
                        return msg["ok"]
                    error = msg.get("error") or {}
                    raise RuntimeError(f"{op}: {error.get('code')}: {error.get('message')}")
            opcode, data = self._frame()
            if opcode == 0x8:
                raise RuntimeError(f"runtime closed the connection during {op}")
            if opcode == 0x1:
                raise RuntimeError(f"runtime session ended during {op}: {data.decode(errors='replace')[:200]}")
            if opcode == 0x9:
                self._send(data, opcode=0xA)
            elif opcode in (0x0, 0x2):
                self.buffer += data

    def close(self):
        try:
            self._send(struct.pack(">H", 1000), opcode=0x8)
            self.sock.close()
        except OSError:
            pass


CHUNK = 262144  # the web app's upload and download chunk size


def download(rt, project, path):
    data, offset = b"", 0
    while True:
        reply = rt.request("files.download", dir=project, path=path, offset=offset)
        data += base64.b64decode(reply.get("data_base64", ""))
        if reply.get("next_offset") is None or reply["next_offset"] <= offset:
            return data
        offset = reply["next_offset"]


def upload(rt, project, local):
    """Upload a file to the project's folder in chunks, then download it and compare SHA-256."""
    data = Path(local).read_bytes()
    name, offset = Path(local).name, 0
    while True:
        chunk = data[offset:offset + CHUNK]
        rt.request("files.upload", dir=project, path=name, offset=offset,
                   data_base64=base64.b64encode(chunk).decode(), last=offset + len(chunk) >= len(data))
        offset += len(chunk)
        if offset >= len(data):
            break
    digest = hashlib.sha256(data).hexdigest()
    if hashlib.sha256(download(rt, project, name)).hexdigest() != digest:
        raise RuntimeError(f"upload of {name} did not round-trip: nothing was sent to the agent")
    return {"name": name, "bytes": len(data), "sha256": digest}


def load(run_dir):
    return json.loads((Path(run_dir) / "run.json").read_text())


def write_json(path, data):
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    os.replace(tmp, path)


def save(run_dir, record):
    """Write run.json, keeping alerts another command (such as `stop`) added meanwhile."""
    path = Path(run_dir) / "run.json"
    try:
        on_disk = json.loads(path.read_text()).get("alerts", [])
    except (OSError, ValueError):
        on_disk = []
    alerts = record.setdefault("alerts", [])
    alerts.extend(a for a in on_disk if a not in alerts)
    alerts.sort(key=lambda a: a.get("at", ""))
    write_json(path, record)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def release_slot(record):
    if record.get("slot"):
        try:
            Path(record["slot"]).unlink()
        except OSError:
            pass


def live_slots(slots_dir):
    """Slot files of runs still going; those of finished runs are removed.

    A slot whose slot file or run record cannot be read is counted, with a warning: losing the local record
    does not show that the remote run stopped. It is released by hand, once the web app shows the chat stopped.
    """
    live = []
    for slot in sorted(Path(slots_dir).expanduser().glob("*.json")):
        try:
            run_dir = json.loads(slot.read_text())["run_dir"]
        except FileNotFoundError:
            continue  # released meanwhile
        except (OSError, ValueError, KeyError, TypeError):
            run_dir, record = None, None
        else:
            try:
                record = load(run_dir)
            except (OSError, ValueError, TypeError):
                record = None
        if not isinstance(record, dict):
            where = f"run record {run_dir}/run.json" if run_dir is not None else "slot file"
            print(f"WARNING: VM slot {slot} counted as running: its {where} is missing or unreadable. Check in "
                  f"the web app that its chat has stopped, then delete {slot}", file=sys.stderr)
            live.append(slot.name)
            continue
        try:
            recs = history(record["team"], record["project"], record["session"])
            # A run waiting for its follow-up message holds its slot although its last turn has ended.
            finished = (not record.get("awaiting_follow_up") and bool(recs)
                        and recs[-1].get("kind") in ("turn_complete", "interrupted"))
        except Exception:
            finished = False  # unknown: count it
        if finished:
            slot.unlink(missing_ok=True)
        else:
            live.append(slot.name)
    return live


def take_slot(record, run_dir, force=False):
    """Hold a slot again for a follow-up turn, under the same lock as `launch`: (taken, other runs live).

    Refused at the cap unless FORCE, used when the follow-up message has already arrived."""
    slot = Path(record["slot"])
    slot.parent.mkdir(parents=True, exist_ok=True)
    with open(slot.parent / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        live = [name for name in live_slots(slot.parent) if name != slot.name]
        if len(live) >= record.get("max_vm_workers", 4) and not force:
            return False, len(live)
        write_json(slot, {"run_dir": str(Path(run_dir).resolve()), "at": stamp()})
    return True, len(live)


def launch(args):
    run_dir = Path(args.run_dir)
    if (run_dir / "run.json").exists():
        raise RuntimeError(f"{run_dir}/run.json exists: use a new run directory")
    if not SESSION_NAME.fullmatch(args.session):
        raise RuntimeError("chat names use a-z, 0-9, dot, dash and underscore, 64 characters at most")
    if args.max_input_tokens <= 0:
        raise RuntimeError("--max-input-tokens must be positive")
    brief = Path(args.brief).read_text()
    if not args.no_footer:
        brief = brief.rstrip("\n") + "\n" + FOOTER
    if args.max_minutes <= 0:
        raise RuntimeError("--max-minutes must be positive")
    missing = [f for f in args.upload if not Path(f).is_file()]
    if missing:
        raise RuntimeError(f"files to upload not found: {missing}")
    team = team_id(args.team)
    if any(p.get("display_name") == args.display_name for p in projects(team)):
        raise RuntimeError(f"a project named {args.display_name!r} exists: choose a new name")
    for attempt in range(3):  # no launch without a quota reading
        try:
            left = weekly_remaining(team)
            break
        except RuntimeError as error:
            if attempt == 2:
                raise Exit(f"quota unreadable: {error}; nothing was launched", 4)
            time.sleep(15)
    if left < args.floor_percent:
        raise Exit(f"{left:.2f}% of the team's weekly quota remains, below the "
                   f"{args.floor_percent}% floor: nothing was launched", 7)
    wake_vm(team)  # before taking the slot lock: waking can take minutes
    slots = Path(args.slots_dir).expanduser()
    slots.mkdir(parents=True, exist_ok=True)
    with open(slots / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # two launches never count the same free slot
        live = live_slots(slots)
        if len(live) >= args.max_vm_workers:
            raise Exit(f"{len(live)} VM workers launched by this script are still running "
                       f"(cap {args.max_vm_workers}): nothing was launched", 9)
        record = {"team": team, "display_name": args.display_name, "session": args.session,
                  "model": args.model, "effort": args.effort, "brief": str(Path(args.brief).resolve()),
                  "weekly_remaining_before": left, "max_input_tokens": args.max_input_tokens,
                  "max_minutes": args.max_minutes, "footer": not args.no_footer,
                  "floor_percent": args.floor_percent, "max_vm_workers": args.max_vm_workers}
        run_dir.mkdir(parents=True, exist_ok=True)
        call("project_create", {"team": team, "display_name": args.display_name}, timeout=90)
        found = [p for p in projects(team) if p.get("display_name") == args.display_name]
        if len(found) != 1:
            raise RuntimeError(f"project {args.display_name!r} not found once after creation")
        record["project"] = found[0]["name"]
        record["slot"] = str(slots / f"{record['project']}.json")
        save(run_dir, record)  # before the slot file, which counts as finished without run.json
        write_json(Path(record["slot"]), {"run_dir": str(run_dir.resolve()), "at": stamp()})
    try:
        call("project_training", {"team": team, "project": record["project"], "training": False})
        check = [p for p in projects(team) if p.get("name") == record["project"]]
        if not check or check[0].get("training") is not False:
            raise RuntimeError("model training is not off for the new project: nothing was sent")
        scope = {"project": record["project"], "session": args.session}
        message_id = f"u-{uuid.uuid4()}"
        # The agent sees the project's folder at this path; a brief can name it as {PROJECT_REPO}.
        brief = brief.replace("{PROJECT_REPO}", f"/workspace/nucleus/work/projects/{record['project']}/repo")
        # The web app trims the text it sends: the launch check compares the brief without surrounding space.
        record["brief_sha256"] = hashlib.sha256(brief.strip().encode()).hexdigest()
        rt = Runtime(team)
        record["runtime"] = rt.version
        try:
            record["uploads"] = [upload(rt, record["project"], f) for f in args.upload]
            save(run_dir, record)
            past = rt.request("conversation.history", **scope, after_seq=None)
            if any(r.get("kind") == "user" for r in past.get("records", [])):
                raise RuntimeError("the chat already has a message: nothing was sent")
            rt.request("conversation.say", **scope, message_id=message_id, text=brief,
                       settings={"model": args.model, "reasoning_effort": args.effort})
            record.update(message_id=message_id, sent_at=stamp())
            save(run_dir, record)
            rt.request("conversation.ensure", **scope)
            rt.request("sessions.create", **scope, model=args.model, reasoning_effort=args.effort)
            record["started_at"] = stamp()
            save(run_dir, record)
        finally:
            rt.close()
    except Exception as error:
        if "sent_at" in record:
            # The brief went out: the agent may be running. Keep the slot; `wait` or `stop` frees it, and
            # `wait` finishes the launch check, which would otherwise never run.
            record["launch_check"] = {"result": "pending", "detail": f"launch failed after the brief was sent: "
                                      f"{str(error)[:120]}", "at": stamp()}
            save(run_dir, record)
            raise RuntimeError(f"{error}; THE BRIEF WAS SENT: the agent may be running, follow it with "
                               f"`wait --run-dir {run_dir}` or interrupt it with `stop --run-dir {run_dir}`")
        release_slot(record)
        raise
    code = verify_launch(run_dir, record, args.verify_seconds)
    if code:
        return code
    guard = None if args.no_guard else start_guard(run_dir)
    print(json.dumps({**{k: record[k] for k in ("project", "session", "model", "effort", "sent_at",
                                                "max_input_tokens", "runtime")},
                      "launch_check": record["launch_check"]["result"], "guard_pid": guard}))
    if record["launch_check"]["result"] == "pending":
        print(f"vm_worker: launch check pending ({record['launch_check']['detail']}): `wait` finishes it",
              file=sys.stderr)
    return 0


def interrupt(record):
    rt = Runtime(record["team"], wake=False)
    try:
        rt.request("sessions.interrupt", project=record["project"], session=record["session"])
    finally:
        rt.close()


def command(arguments):
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return arguments
    if isinstance(arguments, dict):
        return str(arguments.get("command") or json.dumps(arguments))
    return json.dumps(arguments)


def state(record, loop, run_dir=None, recs=None):
    if recs is None:
        recs = history(record["team"], record["project"], record["session"])
    if run_dir is not None:
        save_usage(run_dir, record, recs)
    last_user = max((i for i, r in enumerate(recs) if r.get("kind") == "user"), default=None)
    after = recs[last_user:] if last_user is not None else []
    done = bool(after) and after[-1].get("kind") in ("turn_complete", "interrupted")
    cmds = [command(r.get("arguments")) for r in after if r.get("kind") == "tool_call"]
    looping = len(cmds) >= loop and len(set(cmds[-loop:])) == 1
    # The run's own model use: the team quota also counts the team's other activity.
    calls = [r for r in recs if r.get("kind") == "model_call"]
    return {"records": len(recs), "done": done, "last_user": last_user,
            "interrupted": bool(after) and after[-1].get("kind") == "interrupted", "tool_calls": len(cmds),
            "model_calls": len(calls), "input_tokens": sum(r.get("input_tokens") or 0 for r in calls),
            "output_tokens": sum(r.get("output_tokens") or 0 for r in calls),
            "loop": cmds[-1][:80] if looping else None}


def save_usage(run_dir, record, recs):
    """Write the run's own model use, by effort, to RUN_DIR/usage.json.

    The VM records input tokens (cached or not, without a split) and output tokens per model call."""
    by_effort = {}
    for r in recs:
        if r.get("kind") == "model_call":
            row = by_effort.setdefault(r.get("reasoning_effort") or record.get("effort") or "unknown",
                                       {"model_calls": 0, "input_tokens": 0, "output_tokens": 0})
            row["model_calls"] += 1
            row["input_tokens"] += r.get("input_tokens") or 0
            row["output_tokens"] += r.get("output_tokens") or 0
    usage = {"model": record.get("model"), "by_effort": by_effort, "observed_at": stamp(),
             "complete": bool(recs) and recs[-1].get("kind") in ("turn_complete", "interrupted")}
    write_json(Path(run_dir) / "usage.json", usage)


def retry(read, attempts=3, pause=15):
    for attempt in range(attempts):
        try:
            return read()
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(pause)


def end_with_alert(run_dir, record, alert, code, st, finished=False):
    """Interrupt the run (unless it has finished), record the alert and return the exit code."""
    failure = None
    if not finished:
        try:
            interrupt(record)
        except Exception as error:
            failure, code = str(error)[:200], 6
    record.setdefault("alerts", []).append({"at": stamp(), "alert": alert, "interrupted": failure is None
                                            and not finished, **({"interrupt_error": failure} if failure else {})})
    if failure is None:
        release_slot(record)
    save(run_dir, record)
    if failure:
        print(f"{stamp()} ALERT {alert}; INTERRUPTION FAILED ({failure}): the run may still be "
              f"spending, stop it with `stop` or in the web app {json.dumps(st)}")
    elif finished:
        print(f"{stamp()} ALERT {alert}; the run's latest turn has finished, nothing to interrupt "
              f"{json.dumps(st)}")
    else:
        print(f"{stamp()} ALERT {alert}; run interrupted {json.dumps(st)}")
    return code


def launch_verdict(record, recs):
    """Compare the launch with what the VM recorded: ("ok" | "pending" | "mismatch", detail).

    The chat's first message must carry the id, the brief (up to surrounding space) and the model settings that
    were sent, and the first model call after it must run that model at that effort. Every chat of 5–11
    November 2026 recorded these fields so; a release that drops or changes them counts as a protocol change."""
    first = next((i for i, r in enumerate(recs) if r.get("kind") == "user"), None)
    if first is None:
        return "pending", "no message in the chat yet"
    user, asked = recs[first], {"model": record["model"], "reasoning_effort": record["effort"]}
    if user.get("id") != record["message_id"]:
        return "mismatch", f"the chat's first message has id {str(user.get('id'))[:60]!r}, not the one sent"
    text = user.get("text")
    if not isinstance(text, str) or hashlib.sha256(text.strip().encode()).hexdigest() != record["brief_sha256"]:
        return "mismatch", "the chat's first message is not the brief that was sent"
    settings = user.get("settings") if isinstance(user.get("settings"), dict) else {}
    recorded = {k: settings.get(k) for k in asked}
    if recorded != asked:
        return "mismatch", f"the chat's first message records the settings {recorded}, not {asked}"
    model_call = next((r for r in recs[first + 1:] if r.get("kind") == "model_call"), None)
    if model_call is None:
        return "pending", "no model call yet"
    served = {"model": model_call.get("served_by"), "reasoning_effort": model_call.get("reasoning_effort")}
    if served != asked:
        return "mismatch", f"the first model call ran {served}, not {asked}"
    return "ok", f"brief, model and effort as sent (runtime {record.get('runtime')})"


PENDING_MINUTES = 10  # a launch still unconfirmed this long after the brief was sent has failed


def minutes_since(when):
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(when)).total_seconds() / 60
    except (TypeError, ValueError):
        return 0.0


def launch_alert(record, detail):
    return (f"launch check failed on runtime {record.get('runtime')}: {detail}; the runtime protocol may have "
            f"changed: use the browser route until vm_worker.py is updated")


def verify_launch(run_dir, record, seconds, pause=5):
    """Check the launch against the chat for up to SECONDS; interrupt the run on a difference (exit 5)."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            verdict, detail = launch_verdict(record, history(record["team"], record["project"], record["session"]))
        except Exception as error:  # the history may lag the launch: `wait` retries
            verdict, detail = "pending", f"session history unreadable: {str(error)[:120]}"
        if verdict != "pending" or time.monotonic() >= deadline:
            break
        time.sleep(pause)
    record["launch_check"] = {"result": verdict, "detail": detail, "at": stamp()}
    if verdict == "mismatch":
        return end_with_alert(run_dir, record, launch_alert(record, detail), 5, {})
    save(run_dir, record)
    return 0


GUARD, GUARD_EXIT, GUARD_LOG = "guard.json", "guard.exit", "wait.log"


def start_guard(run_dir):
    """Start a detached `wait --guard`: the run's caps then hold even when no `wait` follows it."""
    run_dir = Path(run_dir)
    with open(run_dir / GUARD_LOG, "a") as log:
        proc = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "wait", "--run-dir",
                                 str(run_dir), "--guard"], stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
    write_json(run_dir / GUARD, {"pid": proc.pid, "started": stamp()})
    return proc.pid


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def attach(args, record):
    """The guard's exit code once it ends, when a guard follows the launch's turn; None to follow the run here."""
    run_dir = Path(args.run_dir)
    try:
        guard = json.loads((run_dir / GUARD).read_text())
    except (OSError, ValueError):
        return None
    if len(record.get("turns", [])) > 1 or record.get("awaiting_follow_up"):
        return None  # the guard follows only the launch's turn
    done = run_dir / GUARD_EXIT
    while not done.exists() and alive(guard.get("pid", 0)):
        time.sleep(min(max(args.poll, 0.1), 30))
    if not done.exists():
        print("vm_worker: the guard stopped without a result: following the run here", file=sys.stderr)
        return None
    try:
        print("".join((run_dir / GUARD_LOG).read_text(errors="replace").splitlines(True)[-3:]), end="")
    except OSError:
        pass
    try:
        return int(done.read_text().strip())
    except ValueError:
        return 8


def wait(args):
    record = load(args.run_dir)
    if args.max_minutes is None:  # the limit stored at launch; 40 minutes for a run launched before 3.22.0
        args.max_minutes = record.get("max_minutes", 40)
    if args.follow_up and not record.get("turns") and not record.get("awaiting_follow_up"):
        print("vm_worker: no earlier turn was followed by `wait`: run it without --follow-up", file=sys.stderr)
        return 1
    if not getattr(args, "guard", False) and not args.follow_up:
        code = attach(args, record)
        if code is not None:
            return code
    code = 8
    try:
        code = follow(args, record)
        return code
    except Exception as error:  # never leave a run unwatched and running
        code = end_with_alert(args.run_dir, record, f"unexpected error in wait: {type(error).__name__}: "
                              f"{str(error)[:200]}", 8, {})
        return code
    finally:
        if getattr(args, "guard", False):
            done = Path(args.run_dir) / GUARD_EXIT
            tmp = done.with_name(f".{done.name}.{os.getpid()}.tmp")
            tmp.write_text(f"{code}\n")
            os.replace(tmp, done)


def follow(args, record):
    max_tokens = args.max_input_tokens or record.get("max_input_tokens", DEFAULT_MAX_INPUT_TOKENS)
    floor = args.floor_percent if args.floor_percent is not None else record.get("floor_percent", 5)
    deadline = time.monotonic() + 60 * args.max_minutes
    turns = record.setdefault("turns", [])
    awaiting = record.get("awaiting_follow_up")
    if args.follow_up and awaiting is None:
        now = retry(lambda: state(record, args.loop), pause=args.poll)
        if now["last_user"] == turns[-1]["user_index"] and not now["done"]:
            pass  # the follow-up's turn is already followed and still running: a stopped `wait`, run again
        else:
            # The caps of a follow-up count from now: the earlier turns already spent their own.
            arrived = now["last_user"] is not None and now["last_user"] > turns[-1]["user_index"]
            awaiting = record["awaiting_follow_up"] = {"after_user_index": turns[-1]["user_index"],
                                                       "since": stamp(), "input_tokens": now["input_tokens"]}
            save(args.run_dir, record)  # before the slot: a run awaiting its follow-up counts as live
            taken, live = take_slot(record, args.run_dir, force=arrived)
            cap = record.get("max_vm_workers", 4)
            if not taken:
                del record["awaiting_follow_up"]
                save(args.run_dir, record)
                print(f"vm_worker: {live} other VM workers are running (cap {cap}): no slot for a follow-up; "
                      f"send it only once `wait --follow-up` has a slot", file=sys.stderr)
                return 9
            if arrived and live >= cap:
                print(f"vm_worker: the follow-up message had already arrived with {live} other VM workers "
                      f"running (cap {cap}): its turn runs above the cap", file=sys.stderr)
    base = {"input_tokens": awaiting["input_tokens"] if awaiting else 0}
    turn, quota_misses, history_misses = None, 0, 0
    while True:
        recs = None
        try:
            recs = history(record["team"], record["project"], record["session"])
            st = state(record, args.loop, args.run_dir, recs)
            history_misses = 0
        except Exception as error:
            st, history_misses = {"error": str(error)[:120]}, history_misses + 1
        # A record with a sent brief but no check comes from a launch that failed before 3.20.0.
        check = record.get("launch_check") or ({"result": "pending"} if record.get("sent_at") else {})
        if recs is not None and check.get("result") == "pending":
            verdict, detail = launch_verdict(record, recs)  # the launch's check, left pending
            if verdict != "pending":
                record["launch_check"] = {"result": verdict, "detail": detail, "at": stamp()}
                save(args.run_dir, record)
            if verdict == "mismatch":
                return end_with_alert(args.run_dir, record, launch_alert(record, detail), 5, st,
                                      finished=bool(st.get("done")))
            if verdict == "pending" and minutes_since(record.get("sent_at")) > PENDING_MINUTES:
                return end_with_alert(args.run_dir, record, (
                    f"launch not confirmed {PENDING_MINUTES} minutes after the brief was sent, on runtime "
                    f"{record.get('runtime')}: {detail}; check the chat in the web app before relaunching"),
                    5, st, finished=bool(st.get("done")))
        user = st.get("last_user")
        if turn is None and user is not None:
            if awaiting is not None:
                if user > awaiting["after_user_index"]:  # the follow-up message has arrived
                    turn = {"user_index": user, "followed_from": awaiting["since"], **base}
                    turns.append(turn)
                    del record["awaiting_follow_up"]
                    awaiting = None
            elif turns and turns[-1]["user_index"] == user:
                turn = turns[-1]  # `wait` started again on the same turn
            else:
                turn = {"user_index": user, "followed_from": stamp(), **base}
                turns.append(turn)
            if turn is not None:
                save(args.run_dir, record)
        if turn is not None and st.get("done"):
            release_slot(record)
            save(args.run_dir, record)
            print(f"{stamp()} DONE {json.dumps(st)}")
            return 0
        try:
            left, quota_misses = weekly_remaining(record["team"]), 0
        except Exception:
            left, quota_misses = None, quota_misses + 1
        tokens = st.get("input_tokens", 0) - (turn or base)["input_tokens"]
        since = "since the follow-up" if turn is not None and turn.get("followed_from") and \
            len(turns) > 1 else "since launch"
        alert = None
        if history_misses >= 3:
            alert, code = "session history unreadable 3 times: the run cannot be followed", 4
        elif quota_misses >= 3:
            alert, code = "quota unreadable 3 times: budget unknown", 4
        elif left is not None and left < floor:
            alert, code = (f"quota floor: {left:.2f}% of the team's weekly quota remains (floor {floor}%); "
                           f"launch nothing more on Open Math OS until it is back above"), 7
        elif tokens > max_tokens:
            alert, code = f"budget: {tokens} input tokens {since} (cap {max_tokens})", 3
        elif turn is not None and st.get("loop"):
            alert, code = f"loop: last {args.loop} tool calls are all {st['loop']!r}", 3
        elif time.monotonic() > deadline:
            alert, code = (f"time limit of {args.max_minutes} minutes"
                           + ("; no follow-up message appeared" if awaiting is not None else "")), 2
        if alert:
            return end_with_alert(args.run_dir, record, alert, code, st,
                                  finished=turn is None and bool(st.get("done")))
        print(f"{stamp()} running {json.dumps(st)} tokens={tokens}/{max_tokens} "
              f"weekly_remaining={'?' if left is None else f'{left:.1f}%'}"
              + ("" if turn is not None else " (waiting for the follow-up message)"), flush=True)
        time.sleep(args.poll)


def stop(args):
    record = load(args.run_dir)
    interrupt(record)
    record.setdefault("alerts", []).append({"at": stamp(), "alert": "stopped by hand"})
    release_slot(record)
    save(args.run_dir, record)
    print("interrupted")
    return 0


def status(args):
    record = load(args.run_dir)
    st = state(record, args.loop, args.run_dir)
    try:
        left = round(weekly_remaining(record["team"]), 2)
    except Exception:
        left = None
    print(json.dumps({**st, "max_input_tokens": record.get("max_input_tokens", DEFAULT_MAX_INPUT_TOKENS),
                      "weekly_remaining_percent": left,
                      "awaiting_follow_up": "awaiting_follow_up" in record}))
    return 0


def tool_output(result):
    s = result.get("summary")
    if isinstance(s, str):
        try:
            s = json.loads(s)
        except ValueError:
            return s, False
    if isinstance(s, dict):
        output = s.get("output")
        return (output if isinstance(output, str) else ""), bool(s.get("truncated"))
    return ("" if s is None else str(s)), False


def fetch(args):
    """Download the files of the project's handoff/ folder and compare them with the SHA-256 the agent printed."""
    record = load(args.run_dir)
    recs = history(record["team"], record["project"], record["session"])
    printed = {}
    for r in recs:
        if r.get("kind") == "tool_result":
            for m in re.finditer(r"^([0-9a-f]{64})\s+\*?(\S+)$", tool_output(r)[0], re.M):
                name = os.path.basename(m.group(2))
                if name not in printed or "handoff/" in m.group(2):
                    printed[name] = m.group(1)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rt = Runtime(record["team"], wake=True)  # the VM often sleeps again before the handoff is fetched
    try:
        try:
            listing = rt.request("files.list", dir=record["project"], path="handoff")
        except RuntimeError as error:
            if "no such file" not in str(error):
                raise
            print(json.dumps({"error": "the run left no handoff/ folder (it stopped before its first copy, "
                                       "for instance at a cap): send a follow-up asking the agent to copy its "
                                       "owned files and log into handoff/ and print them, then fetch again"}))
            return 1
        names = [e["name"] for e in listing.get("entries", []) if e.get("kind") == "file"]
        report = {}
        for name in names:
            if (not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\\" in name
                    or (out_dir / name).is_symlink()):
                report[str(name)] = {"error": "unsafe file name, not downloaded", "match": False}
                continue
            data = download(rt, record["project"], f"handoff/{name}")
            target = out_dir / name
            target.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            report[name] = {"bytes": len(data), "sha256": digest, "printed_sha256": printed.get(name),
                            "match": None if name not in printed else printed[name] == digest}
    finally:
        rt.close()
    print(json.dumps(report, indent=1))
    return 0 if report and all(r["match"] is not False for r in report.values()) else 1


def runtime(args):
    """Print the runtime version the platform runs and whether this script can drive it; launch nothing."""
    opened = open_current(team_id(args.team), args.wake)
    version, ipc = opened.get("version"), opened.get("ipc_version")
    usable = None if ipc is None else ipc == IPC
    print(json.dumps({"state": opened.get("state"), "version": version, "ipc_version": ipc,
                      "tested_runtime": TESTED_RUNTIME, "ipc_spoken": IPC, "tested": version == TESTED_RUNTIME,
                      "usable": usable}))
    if usable is None:
        print("vm_worker: the platform reported no IPC version"
              + ("" if args.wake else ": the VM may be asleep, try again with --wake"), file=sys.stderr)
        return 1
    return 0 if usable else 5


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("launch", help="create a project with training off and start one chat")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--display-name", required=True, help="new project name, unique in the team")
    p.add_argument("--session", required=True, help="chat name: a-z, 0-9, dot, dash, underscore")
    p.add_argument("--brief", required=True,
                   help="brief file; {PROJECT_REPO} becomes the agent's path to the new project's folder")
    p.add_argument("--upload", action="append", default=[], metavar="FILE",
                   help="file to upload to the project's folder before sending the brief (checked by SHA-256)")
    p.add_argument("--model", required=True, help="e.g. moonshotai/kimi-k3.1-pro")
    p.add_argument("--effort", required=True, help="e.g. high; Kimi accepts low, high and max")
    p.add_argument("--max-input-tokens", type=int, default=DEFAULT_MAX_INPUT_TOKENS,
                   help="the run's own input-token cap, kept for `wait` (default 20 million)")
    p.add_argument("--max-minutes", type=float, default=DEFAULT_MAX_MINUTES,
                   help="the run's time limit, kept for `wait` (default 45; raise it for a hard node)")
    p.add_argument("--no-footer", action="store_true",
                   help="do not append the standard rules to the brief (for a brief that already has them)")
    p.add_argument("--no-guard", action="store_true",
                   help="start no guard: nothing then enforces the run's caps until a `wait` follows it")
    p.add_argument("--floor-percent", type=float, default=5,
                   help="share of the team's weekly quota left untouched (lower it only on the user's "
                        "instruction)")
    p.add_argument("--max-vm-workers", type=int, default=4,
                   help="cap on running VM workers launched by this script, across campaigns")
    p.add_argument("--slots-dir", default="~/.cache/lean-orchestrator/vm-slots",
                   help="where each running run holds its slot file (shared by all campaigns)")
    p.add_argument("--verify-seconds", type=float, default=DEFAULT_VERIFY_SECONDS,
                   help="how long `launch` waits for the first model call to check the model and effort "
                        "(default 120); `wait` finishes the check after that")
    p.add_argument("--team")
    w = sub.add_parser("wait", help="follow the run; interrupt it on a limit")
    w.add_argument("--run-dir", required=True)
    w.add_argument("--max-minutes", type=float, default=None,
                   help="the run's time limit (default: the launch's, 45 minutes unless set there)")
    w.add_argument("--max-input-tokens", type=int, default=0,
                   help="the run's own input-token cap (default: the launch's)")
    w.add_argument("--floor-percent", type=float,
                   help="interrupt when less than this share of the team's weekly quota remains "
                        "(default: the launch's floor)")
    w.add_argument("--loop", type=int, default=15, help="identical tool calls that count as a loop")
    w.add_argument("--poll", type=float, default=60)
    w.add_argument("--follow-up", action="store_true",
                   help="run right after sending a follow-up: wait for that message, then follow its "
                        "turn, with the caps counted from now")
    w.add_argument("--guard", action="store_true",
                   help="the guard `launch` starts: follow the run and leave its exit code for `wait`")
    s = sub.add_parser("stop", help="interrupt the run")
    s.add_argument("--run-dir", required=True)
    t = sub.add_parser("status", help="one line about the run")
    t.add_argument("--run-dir", required=True)
    t.add_argument("--loop", type=int, default=15)
    f = sub.add_parser("fetch", help="download the handoff/ folder and check the printed SHA-256")
    f.add_argument("--run-dir", required=True)
    f.add_argument("--out", required=True)
    r = sub.add_parser("runtime", help="print the platform's runtime version and whether this script can "
                                       "drive it; launch nothing")
    r.add_argument("--wake", action="store_true", help="wake the VM if it is asleep")
    r.add_argument("--team")
    args = parser.parse_args()
    try:
        return {"launch": launch, "wait": wait, "stop": stop, "status": status, "fetch": fetch,
                "runtime": runtime}[args.action](args)
    except Exit as error:
        print(f"vm_worker: {error}" + ("; use the browser route until vm_worker.py is updated"
                                       if error.code == 5 else ""), file=sys.stderr)
        return error.code
    except (OSError, RuntimeError, KeyError, ValueError) as error:
        print(f"vm_worker: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regression cases of the orchestrator's scripts, without a model, a network or a Lean build.

Each case reproduces a defect found by the 13 November 2026 audit and checks its fix: a freeze record
with no target, unreadable Codex accounts, the Open Math OS Platform key in a Codex worker's
environment, a UTF-8 character split at a resumed attempt's offset, a sleeping VM, a rerun
`wait --follow-up`, VM slots for follow-up turns, and, with SSH, scp and tmux replaced by local
stand-ins, `node_worker.sh`'s duplicate launches, key file, lost connection and failed builds.
Later cases cover the decision aids of 14 November 2026: `wave_check.py`'s unknown counts and work
in flight, the axiom gate of `freeze_check.py check --axioms` (its parser only: the
probe needs Lake), and `lean-publication`'s `publication_scan.py` on throwaway Git repositories;
and those of 17 November 2026: the Open Math OS time limit by default, and `checklist_hook.py`;
and that of 20 November 2026: the Claude API pools in `wave_check.py`; and those of 22 November 2026, from
an external review: `node_worker.sh` pushing only to the project on the node, and `publication_scan.py`
incomplete when Git fails and searching file names.
Every file it writes is under a temporary directory.
"""
from argparse import Namespace
from datetime import datetime, timezone
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

# Fake home paths, built at run time so that a publication scan of this file finds none.
MAC_HOME, LINUX_HOME = "/" + "Users/someone", "/" + "home/someone"


sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "lean-orchestrator" / "scripts"
PUBLICATION_SCAN = SCRIPTS.parents[1] / "lean-publication" / "scripts" / "publication_scan.py"
# Git without the user's configuration, so signing, hooks or prefixes set there change nothing.
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
RESULTS = []


def module(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def case(function):
    try:
        function()
        RESULTS.append((function.__name__, None))
    except Exception as error:  # report every case, keep going
        RESULTS.append((function.__name__, f"{type(error).__name__}: {error}"))
    return function


def run(*args, env=None, cwd=None, stdin=None):
    # Never the caller's stdin: a command run in the background can hold it open forever.
    return subprocess.run(args, capture_output=True, text=True, env=env, cwd=cwd, input=stdin,
                          stdin=subprocess.DEVNULL if stdin is None else None, timeout=300)


def python(script, *args, env=None):
    return run(sys.executable, "-I", "-B", str(SCRIPTS / script), *args, env=env)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


# freeze_check.py

@case
def freeze_record_without_targets_refused():
    with tempfile.TemporaryDirectory() as tmp:
        found = python("freeze_check.py", "record", "--out", f"{tmp}/r.json", "--root", tmp)
        check(found.returncode == 2 and "nothing to freeze" in found.stderr, f"{found.returncode} {found.stderr}")
        check(not Path(f"{tmp}/r.json").exists(), "a record was written")


def project(tmp):
    """A project folder inside TMP, so that the record (TMP/r.json) stays outside it."""
    root = Path(tmp, "p")
    root.mkdir()
    root.joinpath("A.lean").write_text("theorem a : True := trivial\n")
    return str(root)


@case
def freeze_check_of_empty_record_fails():
    with tempfile.TemporaryDirectory() as tmp:
        root = project(tmp)
        made = python("freeze_check.py", "record", "--out", f"{tmp}/r.json", "--root", root, "--file", "A.lean")
        check(made.returncode == 0, made.stderr)
        data = json.loads(Path(tmp, "r.json").read_text())
        data["files"] = []  # as if the record had been written by a version that accepted no target
        Path(tmp, "r.json").write_text(json.dumps(data))
        found = python("freeze_check.py", "check", f"{tmp}/r.json", "--root", root)
        check(found.returncode == 1 and "NONE" in found.stdout and found.stdout.rstrip().endswith("FAIL"),
              found.stdout)


@case
def freeze_record_refuses_a_record_in_reach_or_before_the_first_build():
    with tempfile.TemporaryDirectory() as tmp:
        root = project(tmp)
        inside = python("freeze_check.py", "record", "--out", f"{root}/r.json", "--root", root, "--file", "A.lean")
        check(inside.returncode == 2 and "inside the project" in inside.stderr, inside.stderr)
        Path(root, "lakefile.toml").write_text('name = "p"\n')
        fresh = python("freeze_check.py", "record", "--out", f"{tmp}/r.json", "--root", root, "--file", "A.lean")
        check(fresh.returncode == 2 and "lake-manifest.json does not exist yet" in fresh.stderr, fresh.stderr)
        check(not Path(tmp, "r.json").exists() and not Path(root, "r.json").exists(), "a record was written")


@case
def freeze_lexer_accepts_proofs_and_rejects_commands():
    """The gate between a hole and its fill: proof text passes, anything Lean would read as a command fails."""
    fc = module("freeze_check")
    fills = {
        "by\n    simp": [],
        "by\n    open Nat in simp": [],
        "by\n    set_option maxRecDepth 2000 in simp": [],
        "by\n    -- theorem fake : False\n    simp": [],
        'by\n    have : "theorem" = "theorem" := rfl\n    simp': [],
        "by\n    have : 'a' = 'a' := rfl\n    simp": [],
        "by\n    simp\nlocal instance : Inhabited Nat := ⟨0⟩": ["command 'local'", "command 'instance'"],
        "by\n    simp\nopen Nat": ["'open' without `in` and the rest of the proof"],
        "by\n    simp\nset_option maxRecDepth 2000": ["'set_option' without `in` and the rest of the proof"],
        "by\n    simp\n#exit": ["command '#exit'"],
        "by\n    simp /- open": ["a comment is opened and not closed"],
        "by\n    simp\ntheorem extra : True := trivial": ["command 'theorem'"],
        "by\n    simp\nattribute [simp] Nat.add_comm": ["command 'attribute'"],
        "by\n    simp\nend Foo": ["command 'end'"],
    }
    wrong = {fill: got for fill, want in fills.items() if (got := fc.fill_problems(fill)) != want}
    check(not wrong, wrong)
    approved = "theorem a : True := by\n  sorry\n"
    check(fc.match_holes(approved, "theorem a : True := by\n  trivial\n") == (None, [(2, "  trivial")]),
          "a filled hole was not matched")
    check(fc.match_holes(approved, "theorem a : False := by\n  trivial\n") == (1, None),
          "a changed statement was not reported at its line")


@case
def freeze_axiom_results_from_probe_output():
    fc = module("freeze_check")
    decls = ["A.ok", "A.hole", "A.extra", "A.gone", "A.lost"]
    output = ("/tmp/probe.lean:1:0: info: [axioms n1] 0 uses: propext Classical.choice Quot.sound\n"
              "[axioms n1] 1 uses: propext sorryAx\n[axioms n1] 2 uses: A.myAxiom\n[axioms n1] 3 missing\n"
              "[axioms forged] 4 uses: propext\n[axioms n1] end\n")
    states = [state for _, state in fc.axiom_results(output, decls, "n1")]
    check(states[0] == "OK" and "sorryAx" in states[1] and "A.myAxiom" in states[2]
          and states[3].startswith("MISSING") and states[4].startswith("NO RESULT"), states)
    cut = [state for _, state in fc.axiom_results(output.replace("[axioms n1] end\n", ""), decls, "n1")]
    check(all(state.startswith("NO RESULT") for state in cut), cut)
    none = fc.axiom_results("[axioms n1] 0 uses: \n[axioms n1] end\n", ["A.rfl"], "n1")
    check(none == [("axioms of A.rfl (none)", "OK")], none)
    probe = fc.axiom_probe(["P.Main"], ["A.ok"], "n1")
    check("import P.Main" in probe and "collectAxioms" in probe and "#[`A.ok]" in probe
          and "{" not in probe.replace("{i}", "").replace("{used}", ""), probe)


@case
def freeze_check_axioms_without_a_module_fails():
    with tempfile.TemporaryDirectory() as tmp:
        root = project(tmp)
        made = python("freeze_check.py", "record", "--out", f"{tmp}/r.json", "--root", root, "--file", "A.lean")
        check(made.returncode == 0, made.stderr)
        found = python("freeze_check.py", "check", f"{tmp}/r.json", "--root", root, "--axioms", "a",
                       "--lake", f"{tmp}/no-lake")
        check(found.returncode == 1 and "axioms of a: NOT CHECKED (no module" in found.stdout
              and found.stdout.rstrip().endswith("FAIL"), found.stdout)


# codex_worker.py

@case
def codex_unreadable_accounts_are_not_a_quota_floor():
    cw = module("codex_worker")
    args = Namespace(accounts="accounts.json", codex="codex", resume=None, account="auto")
    cw.codex_accounts = lambda path, codex: ([{"name": "a", "error": "codex: not found", "eligible": False},
                                             {"name": "b", "error": "timed out", "eligible": False}], None)
    account, error = cw.pick_account(args)
    check(account is None and "no Codex account could be read" in error and "floor" not in error, error)
    cw.codex_accounts = lambda path, codex: ([{"name": "a", "error": "timed out", "eligible": False},
                                             {"name": "b", "eligible": False, "headroom": -3}], None)
    account, error = cw.pick_account(args)
    check(account is None and "floor" in error and "unreadable" in error, error)


@case
def codex_worker_never_gets_the_platform_key():
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp, "codex")
        fake.write_text('#!/bin/zsh\ncat >/dev/null\n'
                        'print "platform=${+OPENMATHOS_PLATFORM_KEY} api=${+OPENMATHOS_API_KEY}" > "$FAKE_OUT"\n')
        fake.chmod(0o755)
        Path(tmp, "task").mkdir()
        Path(tmp, "task", "brief.md").write_text("brief\n")
        env = {**os.environ, "OPENMATHOS_PLATFORM_KEY": "dummy-platform", "OPENMATHOS_API_KEY": "dummy-api",
               "FAKE_OUT": f"{tmp}/env.txt"}
        found = python("codex_worker.py", "launch", "--task-dir", f"{tmp}/task", "--cd", tmp, "--model", "m",
                       "--effort", "high", "--codex", str(fake), "--accounts", f"{tmp}/no-accounts.json",
                       env=env)
        check(found.returncode == 0, found.stdout + found.stderr)
        check(Path(tmp, "env.txt").read_text().strip() == "platform=0 api=1",
              Path(tmp, "env.txt").read_text())


@case
def codex_split_utf8_character_at_resume_offset():
    cw = module("codex_worker")
    with tempfile.TemporaryDirectory() as tmp:
        attempt = Path(tmp, "attempt-1")
        attempt.mkdir()
        attempt.joinpath("events.jsonl").write_bytes(b'{"type": "turn.completed", "usage": {"x": 1}}\n'
                                                     b'{"type": "cut \xc3\n')
        log = Path(tmp, "rollout.jsonl")
        log.write_bytes('{"m": "⊢⊢"}\n{"total_token_usage": {"input_tokens": 5}}\n'.encode())
        info = cw.session_settings(attempt, "m", "high", resumed_from=(str(log), 8), home=tmp)
        check(info["usage"] == {"input_tokens": 5}, info)


@case
def codex_open_math_os_attempts_stop_at_45_minutes_by_default():
    cw = module("codex_worker")
    check(cw.time_limit(None, "openmathos") == (45, "provider default"), cw.time_limit(None, "openmathos"))
    check(cw.time_limit(None, None) == (0, "none"), "a limit without a provider")
    check(cw.time_limit(180.0, "openmathos") == (180.0, "explicit"), "an explicit limit was replaced")
    check(cw.time_limit(0.0, "openmathos") == (0.0, "explicit"), "an explicit 0 must mean no limit")
    # Every key of PROVIDERS reaches Codex as `-c model_providers.<name>.<key>`: the default must not be one.
    check(all("minute" not in key for key in cw.PROVIDERS["openmathos"]), cw.PROVIDERS["openmathos"])


FAKE_PS = '#!/bin/zsh\n[[ -e $PS_BROKEN ]] && exit 1\nexec /bin/ps "$@"\n'


def launch_env(tmp, worker):
    """A task, a stand-in `codex` running WORKER, and a `ps` that fails once the file $PS_BROKEN exists."""
    bin_dir = Path(tmp, "bin")
    bin_dir.mkdir()
    for name, text in (("ps", FAKE_PS), ("codex", "#!/bin/zsh\ncat >/dev/null\n" + worker)):
        bin_dir.joinpath(name).write_text(text)
        bin_dir.joinpath(name).chmod(0o755)
    Path(tmp, "task").mkdir()
    Path(tmp, "task", "brief.md").write_text("brief\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "PS_BROKEN": f"{tmp}/ps-broken",
           "MARK": f"{tmp}/mark"}
    args = ("--task-dir", f"{tmp}/task", "--cd", tmp, "--model", "m", "--effort", "high",
            "--codex", str(bin_dir / "codex"), "--accounts", f"{tmp}/no-accounts.json")
    return env, args


def gone(pid, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


@case
def codex_brief_gets_the_standard_rules():
    """The launcher appends the standard rules to a first brief: the editing or the read-only variant, or none."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = launch_env(tmp, "")
        Path(tmp, "bin", "codex").write_text('#!/bin/zsh\ncat > "$MARK"\n')  # keeps the brief it receives
        seen = {}
        for name, extra in (("edit", ()), ("read-only", ("--sandbox", "read-only")), ("none", ("--no-footer",))):
            found = python("codex_worker.py", "launch", *args, *extra, env=env)
            check(found.returncode == 0, found.stdout + found.stderr)
            seen[name] = Path(tmp, "mark").read_text()
        check(seen["edit"].startswith("brief\n") and "Standard rules of every attempt" in seen["edit"]
              and "two materially different" in seen["edit"] and "a plan, or a judgement" in " ".join(seen["edit"].split())
              and "namespace named after your node" in seen["edit"], seen["edit"])
        check("Standard rules of every read-only attempt" in seen["read-only"]
              and "Change no file" in seen["read-only"], seen["read-only"])
        check(seen["none"] == "brief\n", seen["none"])
        settings = json.loads(Path(tmp, "task", "attempt-1", "settings.json").read_text())
        check(settings["requested"]["brief_footer"] is True, settings["requested"])


@case
def vm_time_limit_is_kept_from_the_launch():
    vm = module("vm_worker")
    seen = []
    vm.follow = lambda args, record: seen.append(args.max_minutes) or 0
    with tempfile.TemporaryDirectory() as tmp:
        for stored, given in ((60, None), (None, None), (60, 30)):
            record = {"team": "t", "project": "p", "session": "s"} | ({"max_minutes": stored} if stored else {})
            Path(tmp, "run.json").write_text(json.dumps(record))
            vm.wait(Namespace(run_dir=tmp, max_minutes=given, follow_up=False))
    check(seen == [60, 40, 30], seen)  # the launch's limit; 40 for a run launched before 3.22.0; `wait`'s own
    check("Handoff: copy the owned files" in vm.FOOTER and "test ! -L" in vm.FOOTER
          and "every 10 minutes" in vm.FOOTER and "a plan, or a judgement" in " ".join(vm.FOOTER.split()), "the VM footer")


@case
def vm_guard_enforces_caps_and_wait_attaches():
    """`launch`'s guard follows the run and leaves its code; a later `wait` attaches to it, or follows itself."""
    vm = module("vm_worker")
    calls = []
    vm.follow = lambda args, record: calls.append(args.run_dir) or 3
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "run.json").write_text(json.dumps({"team": "t", "project": "p", "session": "s",
                                                    "turns": [{"user_index": 0}]}))
        code = vm.wait(Namespace(run_dir=tmp, max_minutes=None, follow_up=False, guard=True, poll=0))
        check(code == 3 and Path(tmp, "guard.exit").read_text() == "3\n", f"guard: {code}")
        # A live guard: `wait` waits for its result instead of following the run a second time.
        Path(tmp, "guard.exit").unlink()
        sleeper = subprocess.Popen(["sleep", "30"])
        try:
            Path(tmp, "guard.json").write_text(json.dumps({"pid": sleeper.pid}))
            Path(tmp, "wait.log").write_text("running\nALERT budget: 21000000 input tokens since launch\n")
            calls.clear()
            done = threading.Timer(0.3, lambda: Path(tmp, "guard.exit").write_text("3\n"))
            done.start()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = vm.wait(Namespace(run_dir=tmp, max_minutes=None, follow_up=False, poll=0.1))
            check(code == 3 and calls == [] and "ALERT budget" in out.getvalue(), f"{code} {calls} {out.getvalue()}")
        finally:
            sleeper.kill()
            sleeper.wait()
        # A guard gone without a result: `wait` follows the run itself.
        Path(tmp, "guard.exit").unlink()
        with contextlib.redirect_stderr(io.StringIO()):
            code = vm.wait(Namespace(run_dir=tmp, max_minutes=None, follow_up=False, poll=0.1))
        check(code == 3 and calls == [tmp], f"no fallback: {code} {calls}")
        # After a follow-up, the guard (which followed the launch's turn only) is ignored.
        Path(tmp, "guard.exit").write_text("0\n")
        Path(tmp, "run.json").write_text(json.dumps({"team": "t", "project": "p", "session": "s",
                                                    "turns": [{"user_index": 0}, {"user_index": 3}]}))
        calls.clear()
        code = vm.wait(Namespace(run_dir=tmp, max_minutes=None, follow_up=False, poll=0.1))
        check(code == 3 and calls == [tmp], f"a follow-up's turn took the guard's result: {code} {calls}")


@case
def codex_failing_ps_launches_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        env, args = launch_env(tmp, 'touch "$MARK"\n')
        Path(tmp, "ps-broken").touch()
        found = python("codex_worker.py", "launch", *args, env=env)
        check(found.returncode == 2 and "process inspection unavailable" in found.stdout, found.stdout + found.stderr)
        check(not Path(tmp, "mark").exists(), "a worker was started although it could not be followed")


@case
def codex_time_limit_stops_the_worker_when_ps_breaks():
    """The worker breaks `ps` once running: the time limit still stops it and its group, nothing survives."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = launch_env(tmp, 'sleep 60 &\nprint $! > "$MARK"\nsleep 1\ntouch "$PS_BROKEN"\nwait\n')
        started = time.monotonic()
        found = python("codex_worker.py", "launch", *args, "--max-minutes", "0.05", "--grace", "2", env=env)
        check(found.returncode == 124 and time.monotonic() - started < 30, found.stdout + found.stderr)
        worker = json.loads(Path(tmp, "task", "attempt-1", "process.json").read_text())["pid"]
        child = int(Path(tmp, "mark").read_text())
        check(gone(worker) and gone(child), f"still running: worker {worker}, child {child}")
        state = python("codex_worker.py", "status", "--task-dir", f"{tmp}/task", env=env)
        check(json.loads(state.stdout)["state"] == "unverified", state.stdout)
        cancel = python("codex_worker.py", "cancel", "--task-dir", f"{tmp}/task", env=env)
        check(cancel.returncode == 3, cancel.stdout)


# checklist_hook.py

@case
def checklist_hook_prints_the_checklist_and_the_plan():
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "PLAN.md").write_text("plan\n")
        env = {**os.environ, "CLAUDE_PROJECT_DIR": tmp}
        found = run(sys.executable, "-I", "-B", str(SCRIPTS / "checklist_hook.py"), "--plan", "PLAN.md",
                    env=env, stdin=json.dumps({"source": "compact", "session_id": "s"}))
        out = found.stdout
        check(found.returncode == 0 and "session compacted" in out and "Plan: PLAN.md\n" in out, out + found.stderr)
        check("**Dispatch**" in out and "**Close or hand off**" in out, out)
        check("## " not in out, "the next section of the profile was printed")
        missing = run(sys.executable, "-I", "-B", str(SCRIPTS / "checklist_hook.py"), "--plan", "GONE.md",
                      "--unknown", env=env, stdin="not json")
        check(missing.returncode == 0 and "not found" in missing.stdout and "session started" in missing.stdout,
              missing.stdout + missing.stderr)


# vm_worker.py

RUNNING = [{"kind": "user"}, {"kind": "model_call", "input_tokens": 10}, {"kind": "turn_complete"},
           {"kind": "user"}, {"kind": "model_call", "input_tokens": 10}]
DONE = RUNNING + [{"kind": "turn_complete"}]


def vm_module(histories):
    """vm_worker with the platform replaced: `history` answers HISTORIES in turn, the last one repeated."""
    vm = module("vm_worker")
    calls = []

    def history(team, project, session):
        calls.append(1)
        return histories[min(len(calls), len(histories)) - 1]
    vm.history = history
    vm.weekly_remaining = lambda team: 50.0
    return vm


def follow_args(run_dir, follow_up):
    return Namespace(run_dir=run_dir, follow_up=follow_up, max_input_tokens=0, floor_percent=None,
                     max_minutes=1, loop=15, poll=0)


def follow(vm, args, record):
    """vm.follow with its progress lines kept out of the test report."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return vm.follow(args, record)


def vm_record(tmp, **extra):
    return {"team": "t", "project": "p", "session": "s", "max_input_tokens": 10**9,
            "slot": f"{tmp}/slots/p.json",
            "turns": [{"user_index": 0, "followed_from": "a", "input_tokens": 0},
                      {"user_index": 3, "followed_from": "b", "input_tokens": 0}], **extra}


@case
def vm_sleeping_vm_is_not_a_protocol_change():
    vm = module("vm_worker")
    vm.open_vm = lambda team, version, wake, ticket=True, tries=150: {"state": "asleep"}
    try:
        vm.negotiate("t", False)
        raise AssertionError("no error for a sleeping VM")
    except vm.Exit as error:
        raise AssertionError(f"exit {error.code}: {error}")
    except RuntimeError as error:
        check("asleep" in str(error), str(error))
    vm.open_vm = lambda team, version, wake, ticket=True, tries=150: {"state": "ready", "ipc_version": 7,
                                                                       "version": "9.9.9"}
    try:
        vm.negotiate("t", False)
        raise AssertionError("no error for another IPC version")
    except vm.Exit as error:
        check(error.code == 5, str(error))


@case
def vm_newer_runtime_named_by_a_426_is_opened():
    vm = module("vm_worker")
    asked = []

    def post(operation, body, timeout=60):
        asked.append(body["version"])
        if body["version"] != "0.57.0":
            return "426", '{"error": "This VM runs Open Math OS 0.57.0; update the app."}'
        return "200", json.dumps({"state": "ready", "version": "0.57.0", "ipc_version": vm.IPC, "ticket": "t"})
    vm.post = post
    with contextlib.redirect_stderr(io.StringIO()):
        opened, version = vm.negotiate("t", False)
    check(version == "0.57.0" and asked[0] == vm.TESTED_RUNTIME and "0.57.0" in asked[1:], asked)
    vm.post = lambda operation, body, timeout=60: (
        ("426", "This VM runs Open Math OS 0.57.0; update the app.") if body["version"] != "0.57.0"
        else ("200", json.dumps({"state": "ready", "version": "0.57.0", "ipc_version": 7, "ticket": "t"})))
    try:
        vm.negotiate("t", False)
        raise AssertionError("another IPC version was accepted")
    except vm.Exit as error:
        check(error.code == 5, str(error))


@case
def vm_fetch_without_handoff_folder_explains():
    vm = vm_module([[]])

    class Runtime:
        def __init__(self, team, wake=True):
            pass

        def request(self, operation, **fields):
            raise RuntimeError('files.list: invalid_input: "handoff": no such file or directory')

        def close(self):
            pass
    vm.Runtime = Runtime
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "run.json").write_text(json.dumps({"team": "t", "project": "p", "session": "s"}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = vm.fetch(Namespace(run_dir=tmp, out=f"{tmp}/out"))
        check(code == 1 and "no handoff/ folder" in out.getvalue() and "follow-up" in out.getvalue(),
              f"{code} {out.getvalue()}")


@case
def vm_follow_up_wait_run_again_resumes_the_turn():
    vm = vm_module([RUNNING, RUNNING, DONE])
    vm.take_slot = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a slot was taken again"))
    with tempfile.TemporaryDirectory() as tmp:
        record = vm_record(tmp)
        code = follow(vm, follow_args(tmp, True), record)
        check(code == 0 and "awaiting_follow_up" not in record, f"{code} {record}")


@case
def vm_unconfirmed_launch_is_stopped_after_ten_minutes():
    """A launch that failed after sending the brief left no check: `wait` finishes it, and stops a silent run."""
    brief = {"kind": "user", "id": "u-1", "text": "brief", "settings": {"model": "m", "reasoning_effort": "high"}}
    vm = vm_module([[brief]])  # the brief arrived as sent; no model call ever came
    stops = []
    vm.interrupt = lambda record: stops.append(record["session"])
    sha = hashlib.sha256(b"brief").hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        sent = datetime.fromtimestamp(time.time() - 11 * 60, timezone.utc).isoformat(timespec="seconds")
        record = vm_record(tmp, turns=[], model="m", effort="high", message_id="u-1", brief_sha256=sha,
                           runtime="0.57.0", sent_at=sent)
        code = follow(vm, follow_args(tmp, False), record)
        check(code == 5 and stops == ["s"], f"{code} {stops} {record.get('alerts')}")
        check("not confirmed 10 minutes" in record["alerts"][-1]["alert"], record["alerts"])
        record = vm_record(tmp, turns=[], model="m", effort="high", message_id="u-1", brief_sha256=sha,
                           runtime="0.57.0", sent_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           launch_check={"result": "pending", "detail": "launch failed after the brief was sent"})
        vm.history = lambda team, project, session: [brief, {"kind": "turn_complete"}]
        code = follow(vm, follow_args(tmp, False), record)
        check(code != 5, f"a recent unconfirmed launch was stopped: {code} {record.get('alerts')}")


@case
def vm_follow_up_without_a_free_slot_is_refused():
    vm = vm_module([DONE])
    vm.live_slots = lambda slots_dir: ["a.json", "b.json", "c.json", "d.json"]
    with tempfile.TemporaryDirectory() as tmp:
        record = vm_record(tmp, max_vm_workers=4)
        code = follow(vm, follow_args(tmp, True), record)
        check(code == 9 and "awaiting_follow_up" not in record, f"{code} {record}")
        check(not Path(tmp, "slots", "p.json").exists(), "a slot file was written")


@case
def vm_follow_up_holds_a_slot_until_its_turn_ends():
    answered = DONE + [{"kind": "user"}, {"kind": "model_call", "input_tokens": 10}, {"kind": "turn_complete"}]
    vm = vm_module([DONE, answered])
    vm.live_slots = lambda slots_dir: []
    seen = []
    take = vm.take_slot

    def spy(record, run_dir, force=False):
        result = take(record, run_dir, force)
        seen.append(Path(record["slot"]).exists())
        return result
    vm.take_slot = spy
    with tempfile.TemporaryDirectory() as tmp:
        record = vm_record(tmp)
        code = follow(vm, follow_args(tmp, True), record)
        check(code == 0 and seen == [True], f"{code} {seen}")
        check(not Path(tmp, "slots", "p.json").exists(), "the slot was not released")
        check(record["turns"][-1]["user_index"] == 6, record["turns"])


@case
def vm_run_awaiting_its_follow_up_counts_as_live():
    vm = vm_module([DONE])
    with tempfile.TemporaryDirectory() as tmp:
        slots, run_dir = Path(tmp, "slots"), Path(tmp, "run")
        slots.mkdir()
        run_dir.mkdir()
        slots.joinpath("p.json").write_text(json.dumps({"run_dir": str(run_dir)}))
        record = {"team": "t", "project": "p", "session": "s", "awaiting_follow_up": {"after_user_index": 3}}
        run_dir.joinpath("run.json").write_text(json.dumps(record))
        check(vm.live_slots(slots) == ["p.json"], "a run awaiting its follow-up was counted as finished")
        del record["awaiting_follow_up"]
        run_dir.joinpath("run.json").write_text(json.dumps(record))
        check(vm.live_slots(slots) == [] and not slots.joinpath("p.json").exists(), "a finished run kept its slot")


@case
def vm_unreadable_slot_or_run_record_keeps_its_slot():
    vm = vm_module([DONE])
    with tempfile.TemporaryDirectory() as tmp:
        slots, run_dir = Path(tmp, "slots"), Path(tmp, "run")
        slots.mkdir()
        run_dir.mkdir()
        run_dir.joinpath("run.json").write_text("{not json")
        slots.joinpath("bad-run.json").write_text(json.dumps({"run_dir": str(run_dir)}))
        slots.joinpath("gone-run.json").write_text(json.dumps({"run_dir": str(Path(tmp, "gone"))}))
        slots.joinpath("bad-slot.json").write_text("{not json")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            live = vm.live_slots(slots)
        check(live == ["bad-run.json", "bad-slot.json", "gone-run.json"], live)
        check(all(slots.joinpath(n).exists() for n in live), "an unreadable slot was deleted")
        check(err.getvalue().count("counted as running") == 3, err.getvalue())


@case
def vm_weekly_remaining_is_exact_at_the_floor():
    vm = module("vm_worker")
    vm.call = lambda op, body, timeout=60: {"windows": [{"window": "week", "limit_usd": 100, "spent_usd": 90}]}
    left = vm.weekly_remaining("t")
    check(left == 10.0 and not left < 10, left)


# wave_check.py

PS_SAMPLE = """\
 101 codex exec --model moonshotai/kimi-k3.1-pro -c model_provider="openmathos" --json --output-last-message /t/r.md
 101 /opt/node codex-helper
 202 codex exec --model gpt-6-astra -c sandbox_mode="read-only" --json --output-last-message /t/a.md
 303 claude -p --model opus --restricted --tools Read,Grep,Glob --permission-mode dontAsk
 404 claude -p --model opus --restricted --tools Read,Edit,Write,Bash(lean-build:*) --permission-mode dontAsk
 505 /bin/zsh -c grep codex exec
"""


def wave(**overrides):
    r = {"open_math": {"remaining_percent": 95.0, "room": 90.0}, "codex": [{"name": "a", "room": 40, "server_block": False}],
         "claude_workers": [], "machine": {"kimi": 0, "codex": 0, "claude": 0, "compiling": 0, "lean": 0}, "vm_slots": 0}
    r.update(overrides)
    return r


@case
def wave_check_counts_workers_by_kind():
    wc = module("wave_check")
    counts = wc.parse_ps(PS_SAMPLE)
    check(counts == {"kimi": 1, "codex": 1, "claude": 2, "compiling": 2}, counts)


@case
def wave_check_flags_idle_open_math_and_the_cap():
    wc = module("wave_check")
    notes = wc.notes(wave(), 5, 4)
    check(any("is above its floor" in n for n in notes) and any("Open Math OS is idle" in n for n in notes), notes)
    busy = wave(machine={"kimi": 3, "codex": 2, "claude": 0, "compiling": 5, "lean": 9}, vm_slots=1,
                codex=[{"name": "a", "room": -2, "server_block": False}, {"name": "b", "room": 30, "server_block": True}])
    notes = wc.notes(busy, 5, 4)
    check(not any("idle" in n for n in notes), notes)
    check(any("machine cap reached" in n and "3 of 4 slots free" in n for n in notes), notes)
    check(any("every Codex account" in n for n in notes), notes)
    low = wc.notes(wave(open_math={"remaining_percent": 4.0, "room": -1.0}), 5, 4)
    check(any("at or below its floor" in n for n in low) and not any("is above its floor" in n for n in low), low)
    # Four Lean processes and no counted worker (an editor, a reviewer, the coordinator's build): no free place.
    lean_busy = wc.notes(wave(machine={"kimi": 0, "codex": 0, "claude": 0, "compiling": 0, "lean": 4}), 5, 4)
    check(any("Lean cap reached (4 of 4" in n for n in lean_busy)
          and not any("places free," in n for n in lean_busy), lean_busy)


@case
def wave_check_ignores_stale_claude_readings():
    wc = module("wave_check")
    fresh = datetime.now(timezone.utc).isoformat()
    accounts = [{"name": "old", "room": 50, "observed_at": "2026-11-01T00:00:00+00:00", "stale": True, "active": 0,
                 "blocked": False},
                {"name": "new", "room": 50, "observed_at": fresh, "stale": False, "active": 0, "blocked": False},
                {"name": "auth", "room": 50, "observed_at": fresh, "stale": False, "active": 0, "blocked": True}]
    notes = wc.notes(wave(claude_workers=accounts), 5, 4)
    named = [n for n in notes if "Claude worker account" in n]
    check(len(named) == 1 and "account new" in named[0], named)
    check(wc.stale("2026-11-01T00:00:00+00:00") and not wc.stale(fresh) and wc.stale(None), "stale()")


def shown(wc, r):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        wc.show({"observed_at": "now", **r}, 5, 4)
    return out.getvalue()


@case
def wave_check_reads_the_api_pools():
    wc = module("wave_check")
    state = {"accounts": {
        "alpha": {"kind": "subscription", "active": 0, "ceiling": 3, "blocks": {}, "quota": None,
                  "below_floor": "seven_day window at 95% until 2026-11-30T12:00:00+00:00"},
        "beta": {"kind": "subscription", "active": 0, "ceiling": 3, "blocks": {"beta": {"cause": "usage_limit"}},
                 "quota": None, "below_floor": None},
        "alpha-api": {"kind": "api", "active": 0, "ceiling": 3, "blocks": {}, "enabled": True, "left_usd": 49.99,
                      "monthly_budget_usd": 50},
        "beta-api": {"kind": "api", "active": 1, "ceiling": 3, "blocks": {}, "enabled": True, "left_usd": 0.4,
                     "monthly_budget_usd": 200}}}  # synthetic amounts, not the real budgets
    with tempfile.TemporaryDirectory() as tmp:
        launcher = Path(tmp) / "claude_worker.py"  # a stand-in launcher: `state` prints the readings above
        launcher.write_text(f"import json\nprint(json.dumps({state!r}))\n")
        rows = wc.claude_workers(str(launcher))
    kinds = {a["name"]: a.get("kind", "subscription") for a in rows}
    check(kinds == {"alpha": "subscription", "beta": "subscription", "alpha-api": "api", "beta-api": "api"}, rows)
    r = wave(claude_workers=rows)
    r["notes"] = wc.notes(r, 5, 4)
    fallback = [n for n in r["notes"] if "go to the API pools" in n]
    check(len(fallback) == 1 and "alpha-api 49.99 USD left" in fallback[0] and "beta-api" not in fallback[0],
          r["notes"])
    check(any("beta-api has used its monthly budget" in n for n in r["notes"]), r["notes"])
    text = shown(wc, r)
    check("Claude API pools" in text and "alpha-api 49.99 of 50 USD" in text and "BELOW ITS FLOOR" in text, text)
    # While a subscription account can take a worker, nothing goes to the API pools.
    rows[0]["below_floor"] = None
    check(not any("API pools" in n for n in wc.notes(wave(claude_workers=rows), 5, 4)), "fallback with alpha free")


@case
def wave_check_unknown_counts_when_ps_fails():
    wc = module("wave_check")

    def failing(command, **kwargs):
        return subprocess.CompletedProcess(command, 2, "", f"{command[0]}: failed")

    def missing(command, **kwargs):
        raise OSError(f"{command[0]}: not found")
    for run_stub in (failing, missing):
        wc.subprocess = Namespace(run=run_stub)
        counts = wc.machine()
        check(all(value is None for value in counts.values()), counts)
        r = wave(machine=counts)
        r["notes"] = wc.notes(r, 5, 4)
        check(any("unknown" in n for n in r["notes"]), r["notes"])
        check(not any("compile places free" in n or "cap reached" in n or "idle" in n for n in r["notes"]),
              r["notes"])
        text = shown(wc, r)
        check("unknown Kimi" in text and "None" not in text, text)


@case
def wave_check_lists_work_in_flight_missing_from_the_plan():
    wc = module("wave_check")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        flight = root / ".orchestration"
        gone = subprocess.Popen(["true"])
        gone.wait()  # its pid now names no process
        for folder, files in (("node-7/attempt-1", {"process.json": {"pid": gone.pid, "pgid": gone.pid,
                                                                     "started": "Sat Nov 14 10:00:00 2026"}}),
                              ("node-8/attempt-1", {"exit-status": "0\n"}),
                              ("vm/run-3", {"run.json": {"project": "p"}, "usage.json": {"complete": False}}),
                              ("vm/run-4", {"run.json": {"project": "q"}, "usage.json": {"complete": True}})):
            flight.joinpath(folder).mkdir(parents=True)
            for name, content in files.items():
                flight.joinpath(folder, name).write_text(content if isinstance(content, str) else json.dumps(content))
        plan = root / "plan.md"
        plan.write_text("Wave 2: node-8 is proved; vm/run-4 is done.\n")
        found = wc.plan_check(root, plan)
        listed = {item["what"]: item["named"] for item in found["in_flight"]}
        check(listed == {"Codex attempt .orchestration/node-7/attempt-1: interrupted": False,
                         "VM run .orchestration/vm/run-3: usage.json not complete": False}, listed)
        check(any("missing from the plan (2)" in n for n in wc.notes(wave(**found), 5, 4)), found)
        plan.write_text("Running: node-7 (Kimi through Codex) and the VM run .orchestration/vm/run-3.\n")
        found = wc.plan_check(root, plan)
        check(len(found["in_flight"]) == 2 and all(item["named"] for item in found["in_flight"]), found)
        check(not any("missing from the plan" in n for n in wc.notes(wave(**found), 5, 4)), found)


def git(*args, cwd):
    return run("git", *args, cwd=cwd, env=GIT_ENV)


@case
def wave_check_finished_unintegrated_work_stays_visible():
    """A finished worker leaves uncommitted changes in its worktree: they stay listed until the plan names them."""
    wc = module("wave_check")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp, "project").resolve()
        root.mkdir()
        for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.org"),
                     ("config", "user.name", "t")):
            git(*args, cwd=root)
        root.joinpath("A.lean").write_text("theorem a : True := trivial\n")
        git("add", "A.lean", cwd=root)
        git("commit", "-q", "-m", "init", cwd=root)
        git("worktree", "add", "-q", "-b", "work/node-9", str(Path(tmp, "wt-node9")), cwd=root)
        Path(tmp, "wt-node9", "A.lean").write_text("theorem a : True := by trivial\n")  # the worker's edit
        Path(tmp, "wt-node9", "B.lean").write_text("-- new\n")
        plan = root / "plan.md"
        plan.write_text("Wave 3.\n")
        os.utime(plan, (time.time() - 60, time.time() - 60))
        attempt = root / ".orchestration" / "node-9" / "attempt-1"
        attempt.mkdir(parents=True)
        attempt.joinpath("exit-status").write_text("0\n")  # finished after the plan's last update
        found = wc.plan_check(root, plan)
        listed = {item["what"]: item["named"] for item in found["in_flight"]}
        check(listed.get("Codex attempt .orchestration/node-9/attempt-1: finished (exit 0) after the plan's last "
                         "update; record what became of it") is False, listed)
        check(any("wt-node9" in what and "2 uncommitted or untracked files" in what and not named
                  for what, named in listed.items()), listed)
        plan.write_text("node-9 | proved, to integrate | wt-node9 (work/node-9) | result.md | review the diff\n")
        found = wc.plan_check(root, plan)
        check(found["in_flight"] and all(item["named"] for item in found["in_flight"]), found)


# node_worker.sh, with the node emulated in a local directory

FAKE_SSH = """#!/bin/zsh
while [[ $1 == -o ]]; do shift 2; done
shift
[[ -n ${FAKE_SSH_FAIL:-} ]] && exit 255  # like ssh failing to connect, it reads no input
export HOME=$FAKE_NODE_HOME PATH=$FAKE_NODE_PATH
cd $HOME  # like ssh, which starts there (git-receive-pack finds the project from it)
if [[ $1 == /bin/zsh ]]; then exec /bin/zsh -f -s; else exec /bin/zsh -f -c "$*"; fi
"""
FAKE_SCP = """#!/bin/zsh
cp "${@[-2]}" "$FAKE_NODE_HOME/${${@[-1]}#*:}"
"""
FAKE_TMUX = """#!/bin/zsh
# new-window runs the command at once, so `wait` finds the run finished
[[ ${argv[(I)new-window]} -gt 0 ]] && HOME=$FAKE_NODE_HOME /bin/zsh -f -c "${@[-1]}"
exit 0
"""


class Node:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.local, self.home = self.tmp / "local", self.tmp / "node"
        self.bin, self.node_bin = self.tmp / "bin", self.tmp / "node-bin"
        for directory in (self.local, self.home / "R" / "proj", self.bin, self.node_bin):
            directory.mkdir(parents=True)
        for directory, name, text in ((self.bin, "ssh", FAKE_SSH), (self.bin, "scp", FAKE_SCP),
                                      (self.node_bin, "tmux", FAKE_TMUX)):
            directory.joinpath(name).write_text(text)
            directory.joinpath(name).chmod(0o755)
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("brief\n")

    def tool(self, name, text):
        self.node_bin.joinpath(name).write_text("#!/bin/zsh\n" + text)
        self.node_bin.joinpath(name).chmod(0o755)

    def run(self, *args, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LEAN_NODE", "CLAUDE_CODE"))}
        env.update(HOME=str(self.local), PATH=f"{self.bin}:{os.environ['PATH']}", LEAN_NODE="user@node",
                   LEAN_NODE_ROOT="R", FAKE_NODE_HOME=str(self.home),
                   FAKE_NODE_PATH=f"{self.node_bin}:/usr/bin:/bin", **extra)
        return run("/bin/zsh", "-f", str(SCRIPTS / "node_worker.sh"), *args, env=env)

    def launch(self, task, *command, **extra):
        return self.run("launch", "proj", task, str(self.brief), "--", *command, **extra)


@case
def node_launch_of_a_task_already_held_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        first = node.launch("t1", "true")
        check(first.returncode == 0, first.stdout + first.stderr)
        again = node.launch("t1", "true")
        check(again.returncode == 2 and "already holds a run" in again.stderr, again.stdout + again.stderr)
        held = node.home / "R" / "proj" / ".orchestration" / "t2" / "node-run.lock"
        held.mkdir(parents=True)  # another launch has just reserved t2
        raced = node.launch("t2", "true")
        check(raced.returncode == 2 and "already holds a run" in raced.stderr, raced.stdout + raced.stderr)


@case
def node_key_file_last_line_and_missing_key():
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        node.tool("probe-openmathos", 'print "api=${+OPENMATHOS_API_KEY} platform=${+OPENMATHOS_PLATFORM_KEY}"\n')
        keys = node.home / ".config" / "lean-orchestrator" / "openmathos.env"
        keys.parent.mkdir(parents=True)
        keys.write_text("OPENMATHOS_API_KEY=dummy-api\nexport OPENMATHOS_PLATFORM_KEY=dummy-platform")
        keys.chmod(0o600)
        found = node.launch("k1", "probe-openmathos")
        check(found.returncode == 0 and "api=1 platform=1" in found.stdout, found.stdout + found.stderr)
        keys.write_text("OPENMATHOS_API_KEY=dummy-api\n")
        missing = node.launch("k2", "probe-openmathos")
        check(missing.returncode == 2 and "lacks" in missing.stdout, missing.stdout + missing.stderr)
        keys.write_text("OPENMATHOS_API_KEY=dummy-api\nOPENMATHOS_PLATFORM_KEY=dummy-platform\n")
        keys.chmod(0o644)
        loose = node.launch("k3", "probe-openmathos")
        check(loose.returncode == 2 and "readable by others" in loose.stdout, loose.stdout + loose.stderr)


@case
def node_lost_connection_is_reported_as_such():
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        found = node.launch("u1", "true", FAKE_SSH_FAIL="1")
        check(found.returncode == 2 and "unreachable" in found.stderr, found.stdout + found.stderr)


@case
def node_worktree_gets_the_ignored_sources():
    """A worker confined to its worktree needs the ignored sources: `worktree` clones what .worktree-sources lists."""
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        repo = node.home / "R" / "proj"
        git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-C", str(repo)]
        repo.joinpath(".gitignore").write_text(".lake/\nsource/\n")
        repo.joinpath(".worktree-sources").write_text("# ignored, read by workers\nsource\n")
        for command in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
            done = run(*git, *command)
            check(done.returncode == 0, f"{command}: {done.stderr}")
        repo.joinpath("source").mkdir()
        repo.joinpath("source", "paper.tex").write_text("\\begin{theorem}\\end{theorem}\n")
        repo.joinpath(".lake").mkdir()
        repo.joinpath(".lake", "built").write_text("x\n")
        node.tool("lake", "exit 0\n")
        made = node.run("worktree", "proj", "w1")
        tree = node.home / "R" / "proj-wt" / "w1"
        check(made.returncode == 0 and tree.joinpath("source", "paper.tex").is_file()
              and tree.joinpath(".lake", "built").is_file(), made.stdout + made.stderr)
        repo.joinpath(".worktree-sources").write_text("source\nmissing\n")
        refused = node.run("worktree", "proj", "w2")
        check(refused.returncode != 0 and "missing on the node" in refused.stdout + refused.stderr,
              refused.stdout + refused.stderr)


@case
def node_sync_fails_when_the_build_fails():
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        local, remote_repo = node.local / "R" / "proj", node.home / "R" / "proj"
        git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        local.mkdir(parents=True)
        for command in (git + ["init", "-q", "-b", "main", str(local)],
                        git + ["-C", str(local), "commit", "-q", "--allow-empty", "-m", "start"],
                        git + ["init", "-q", "-b", "main", str(remote_repo)],
                        git + ["-C", str(remote_repo), "config", "receive.denyCurrentBranch", "updateInstead"],
                        git + ["-C", str(local), "remote", "add", "node", "user@node:R/proj"],
                        git + ["-C", str(local), "push", "-q", str(remote_repo), "main"]):
            done = run(*command)
            check(done.returncode == 0, f"{command}: {done.stderr}")
        node.tool("lake", 'print "build output"\nexit ${FAKE_LAKE_RC:-0}\n')
        good = node.run("sync", "proj", FAKE_LAKE_RC="0")
        check(good.returncode == 0, good.stdout + good.stderr)
        bad = node.run("sync", "proj", FAKE_LAKE_RC="1")
        check(bad.returncode == 2 and "build on the node failed" in bad.stderr, bad.stdout + bad.stderr)


@case
def node_pushes_only_to_the_project_on_the_node():
    """init and sync refuse a remote of the node's name that leads elsewhere, before anything is pushed."""
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        local, elsewhere = node.local / "R" / "proj", Path(tmp, "elsewhere.git")
        node.home.joinpath("R", "proj").rmdir()  # init creates it
        git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        local.mkdir(parents=True)
        for command in (git + ["init", "-q", "-b", "main", str(local)],
                        git + ["-C", str(local), "commit", "-q", "--allow-empty", "-m", "start"],
                        git + ["-C", str(local), "branch", "draft"],
                        git + ["init", "-q", "--bare", str(elsewhere)],
                        git + ["-C", str(local), "remote", "add", "node", str(elsewhere)]):
            done = run(*command)
            check(done.returncode == 0, f"{command}: {done.stderr}")
        node.tool("lake", "exit 0\n")
        for command in ("init", "sync"):
            refused = node.run(command, "proj")
            check(refused.returncode == 2 and "would reach" in refused.stderr, refused.stdout + refused.stderr)
        pushed = run("git", "-C", str(elsewhere), "for-each-ref")
        check(pushed.stdout == "" and not node.home.joinpath("R", "proj").exists(), pushed.stdout)
        run("git", "-C", str(local), "remote", "remove", "node")
        # Git rewrites the remote init adds (url.<base>.insteadOf) to another repository: refused too.
        rewrite = f"url.{elsewhere}.insteadOf"
        run("git", "-C", str(local), "config", rewrite, "user@node:R/proj")
        rewritten = node.run("init", "proj")
        check(rewritten.returncode == 2 and "elsewhere.git" in rewritten.stderr, rewritten.stdout + rewritten.stderr)
        pushed = run("git", "-C", str(elsewhere), "for-each-ref")
        check(pushed.stdout == "" and not node.home.joinpath("R", "proj").exists(), pushed.stdout)
        run("git", "-C", str(local), "config", "--unset", rewrite)
        made = node.run("init", "proj")
        check(made.returncode == 0, made.stdout + made.stderr)
        url = run("git", "-C", str(local), "remote", "get-url", "node").stdout.strip()
        branches = run("git", "-C", str(node.home / "R" / "proj"), "branch", "--format=%(refname:short)").stdout
        check(url == "user@node:R/proj" and branches.split() == ["draft", "main"], f"{url} {branches}")
        synced = node.run("sync", "proj")
        check(synced.returncode == 0, synced.stdout + synced.stderr)
        # A second push URL would receive every push as well: refused, even beside the right one.
        for value in ("user@node:R/proj", str(elsewhere)):
            run("git", "-C", str(local), "config", "--add", "remote.node.pushurl", value)
        doubled = node.run("sync", "proj")
        check(doubled.returncode == 2 and "elsewhere.git" in doubled.stderr, doubled.stdout + doubled.stderr)
        pushed = run("git", "-C", str(elsewhere), "for-each-ref")
        check(pushed.stdout == "", pushed.stdout)


# lean-publication's publication_scan.py, on throwaway repositories

def git_repo(path):
    done = run("git", "init", "-q", "-b", "main", str(path), env=GIT_ENV)
    check(done.returncode == 0, done.stderr)
    return path


def commit(repo, files, message, address="worker@users.noreply.github.com"):
    """Write FILES (None deletes one) and commit everything with ADDRESS as author and committer."""
    for name, text in files.items():
        if text is None:
            Path(repo, name).unlink()
        else:
            Path(repo, name).parent.mkdir(parents=True, exist_ok=True)
            Path(repo, name).write_text(text)
    env = {**GIT_ENV, "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": address, "GIT_COMMITTER_NAME": "test",
           "GIT_COMMITTER_EMAIL": address}
    for command in (("add", "-A"), ("commit", "-q", "-m", message)):
        done = run("git", "-C", str(repo), *command, env=env)
        check(done.returncode == 0, done.stderr)


def publication_scan(repo, *args):
    found = run(sys.executable, "-I", "-B", str(PUBLICATION_SCAN), str(repo), "--json", *args, env=GIT_ENV)
    try:
        return found.returncode, json.loads(found.stdout)
    except ValueError:
        raise AssertionError(found.stdout + found.stderr)


@case
def token_ledger_counts_claude_workers_once():
    """A Claude worker's outcome.json is counted, once even when a copy brought back from a node sits beside it."""
    tl = module("token_ledger")
    outcome = {"session_id": "s1", "finished_at": "2026-11-01T12:00:00+00:00", "account": "beta", "effort": "high",
               "status": "completed", "model_usage": {"claude-opus-5-5": {
                   "inputTokens": 10, "cacheReadInputTokens": 900, "cacheCreationInputTokens": 90,
                   "outputTokens": 50, "thinkingTokens": 20}}}
    with tempfile.TemporaryDirectory() as tmp:
        flight = Path(tmp)
        for folder, data in (("node7/attempt-1", outcome), ("node7", outcome),  # the same attempt, twice
                             ("node8/attempt-1", {**outcome, "session_id": "s2", "model_usage": {}}),
                             ("codex/attempt-1", outcome)):  # a Codex attempt: skipped
            flight.joinpath(folder).mkdir(parents=True, exist_ok=True)
            flight.joinpath(folder, "outcome.json").write_text(json.dumps(data))
        flight.joinpath("codex", "attempt-1", "settings.json").write_text("{}")
        ledger = tl.Ledger()
        tl.add_claude_workers(ledger, flight)
        row = ledger.rows[("Claude worker", "Claude worker (beta)", "claude-opus-5-5", "high")]
        check(len(ledger.rows) == 1 and row["count"] == 1 and row["input"] == 1000 and row["cached"] == 900
              and row["output"] == 50, dict(ledger.rows))
        check(any("node8" in item and "no model usage" in item for item in ledger.missing), ledger.missing)


@case
def publication_scan_refuses_an_empty_commit_address():
    """A commit made with no configured identity publishes an empty address: it is reported, once per role."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        commit(repo, {"README.md": "Clean.\n"}, "start", address="")
        commit(repo, {"README.md": "Still clean.\n"}, "more", address="")
        code, report = publication_scan(repo, "--terms", str(terms))
        found = [f for f in report["history"] if f["kind"] == "commit address"]
        check(code == 1 and sorted(f["match"] for f in found) == ["author address empty", "committer address empty"],
              report)


@case
def publication_scan_finds_what_the_history_keeps():
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("# private terms\nsecretlab\nUSD\naddress: maintainer@example.org\n")
        commit(repo, {"notes.md": "Built on " + MAC_HOME + "/proj for secretlab.\nLet $2$ be the base case.\n",
                      "CITED_WORKS_ERRATA.md": "draft\n"}, "start", address="maintainer@example.org")
        commit(repo, {"notes.md": "Let $2$ be the base case.\n", "CITED_WORKS_ERRATA.md": None}, "clean up",
               address="person@private.example")
        code, report = publication_scan(repo, "--terms", str(terms))
        found = [(f["kind"], f["where"].partition(":")[2], f["match"]) for f in report["history"]]
        check(code == 1 and "fresh history" in report["verdict"], report)
        check(("home path", "notes.md:1", MAC_HOME) in found
              and ("private term", "notes.md:1", "secretlab") in found
              and ("private draft", "CITED_WORKS_ERRATA.md", "by its file name") in found, found)
        addresses = [f["match"] for f in report["history"] if f["kind"] == "commit address"]
        check(addresses == ["author person@private.example"], addresses)
        check(not any(where == "notes.md:2" for _, where, _ in found), "the $2$ line was flagged")
        check(report["tree"] == [] and report["incomplete"] == [], report)  # nothing left at HEAD
        code, report = publication_scan(repo, "--terms", str(terms), "--allow", "CITED_WORKS_ERRATA.md")
        check(not any(f["kind"] == "private draft" for f in report["history"]), report["history"])


@case
def publication_scan_clean_repository_and_incomplete_scans():
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        commit(repo, {"README.md": "Let $2$ be prime; a cost in USD is not in the terms.\n"}, "start")
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        code, report = publication_scan(repo, "--terms", str(terms))
        check(code == 0 and not report["history"] and not report["tree"], report)
        code, report = publication_scan(repo, "--terms", f"{tmp}/no-terms.txt")
        check(code == 2 and "NO TERMS FILE" in report["incomplete"][0], report)
        Path(repo, "draft.md").write_text("made on " + LINUX_HOME + " for SecretLab\n")  # untracked, not ignored
        code, report = publication_scan(repo, "--terms", str(terms))
        check(code == 0 and [f["kind"] for f in report["tree"]] == ["home path", "private term"], report)
        Path(tmp, "plain").mkdir()
        code, report = publication_scan(Path(tmp, "plain"), "--terms", str(terms))
        check(code == 2 and "not a Git repository" in report["incomplete"][0], report)


@case
def publication_scan_is_incomplete_when_git_fails():
    """A history Git cannot read (a damaged or partial clone) makes the scan incomplete, never a pass."""
    with tempfile.TemporaryDirectory() as tmp:
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        for missing in ("blob", "parent"):
            repo = git_repo(Path(tmp, missing))
            commit(repo, {"README.md": "Clean.\n"}, "start")
            commit(repo, {"notes.md": "Also clean.\n"}, "more")
            target = "HEAD:notes.md" if missing == "blob" else "HEAD~1"
            sha = run("git", "-C", str(repo), "rev-parse", target).stdout.strip()
            Path(repo, ".git", "objects", sha[:2], sha[2:]).unlink()  # a loose object: gone
            code, report = publication_scan(repo, "--terms", str(terms))
            failed = "`git log -p` failed" if missing == "blob" else "`git log` failed"
            check(code == 2 and any(failed in problem for problem in report["incomplete"]), report)


@case
def publication_scan_finds_private_terms_in_file_names():
    """A file name is published like a line: a private term in one is found, in the history and in the tree."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        commit(repo, {"notes/secretlab-plan.md": "Clean text.\n"}, "start")
        commit(repo, {"notes/secretlab-plan.md": None, "README.md": "Clean.\n"}, "rename")
        Path(repo, "SecretLab.txt").write_text("Clean.\n")  # untracked, not ignored
        code, report = publication_scan(repo, "--terms", str(terms))
        history = [(f["kind"], f["where"].partition(":")[2], f["match"]) for f in report["history"]]
        check(code == 1 and history == [("private term in a file name", "notes/secretlab-plan.md", "secretlab")],
              history)
        check([(f["kind"], f["where"]) for f in report["tree"]] == [("private term in a file name", "SecretLab.txt")],
              report["tree"])


@case
def publication_scan_skill_templates_are_not_drafts():
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        commit(repo, {".agents/skills/lean-workflow/assets/CITED_WORKS_ERRATA.md": "template\n",
                      ".agents/skills/lean-workflow/assets/ERRATUM.tex": "made for secretlab\n",
                      ".claude/skills/lean-workflow/assets/MANUSCRIPT_CORRECTIONS.md": "template\n",
                      "skills/lean-book/assets/ERRATA.md": "template\n",
                      "CITED_WORKS_ERRATA.md": "a real draft\n",
                      # two occurrences of one home path on one line: one finding
                      "notes.md": "cd " + MAC_HOME + " && ls " + MAC_HOME + "\n"}, "start")
        code, report = publication_scan(repo, "--terms", str(terms))
        found = [(f["kind"], f["where"].partition(":")[2], f["match"]) for f in report["history"]]
        drafts = [where for kind, where, _ in found if kind == "private draft"]
        check(code == 1 and drafts == ["CITED_WORKS_ERRATA.md"], found)
        check(("private term", ".agents/skills/lean-workflow/assets/ERRATUM.tex:1", "secretlab") in found, found)
        check(found.count(("home path", "notes.md:1", MAC_HOME)) == 1, found)
        tree = [(f["kind"], f["where"], f["match"]) for f in report["tree"]]
        check(tree.count(("home path", "notes.md:1", MAC_HOME)) == 1
              and [w for k, w, _ in tree if k == "private draft"] == ["CITED_WORKS_ERRATA.md"], tree)


@case
def publication_scan_tree_only_at_the_checked_out_commit():
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        commit(repo, {"README.md": "Let $2$ be prime.\n"}, "start")
        done = run("git", "-C", str(repo), "checkout", "-q", "-b", "other", env=GIT_ENV)
        check(done.returncode == 0, done.stderr)
        commit(repo, {"other.md": "built on " + LINUX_HOME + "\n"}, "other work")
        code, report = publication_scan(repo, "--terms", str(terms), "--ref", "main")
        check(code == 0 and report["tree"] == [] and not report["history"]
              and "not the checked-out commit" in report["tree_not_scanned"], report)
        code, report = publication_scan(repo, "--terms", str(terms))  # HEAD, the branch `other`
        check(code == 1 and report["tree_not_scanned"] is None
              and [f["where"] for f in report["tree"]] == ["other.md:1"], report)


@case
def publication_pre_push_hook_refuses_a_leak():
    """A real `git push` through the hook: refused on a history finding, allowed when clean or exempted."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        remote = Path(tmp, "remote.git")
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        for command in (("init", "-q", "--bare", str(remote)),
                        ("-C", str(repo), "remote", "add", "origin", str(remote)),
                        ("-C", str(repo), "config", "lean.publicationTerms", str(terms))):
            done = run("git", *command, env=GIT_ENV)
            check(done.returncode == 0, done.stderr)
        Path(repo, ".git", "hooks", "pre-push").symlink_to(PUBLICATION_SCAN.parent / "pre_push.py")

        def push():
            return run("git", "-C", str(repo), "push", "-q", "origin", "main", env=GIT_ENV)
        commit(repo, {"README.md": "Clean.\n"}, "start")
        done = push()
        check(done.returncode == 0, done.stderr)
        commit(repo, {"notes.md": "built on " + MAC_HOME + "/drafts\n"}, "leak")
        done = push()
        check(done.returncode != 0 and "push refused" in done.stderr, done.stdout + done.stderr)
        run("git", "-C", str(repo), "config", "remote.origin.leanPublicationScan", "false", env=GIT_ENV)
        done = push()
        check(done.returncode == 0, f"an exempted remote was refused: {done.stderr}")


def main():
    for name, error in RESULTS:
        print(f"{'PASS' if error is None else 'FAIL'} {name}" + ("" if error is None else f": {error}"))
    failed = sum(error is not None for _, error in RESULTS)
    print(f"{len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

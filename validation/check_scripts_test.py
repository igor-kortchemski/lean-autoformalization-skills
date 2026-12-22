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
incomplete when Git fails and searching file names; and those of 24 November 2026: Open Math OS workers
that finish below the 5% floor and stop below 2%, in both launchers, `vm_worker.py delete`, which moves
only a finished and fetched run's own project to the trash, and `vm_worker.py` on the documented Platform API
(launch, stop, fetch, follow-ups sent with the model and effort); and those of 25 November 2026: VM slots
released despite reminder records, build-gate waits that do not count against a Codex worker's time limit,
void results, `lean_build.sh`'s notes and landing pause, `import_closure.py`, and `node_worker.sh snapshot`
with its fetch URL check; and those of 27 November 2026: `vm_worker.py delete` confirming that the run deleted
its workspace on the VM, with one cleanup follow-up when it printed no confirmation, or skipping the check; and
those of 7 December 2026: `gemini_worker.py` with a stand-in `agy` (pool floors, permissions, slots, time limit);
and those of 8 December 2026: `lean-publication`'s `challenge_anchors.py` (selected names without a declaration
line in the Challenge, namespaces); and those of 9 December 2026: `gemini_worker.py --wait-slot`, its rules
against ending on a plan and for `cd` with `--add-dir`, and Gemini attempts in `token_ledger.py`.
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
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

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
def codex_disables_connected_tools_on_first_launch_and_resume():
    cw = module("codex_worker")
    for provider in (None, "openmathos"):
        for resume in (None, "019abc"):
            args = Namespace(codex="codex", resume=resume, model="m", effort="high", provider=provider,
                             sandbox="read-only", dangerously_bypass_approvals_and_sandbox=False,
                             skip_git_repo_check=False, ignore_user_config=False)
            cmd = cw.build_command(args, Path("/t/attempt-1"))
            disabled = {value for flag, value in zip(cmd, cmd[1:]) if flag == "--disable"}
            check({"apps", "plugins", "goals", "multi_agent", "multi_agent_v2"} <= disabled,
                  (provider, resume, disabled))


@case
def codex_sandbox_denies_reading_keys_and_web_search():
    cw = module("codex_worker")

    def command(sandbox, resume=None, bypass=False, linux=True):
        cw.deny_read_enforced = lambda: linux
        args = Namespace(codex="codex", resume=resume, model="m", effort="high", provider=None, sandbox=sandbox,
                         dangerously_bypass_approvals_and_sandbox=bypass, skip_git_repo_check=False,
                         ignore_user_config=False)
        return cw.build_command(args, Path("/t/attempt-1"))

    home = os.path.expanduser("~")
    for sandbox, base in (("workspace-write", ":workspace"), ("read-only", ":read-only")):
        for resume in (None, "019abc"):
            cmd = command(sandbox, resume)
            joined = " ".join(cmd)
            check('web_search="disabled"' in cmd and "--sandbox" not in cmd and "sandbox_mode" not in joined
                  and 'default_permissions="worker"' in cmd and f'permissions.worker.extends="{base}"' in cmd
                  and f'"{home}/.ssh"="none"' in joined and "~" not in joined
                  and "*" not in next(c for c in cmd if c.startswith("permissions.worker.filesystem=")), cmd)
    with tempfile.TemporaryDirectory() as tmp:
        for login in (".codex/auth.json", ".codex-secondary/auth.json", ".claude-secondary/.credentials.json"):
            (Path(tmp) / login).parent.mkdir(parents=True)
            (Path(tmp) / login).write_text("fixture")
        (Path(tmp) / ".codex-empty").mkdir()
        (Path(tmp) / ".config/claude-aux").mkdir(parents=True)
        saved = os.environ.get("HOME")
        os.environ["HOME"] = tmp
        try:
            args = Namespace(codex="codex", resume=None, model="m", effort="high", provider=None,
                             sandbox="read-only", dangerously_bypass_approvals_and_sandbox=False,
                             skip_git_repo_check=False, ignore_user_config=False)
            cw.deny_read_enforced = lambda: True
            cmd = cw.build_command(args, Path("/t/attempt-1"))
        finally:
            os.environ["HOME"] = saved
        fs = next(c for c in cmd if c.startswith("permissions.worker.filesystem="))
        expected = [f"{tmp}/.codex/auth.json", f"{tmp}/.codex-secondary/auth.json",
                    f"{tmp}/.claude-secondary/.credentials.json", f"{tmp}/.ssh", f"{tmp}/.gemini",
                    f"{tmp}/.config/claude-aux"]
        check(all(f'"{p}"="none"' in fs and p in args.deny_read_paths for p in expected) and "*" not in fs
              and ".codex-empty" not in fs and len(args.deny_read_paths) == len(set(args.deny_read_paths)),
              "globs expanded at launch into plain paths")
    cmd = command("workspace-write", linux=False)
    check(cmd[cmd.index("--sandbox") + 1] == "workspace-write" and "default_permissions" not in " ".join(cmd), cmd)
    check('sandbox_mode="read-only"' in command("read-only", "019abc", linux=False), "resume off Linux")
    cmd = command("danger-full-access")
    check(cmd[cmd.index("--sandbox") + 1] == "danger-full-access" and "permissions." not in " ".join(cmd), cmd)
    cmd = command("workspace-write", bypass=True)
    check("--dangerously-bypass-approvals-and-sandbox" in cmd and "--sandbox" not in cmd
          and 'web_search="disabled"' in cmd, cmd)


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
def open_math_keys_come_from_the_mode_600_key_file_without_a_keychain():
    # A Linux coordinator has no Keychain: the three Open Math OS scripts read the user's key file instead,
    # one NAME=value line per key, and refuse it when others can read it.
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp, "bin")
        bin_dir.mkdir()
        Path(bin_dir, "security").write_text("#!/bin/sh\nexit 44\n")
        Path(bin_dir, "security").chmod(0o755)
        keys = Path(tmp, "openmathos.env")
        keys.write_text("OPENMATHOS_API_KEY=dummy-api\nexport OPENMATHOS_PLATFORM_KEY='dummy-platform'\n")
        keys.chmod(0o600)
        saved = os.environ["PATH"]
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{saved}"
        try:
            for name in ("codex_worker", "openmathos_quota", "vm_worker"):
                loaded = module(name)
                loaded.KEY_FILE = str(keys)
                check(loaded.stored_secret("OPENMATHOS_API_KEY") == "dummy-api", f"{name}: Model API key")
                check(loaded.stored_secret("OPENMATHOS_PLATFORM_KEY") == "dummy-platform", f"{name}: Platform key")
                check(loaded.stored_secret("OPENMATHOS_OTHER") is None, f"{name}: a name not in the file")
                keys.chmod(0o644)
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    check(loaded.stored_secret("OPENMATHOS_API_KEY") is None, f"{name} read a file others can read")
                check("readable by others" in err.getvalue() and "dummy" not in err.getvalue(), err.getvalue())
                keys.chmod(0o600)
        finally:
            os.environ["PATH"] = saved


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


@case
def codex_open_math_os_worker_finishes_below_the_floor_and_stops_at_two_percent():
    """Below the 5% floor a running worker goes on; below the 2% stop, or after three failed readings, it stops."""
    cw = module("codex_worker")
    readings = iter([4.0, 3.0, 1.5])
    cw.openmathos_remaining = lambda: next(readings)
    quota = {"floor_percent": 5, "stop_percent": 2, "at_launch": 6.0, "last": 6.0, "below_floor_at": None,
             "stopped": None}
    with contextlib.redirect_stderr(io.StringIO()) as err:
        check(cw.quota_ok(quota) and quota["below_floor_at"] and quota["stopped"] is None, quota)
        check(cw.quota_ok(quota) and quota["last"] == 3.0, quota)
        check(not cw.quota_ok(quota) and "below the 2% stop" in quota["stopped"], quota)
    check(err.getvalue().count("below the 5% floor: the worker finishes") == 1, err.getvalue())

    def unreadable():
        raise RuntimeError("no reading")
    cw.openmathos_remaining = unreadable
    quota.update(stopped=None, misses=0)
    check(cw.quota_ok(quota) and cw.quota_ok(quota) and not cw.quota_ok(quota), quota)
    check("unreadable 3 times" in quota["stopped"], quota)


FAKE_PS ='#!/bin/zsh\n[[ -e $PS_BROKEN ]] && exit 1\nexec /bin/ps "$@"\n'
# A stand-in `agy`: its Gemini pool from $WEEKLY and $FIVE (unreadable once $POOL_BROKEN exists).
FAKE_AGY = """#!/bin/zsh
if [[ $1 == usage ]]; then
  [[ -e $POOL_BROKEN ]] && exit 1
  print -r -- "{\\"response\\": \\"Gemini Models\\\\tWeekly Limit Remaining\\\\t${WEEKLY:-50}%\\\\tX\\\\nGemini Models\\\\tFive Hour Limit Remaining\\\\t${FIVE:-90}%\\\\tY\\\\n\\"}"
  exit 0
fi
print -rl -- "$@" > "$MARK.args"
WORKER
print -r -- '{"status": "SUCCESS", "response": "Proved. FINAL", "num_turns": 1, "duration_seconds": 1, "usage": {"total_tokens": 5}}'
"""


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
def codex_stop_above_the_floor_launches_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        env, args = launch_env(tmp, 'touch "$MARK"\n')
        # No Platform key anywhere: should the check fail, the quota reading fails too, without the network.
        Path(tmp, "bin", "security").write_text("#!/bin/zsh\nexit 44\n")
        Path(tmp, "bin", "security").chmod(0o755)
        env = {k: v for k, v in env.items() if k != "OPENMATHOS_PLATFORM_KEY"} | {"OPENMATHOS_API_KEY": "dummy-api"}
        found = python("codex_worker.py", "launch", *args, "--provider", "openmathos", "--stop-percent", "6",
                       env=env)
        check(found.returncode == 2 and "must lie between" in found.stdout, found.stdout + found.stderr)
        check(not Path(tmp, "mark").exists(), "a worker was started with a stop above the floor")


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


@case
def codex_gate_waits_are_counted_once():
    """The waits a build gate notes: overlaps count once, an open wait counts while its process lives."""
    cw = module("codex_worker")
    dead = subprocess.Popen(["true"])
    dead.wait()
    with tempfile.TemporaryDirectory() as tmp:
        notes = Path(tmp, "waits.jsonl")
        notes.write_text("".join(json.dumps(n) + "\n" for n in (
            {"pid": 1, "asked": 100, "admitted": 110},
            {"pid": 2, "asked": 105, "admitted": 120},        # overlaps the first: 100..120 counts 20
            {"pid": 3, "asked": 90, "admitted": 95},          # before SINCE: not counted
            {"pid": os.getpid(), "asked": 150},               # open, its process lives: 150..NOW
            {"pid": dead.pid, "asked": 130},                  # open, its process is gone: not counted
            {"pid": 4, "asked": 160}, {"pid": 4, "asked": 160, "admitted": 165},  # admitted: 5
        )) + '{"pid": 5, "asked": 1')                         # a partial last line
        check(cw.gate_waited(notes, 98, 170) == 20 + 20, cw.gate_waited(notes, 98, 170))
        check(cw.gate_waited(Path(tmp, "missing.jsonl"), 0, 10) == 0, "a missing file")


@case
def codex_gate_progress_across_pid_namespaces():
    """Same PID and start second in different sandboxes. One build is still waiting."""
    cw = module("codex_worker")
    with tempfile.TemporaryDirectory() as tmp:
        notes = Path(tmp, "waits.jsonl")
        notes.write_text("".join(json.dumps(dict(pid=2, asked=100, **event)) + "\n" for event in (
            {"waiting": 100}, {"waiting": 100}, {"waiting": 104}, {"admitted": 103}, {"waiting": 106},
        )))
        for visible in (False, True):
            cw.alive = lambda pid: visible
            check(cw.gate_waited(notes, 101, 109) == 5, "credit only the observed overlap, irrespective of PID")
        with notes.open("a") as out:
            print(json.dumps({"pid": 2, "asked": 100, "admitted": 108}), file=out)
        check(cw.gate_waited(notes, 101, 109) == 7, "the final admission closes the wait")


def stand_in_waits(wait, work):
    """A stand-in worker that waits WAIT seconds at a gate (noting it as lean-build does), then works WORK."""
    return (f't=$(date +%s)\nprint "{{\\"pid\\": $$, \\"asked\\": $t}}" >> "$LEAN_GATE_WAIT_FILE"\nsleep {wait}\n'
            f'print "{{\\"pid\\": $$, \\"asked\\": $t, \\"admitted\\": $(date +%s)}}" >> "$LEAN_GATE_WAIT_FILE"\n'
            f'sleep {work}\n')


@case
def codex_gate_waits_extend_the_time_limit_by_at_most_the_limit():
    """A 3-second limit: 2 s at the gate and 2 s of work finish; 5 s at the gate stop at twice the limit."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = launch_env(tmp, stand_in_waits(2, 2))
        env["LEAN_GATE_WAIT_DIR"] = f"{tmp}/waits"
        found = python("codex_worker.py", "launch", *args, "--max-minutes", "0.05", "--grace", "2", env=env)
        settings = json.loads(Path(tmp, "task", "attempt-1", "settings.json").read_text())
        check(found.returncode == 0 and not settings["time_limit_reached"]
              and 1 <= settings["gate_wait_seconds"] <= 3 and settings["time_limit_extended_by"] == 3,
              found.stdout + found.stderr + json.dumps(settings))
        check(Path(tmp, "task", "attempt-1", "gate-waits.jsonl").read_text().count("admitted") == 1
              and not any(Path(tmp, "waits").iterdir()), "the waits were not kept with the attempt")
        Path(tmp, "bin", "codex").write_text("#!/bin/zsh\ncat >/dev/null\n" + stand_in_waits(5, 30))
        started = time.monotonic()
        found = python("codex_worker.py", "launch", *args, "--max-minutes", "0.05", "--grace", "2", env=env)
        took = time.monotonic() - started
        settings = json.loads(Path(tmp, "task", "attempt-2", "settings.json").read_text())
        check(found.returncode == 124 and 5 <= took < 15 and settings["time_limit_extended_by"] == 3,
              f"{took:.1f} s\n" + found.stdout + found.stderr + json.dumps(settings))


@case
def codex_void_result_is_flagged():
    """An editing worker that changes nothing and answers in a few words is a void result; nothing else is."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp, "repo")
        repo.mkdir()
        Path(repo, "A.lean").write_text("theorem a : True := trivial\n")
        for command in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.com",
                                                        "commit", "-q", "-m", "start")):
            run("git", "-C", str(repo), *command, env=GIT_ENV)
        answer = ('for ((i = 1; i < $#; i++)); do [[ ${@[i]} == --output-last-message ]] && out=${@[i+1]}; done\n'
                  'sleep ${SLEEP:-0}\nprint -rn -- "$ANSWER" > "$out"\n')
        env, args = launch_env(tmp, answer + '[[ -n $CHANGE ]] && print x >> A.lean\nexit 0\n')
        args = tuple(repo if a == tmp else a for a in args)  # --cd the repository
        seen = {}
        for name, extra, more in (("void", (), {"ANSWER": "Hi! How can I help?"}),
                                  ("changed", (), {"ANSWER": "Done.", "CHANGE": "1"}),
                                  ("long", (), {"ANSWER": "A full report. " * 30}),
                                  ("read-only", ("--sandbox", "read-only"), {"ANSWER": "Hi!"}),
                                  ("timeout", ("--max-minutes", "0.02", "--grace", "1"), {"ANSWER": "", "SLEEP": "20"})):
            found = python("codex_worker.py", "launch", *args, *extra, env={**env, **more})
            summary = json.loads(found.stdout.splitlines()[-1])
            settings = json.loads(Path(summary["attempt_dir"], "settings.json").read_text())
            seen[name] = (found.returncode, settings["void_result"], summary.get("void_result"),
                          "void result" in found.stderr)
            run("git", "-C", str(repo), "checkout", "--", "A.lean", env=GIT_ENV)
        check(seen == {"void": (0, True, True, True), "changed": (0, False, None, False),
                       "long": (0, False, None, False), "read-only": (0, None, None, False),
                       "timeout": (124, None, None, False)}, seen)


@case
def lean_build_notes_waits_and_pauses_for_a_landing():
    """`lean-build`: the wait noted for the launcher, arguments and exit code kept, and the landing pause."""
    if not (shutil.which("flock") or shutil.which("sem")):
        raise AssertionError("flock or GNU parallel's sem is needed for this case")
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp, "bin")
        bin_dir.mkdir()
        bin_dir.joinpath("lake").write_text('#!/bin/sh\nprint() { :; }\necho "args:$#:$*"\n'
                                            '[ "$2" = fail ] && exit 3\nsleep "${LAKE_SLEEP:-0}"\n')
        bin_dir.joinpath("lake").chmod(0o755)
        gate = SCRIPTS / "lean_build.sh"
        env = {**os.environ, "HOME": tmp, "PATH": f"{bin_dir}:{os.environ['PATH']}",
               "LEAN_BUILD_SEMAPHORE_DIR": f"{tmp}/sem", "LEAN_BUILD_PAUSE_POLL": "1",
               "LEAN_GATE_WAIT_FILE": f"{tmp}/waits.jsonl"}
        done = run("sh", str(gate), "Toy.A", "a b", env=env)
        notes = [json.loads(line) for line in Path(tmp, "waits.jsonl").read_text().splitlines()]
        check(done.returncode == 0 and "args:3:build Toy.A a b" in done.stdout
              and len(notes) == 2 and "admitted" not in notes[0] and notes[1]["admitted"] >= notes[1]["asked"]
              and notes[0]["pid"] == notes[1]["pid"], done.stdout + done.stderr + str(notes))
        done = run("sh", str(gate), "fail", env=env)
        check(done.returncode == 3, f"exit {done.returncode}: {done.stdout}{done.stderr}")
        # A build running when the landing pauses: --pause returns only once it has finished.
        running = subprocess.Popen(["sh", str(gate), "Toy.Slow"], env={**env, "LAKE_SLEEP": "3"},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        started = time.monotonic()
        paused = run("sh", str(gate), "--pause", env=env)
        check(paused.returncode == 0 and running.poll() is not None and time.monotonic() - started >= 1,
              paused.stdout + paused.stderr)
        waiting = subprocess.Popen(["sh", str(gate), "Toy.B"], env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        time.sleep(2.5)
        check(waiting.poll() is None, "a build ran during the pause")
        run("sh", str(gate), "--resume", env=env)
        out, err = waiting.communicate(timeout=30)
        check(waiting.returncode == 0 and "args:2:build Toy.B" in out and "paused new builds" in err, out + err)
        Path(tmp, "sem", "paused").write_text("0\n")
        os.utime(Path(tmp, "sem", "paused"), (time.time() - 4 * 3600,) * 2)
        done = run("sh", str(gate), "Toy.C", env=env)
        check(done.returncode == 0 and "ignoring a pause older" in done.stderr, done.stdout + done.stderr)
        # --pause waits for this gate's builds only: not for another semaphore folder's build, nor for
        # a process that merely names the semaphore (an orphaned `sem --id lean-build --wait`, say).
        run("sh", str(gate), "--resume", env=env)
        foreign = [subprocess.Popen(["sh", str(gate), "Toy.Other"],
                                    env={**env, "LEAN_BUILD_SEMAPHORE_DIR": f"{tmp}/other", "LAKE_SLEEP": "15"},
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
                   subprocess.Popen(["sh", "-c", "sleep 15", "sem", "--id", "lean-build", "--wait"])]
        try:
            time.sleep(1)
            started = time.monotonic()
            paused = run("sh", str(gate), "--pause", env=env)
            check(paused.returncode == 0 and time.monotonic() - started < 10
                  and all(p.poll() is None for p in foreign), paused.stdout + paused.stderr)
        finally:
            for p in foreign:
                p.kill()
                p.wait()
            run("sh", str(gate), "--resume", env=env)


def lean_build_slots_without_pid_semaphores():
    """Two builds share a gate without sem. A third waits until a killed build releases its lock."""
    with tempfile.TemporaryDirectory() as tmp:
        # Fail if the gate still depends on sem, even where both commands are installed.
        for name, body in (("sem", "exit 97"), ("lake", 'echo "$2" >> "$HOME/started"\nexec sleep "$3"')):
            path = Path(tmp, name)
            path.write_text("#!/bin/sh\n" + body + "\n")
            path.chmod(0o755)
        env = {**os.environ, "HOME": tmp, "PATH": f"{tmp}:{os.environ['PATH']}",
               "LEAN_BUILD_SEMAPHORE_DIR": f"{tmp}/gate", "LEAN_BUILD_SLOTS": "2"}
        builds = []
        started = Path(tmp, "started")

        def launch(target, seconds):
            build = subprocess.Popen(["sh", str(SCRIPTS / "lean_build.sh"), target, str(seconds)], env=env)
            builds.append(build)
            return build

        def wait_until_started(build, target):
            deadline = time.monotonic() + 10
            while not started.exists() or target not in started.read_text().splitlines():
                check(build.poll() is None, f"{target} exited early with {build.returncode}")
                check(time.monotonic() < deadline, f"{target} got no slot")
                time.sleep(0.05)

        try:
            first = launch("Toy.First", 60)
            wait_until_started(first, "Toy.First")
            second = launch("Toy.Second", 60)
            wait_until_started(second, "Toy.Second")
            notes = Path(tmp, "waits.jsonl")
            env["LEAN_GATE_WAIT_FILE"] = str(notes)
            waiting = launch("Toy.Waiting", 0)
            deadline = time.monotonic() + 6
            cw = module("codex_worker")
            cw.alive = lambda pid: False  # no sandbox PID visible to the launcher
            while cw.gate_waited(notes, 0, time.time()) < 1:
                check(time.monotonic() < deadline and waiting.poll() is None, "no wait recorded across sandboxes")
                time.sleep(0.05)
            check(waiting.poll() is None and "Toy.Waiting" not in started.read_text(), "slot cap exceeded")
            first.kill()
            first.wait()
            check(waiting.wait(timeout=10) == 0 and "Toy.Waiting" in started.read_text()
                  and second.poll() is None, "the killed build's slot was not recycled")
            slots = Path(tmp, "gate", "slots")
            slots.chmod(0o300)
            try:
                if not os.access(slots, os.R_OK):
                    paused = run("sh", str(SCRIPTS / "lean_build.sh"), "--pause",
                                 env={**env, "LEAN_BUILD_PAUSE_POLL": "0.1"})
                    check(paused.returncode == 2, "pause claimed success without being able to inspect slots")
            finally:
                slots.chmod(0o700)
        finally:
            for build in builds:
                if build.poll() is None:
                    build.kill()
                build.wait()


if shutil.which("flock"):
    case(lean_build_slots_without_pid_semaphores)
else:
    print("SKIP lean_build_slots_without_pid_semaphores (no flock, testing sem only)")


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
# The footer's confirmation, printed by the agent's shell once its workspace is gone.
CLEANED = {"kind": "tool_result", "summary": json.dumps({"output": "CLEANUP DONE /workspace/agent/vm-n1\n"})}


def vm_module(histories):
    """vm_worker with the platform replaced: `history` answers HISTORIES in turn, the last one repeated; the VM is
    awake; any other request to the platform fails the case (a test never reaches the network)."""
    vm = module("vm_worker")
    calls = []

    def history(team, project, session):
        calls.append(1)
        return histories[min(len(calls), len(histories)) - 1]

    def offline(*args, **kwargs):
        raise AssertionError(f"a test reached the network: {args[:1]}")
    vm.history = history
    vm.weekly_remaining = lambda team: 50.0
    vm.post, vm.transfer = offline, offline
    vm.wake_api = lambda team, **kwargs: {"state": "ready"}
    return vm


def follow_args(run_dir, follow_up, stop_percent=None, send=None, effort=None):
    return Namespace(run_dir=run_dir, follow_up=follow_up, max_input_tokens=0, stop_percent=stop_percent,
                     max_minutes=1, loop=15, poll=0, send=send, effort=effort)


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
    """Both routes: the documented `files_list` (400, as answered on 24 November 2026) and the runtime's."""
    vm = vm_module([[]])

    class Runtime:
        def __init__(self, team, wake=True):
            pass

        def request(self, operation, **fields):
            raise RuntimeError('files.list: invalid_input: "handoff": no such file or directory')

        def close(self):
            pass

    def call(op, body, timeout=60):
        raise RuntimeError('files_list answered 400: {"error":"the VM: \\"handoff\\": no such file or directory",'
                           '"code":"vm_invalid_input"}')
    vm.Runtime, vm.call = Runtime, call
    with tempfile.TemporaryDirectory() as tmp:
        for route in ({}, {"route": "runtime"}):
            Path(tmp, "run.json").write_text(json.dumps({"team": "t", "project": "p", "session": "s", **route}))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = vm.fetch(Namespace(run_dir=tmp, out=f"{tmp}/out"))
            check(code == 1 and "no handoff/ folder" in out.getvalue() and "follow-up" in out.getvalue(),
                  f"{route}: {code} {out.getvalue()}")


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
def vm_finished_run_followed_by_reminders_releases_its_slot():
    """`live_slots` reads the turn's end as `state` does: reminder records after it do not keep the slot."""
    for history, live in ((DONE + [{"kind": "reminders_paused"}, {"kind": "reminder_scheduled"}], False),
                          (RUNNING + [{"kind": "interrupted"}, {"kind": "reminders_paused"}], False),
                          (RUNNING + [{"kind": "reminders_paused"}], True)):
        vm = vm_module([history])
        with tempfile.TemporaryDirectory() as tmp:
            slots, run_dir = Path(tmp, "slots"), Path(tmp, "run")
            slots.mkdir()
            run_dir.mkdir()
            slots.joinpath("p.json").write_text(json.dumps({"run_dir": str(run_dir)}))
            run_dir.joinpath("run.json").write_text(json.dumps({"team": "t", "project": "p", "session": "s"}))
            found = vm.live_slots(slots)
            check(found == (["p.json"] if live else []), f"{history[-2:]}: {found}")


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


@case
def vm_run_finishes_below_the_floor_and_stops_at_two_percent():
    """Below the floor a running turn goes on to its end; below the stop it is interrupted; no follow-up starts."""
    with tempfile.TemporaryDirectory() as tmp:
        vm = vm_module([RUNNING, RUNNING, DONE])
        stops = []
        vm.interrupt = lambda record: stops.append(record["session"])
        vm.weekly_remaining = lambda team: 4.0
        code = follow(vm, follow_args(tmp, False), vm_record(tmp, floor_percent=5, stop_percent=2))
        check(code == 0 and stops == [], f"a turn below the floor was not left to finish: {code} {stops}")
        # Below the stop, including for a legacy run with a floor and no stop.
        for extra in ({"floor_percent": 5, "stop_percent": 2}, {"floor_percent": 5}):
            vm = vm_module([RUNNING])
            vm.interrupt = lambda record: stops.append(record["session"])
            vm.weekly_remaining = lambda team: 1.5
            record = vm_record(tmp, **extra)
            code = follow(vm, follow_args(tmp, False), record)
            check(code == 7 and "quota stop" in record["alerts"][-1]["alert"], f"{extra}: {code} {record}")
        check(stops == ["s", "s"], stops)
        # `wait --stop-percent` overrides the launch's stop.
        vm = vm_module([RUNNING])
        vm.interrupt = lambda record: stops.append(record["session"])
        vm.weekly_remaining = lambda team: 3.0
        code = follow(vm, follow_args(tmp, False, stop_percent=4), vm_record(tmp, floor_percent=5, stop_percent=2))
        check(code == 7, f"the override was ignored: {code}")
        # A follow-up is new work: none below the floor, and no slot taken for it.
        vm = vm_module([DONE])
        vm.weekly_remaining = lambda team: 4.0
        vm.take_slot = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a slot was taken below the floor"))
        record = vm_record(tmp, floor_percent=5, stop_percent=2)
        code = follow(vm, follow_args(tmp, True), record)
        check(code == 7 and "awaiting_follow_up" not in record, f"{code} {record}")


class FakeRuntime:
    """The runtime with one handoff file, `a.lean`, whose content is b"proof"."""
    def __init__(self, team, wake=True):
        self.version = "0.56.0"

    def request(self, op, **fields):
        if op == "files.list":
            return {"entries": [{"name": "a.lean", "kind": "file"}]}
        raise AssertionError(f"unexpected runtime request {op}")

    def close(self):
        pass


def vm_platform(histories, created="vm-n1"):
    """vm_worker with the platform stubbed: one project `p` displayed as CREATED, whose handoff/ holds `a.lean`
    (b"proof"); Platform calls and file transfers recorded in order."""
    vm = vm_module(histories)
    vm.Runtime = FakeRuntime
    vm.download = lambda rt, project, path: b"proof"
    vm.projects = lambda team: [{"name": "p", "display_name": created}, {"name": "q", "display_name": "other"}]
    calls = []
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("files/handoff/a.lean", "proof")
        z.writestr("chats/s.json", "[]")

    def call(op, body, timeout=60):
        calls.append((op, body))
        return {"project_delete": {"state": "trash"}, "project_restore": {"state": "active"},
                "files_list": {"entries": [{"name": "a.lean", "path": "handoff/a.lean", "type": "file"}],
                               "next": None},
                "project_download": {"ticket": "t/1"}}[op]

    def transfer(path, fields=None, upload=None, method="POST", timeout=300):
        calls.append(("transfer", path, fields))
        return packed.getvalue() if path.startswith("project_zip?") else b"proof"
    vm.call, vm.transfer = call, transfer
    return vm, calls


def named(calls, op):
    return [c for c in calls if c[0] == op]


@case
def vm_delete_trashes_only_a_finished_and_fetched_run():
    """`delete` moves the run's own project to the trash only after a verified fetch of the chat's final state."""
    digest = hashlib.sha256(b"proof").hexdigest()
    printed = {"kind": "tool_result", "summary": json.dumps({"output": f"{digest}  handoff/a.lean\n"})}
    finished = DONE[:-1] + [CLEANED, printed, DONE[-1]]
    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp, "run")
        run.mkdir()

        def attempt(vm, unfetched=False):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                try:
                    code = vm.delete(Namespace(run_dir=str(run), unfetched=unfetched, skip_cleanup=False))
                except RuntimeError as error:
                    return 1, str(error)
            return code, out.getvalue()

        def fresh(**extra):
            run.joinpath("run.json").write_text(json.dumps(vm_record(tmp, display_name="vm-n1", **extra)))
        # Still running: refused, nothing deleted.
        fresh()
        vm, calls = vm_platform([RUNNING])
        code, said = attempt(vm)
        check(code == 1 and "still running" in said and calls == [], f"{code} {said} {calls}")
        # Finished but never fetched, or fetched before the turn ended: refused.
        vm, calls = vm_platform([finished])
        code, said = attempt(vm)
        check(code == 1 and "no verified `fetch`" in said and calls == [], f"{code} {said} {calls}")
        vm, calls = vm_platform([RUNNING])
        with contextlib.redirect_stdout(io.StringIO()):
            vm.fetch(Namespace(run_dir=str(run), out=str(Path(tmp, "out"))))
        vm, calls = vm_platform([finished])
        code, said = attempt(vm)
        check(code == 1 and "no verified `fetch`" in said, f"a fetch of a running chat was accepted: {code} {said}")
        # A verified fetch of the final state (documented `files_list` and `files_download`): the transcript and
        # the project's zip are saved, then only project p goes to the trash.
        calls.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            check(vm.fetch(Namespace(run_dir=str(run), out=str(Path(tmp, "out")))) == 0, "fetch")
        check(calls == [("files_list", {"team": "t", "project": "p", "path": "handoff"}),
                        ("transfer", "files_download", {"team": "t", "project": "p", "path": "handoff/a.lean"})],
              f"fetch: {calls}")
        check(json.loads(run.joinpath("run.json").read_text())["fetch"]["verified"], "the fetch was not recorded")
        code, said = attempt(vm)
        check(code == 0 and named(calls, "project_delete") == [("project_delete", {"team": "t", "project": "p"})],
              f"{code} {said} {calls}")
        check([c[0] for c in calls[-3:]] == ["project_download", "transfer", "project_delete"]
              and calls[-2][1] == "project_zip?ticket=t%2F1", f"no zip before the trash: {calls}")
        check(zipfile.ZipFile(run / "project.zip").namelist() == ["files/handoff/a.lean", "chats/s.json"], "zip")
        check(len(json.loads(run.joinpath("history.json").read_text())) == len(finished), "no transcript saved")
        check(json.loads(run.joinpath("run.json").read_text())["project_state"] == "trash", "state not recorded")
        code, said = attempt(vm)
        check(code == 0 and "already in the trash" in said and len(named(calls, "project_delete")) == 1,
              f"deleted twice: {calls}")
        # `restore` takes it back.
        with contextlib.redirect_stdout(io.StringIO()):
            check(vm.restore(Namespace(run_dir=str(run))) == 0, "restore")
        check(calls[-1] == ("project_restore", {"team": "t", "project": "p"}), calls)
        # A project of that name that this run did not create (another display name): never deleted.
        fresh(fetch={"verified": True, "chat_done": True, "turn_records": len(finished)})
        vm, calls = vm_platform([finished], created="someone-else")
        code, said = attempt(vm)
        check(code == 1 and "nothing deleted" in said and calls == [], f"{code} {said} {calls}")
        # An unreadable zip: nothing deleted.
        vm, calls = vm_platform([finished])
        vm.transfer = lambda path, **kwargs: b"not a zip"
        code, said = attempt(vm)
        check(code == 1 and "nothing deleted" in said and not named(calls, "project_delete"), f"{code} {said}")
        # An abandoned run without a handoff: allowed with --unfetched only; so is a chat that never got a message.
        for history_, extra in ((finished, {}), ([], {})):
            fresh(**extra)
            vm, calls = vm_platform([history_])
            code, said = attempt(vm, unfetched=True)
            check(code == 0 and named(calls, "project_delete") == [("project_delete", {"team": "t", "project": "p"})],
                  f"{len(history_)} records: {code} {said} {calls}")


@case
def vm_trailing_reminder_records_end_no_turn():
    """On runtime 0.61.0 the platform adds `reminders_paused` (or another `reminder_*` record) to a chat after its
    turn ends: the turn is still over for `state`, `wait`,
    usage.json, `fetch` and `delete`, and a reminder added after a fetch does not make it stale."""
    digest = hashlib.sha256(b"proof").hexdigest()
    printed = {"kind": "tool_result", "summary": json.dumps({"output": f"{digest}  handoff/a.lean\n"})}
    finished = DONE[:-1] + [CLEANED, printed, DONE[-1]]
    reminded = finished + [{"kind": "reminders_paused"}, {"kind": "reminder_scheduled"}]
    vm = vm_module([[]])
    where = {"team": "t", "project": "p", "session": "s"}
    st = vm.state(where, 15, recs=reminded)
    check(st["done"] and not st["interrupted"] and st["last_user"] == 3, st)
    st = vm.state(where, 15, recs=RUNNING + [{"kind": "interrupted"}, {"kind": "reminders_paused"}])
    check(st["done"] and st["interrupted"], st)
    st = vm.state(where, 15, recs=RUNNING + [{"kind": "reminders_paused"}])
    check(not st["done"], f"a running turn read as ended: {st}")
    with tempfile.TemporaryDirectory() as tmp:
        vm.save_usage(tmp, {"model": "m"}, reminded)
        check(json.loads(Path(tmp, "usage.json").read_text())["complete"], "usage.json incomplete")
        vm = vm_module([RUNNING, reminded])  # the reminder arrives between two polls
        code = follow(vm, follow_args(tmp, False), vm_record(tmp))
        check(code == 0, f"wait did not see the turn end: {code}")
        run = Path(tmp, "run")
        run.mkdir()
        run.joinpath("run.json").write_text(json.dumps(vm_record(tmp, display_name="vm-n1")))
        vm, calls = vm_platform([finished])
        with contextlib.redirect_stdout(io.StringIO()):
            check(vm.fetch(Namespace(run_dir=str(run), out=str(Path(tmp, "out")))) == 0, "fetch")
        vm, calls = vm_platform([reminded])  # reminders added after the fetch
        with contextlib.redirect_stdout(io.StringIO()):
            code = vm.delete(Namespace(run_dir=str(run), unfetched=False, skip_cleanup=False))
        check(code == 0 and named(calls, "project_delete"), f"delete refused: {code} {calls}")


# A finished chat whose latest turn printed no confirmation: the line in the first turn, and the placeholder in
# the agent's text, do not count.
UNCLEANED = [{"kind": "user", "text": "brief"}, CLEANED, {"kind": "turn_complete"}, {"kind": "user", "text": "Go on."},
             {"kind": "model_call", "input_tokens": 10},
             {"kind": "assistant", "text": "Then I print\nCLEANUP DONE <workspace path>"}, {"kind": "turn_complete"}]


def cleanup_turn(*records):
    """UNCLEANED followed by `delete`'s cleanup follow-up, recorded with the launch's model at effort low."""
    vm = module("vm_worker")
    return UNCLEANED + [{"kind": "user", "id": "oc_c", "text": vm.CLEANUP_TEXT + "\n",
                         "settings": {"model": "m", "reasoning_effort": "low"}},
                        {"kind": "model_call", "input_tokens": 10}, *records, {"kind": "turn_complete"}]


def cleanup_delete(tmp, histories, skip_cleanup=False, remaining=50.0):
    """`delete` of a finished and fetched run whose chat answers HISTORIES in turn, `chat_say` answering the id
    oc_c and no other VM slot live: (exit code, stdout, stderr, run.json, Platform calls, `wait` calls)."""
    vm, calls = vm_platform(histories)
    platform, wait, waits = vm.call, vm.wait, []

    def call(op, body, timeout=60):
        if op != "chat_say":
            return platform(op, body, timeout)
        calls.append((op, body))
        return {"message_id": "oc_c"}

    def spy(args):
        waits.append(args)
        return wait(args)
    vm.call, vm.wait, vm.live_slots, vm.CLEANUP_POLL = call, spy, (lambda slots_dir: []), 0
    vm.weekly_remaining = lambda team: remaining
    run = Path(tmp, "run")
    run.mkdir(exist_ok=True)
    run.joinpath("run.json").write_text(json.dumps(vm_record(
        tmp, display_name="vm-n1", model="m", effort="high",
        fetch={"verified": True, "chat_done": True, "turn_records": len(histories[0])})))
    with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
        code = vm.delete(Namespace(run_dir=str(run), unfetched=False, skip_cleanup=skip_cleanup))
    record = json.loads(run.joinpath("run.json").read_text())
    return code, out.getvalue(), err.getvalue(), record, calls, waits


@case
def vm_delete_with_cleanup_confirmed_by_the_run():
    """The latest turn printed `CLEANUP DONE <path>`, in its shell's output or in the agent's text: no follow-up,
    the project goes to the trash and run.json records the confirmation."""
    said = {"kind": "assistant", "text": "Workspace removed.\n`CLEANUP DONE /workspace/agent/vm-n1`"}
    for line in (CLEANED, said):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err, record, calls, waits = cleanup_delete(tmp, [DONE[:-1] + [line, DONE[-1]]])
            check(code == 0 and not waits and not named(calls, "chat_say"), f"{line}: {code} {err} {calls}")
            check(named(calls, "project_delete") == [("project_delete", {"team": "t", "project": "p"})], calls)
            cleanup = record.get("cleanup", {})
            check(cleanup.get("confirmed") is True and cleanup.get("by") == "run"
                  and cleanup.get("workspace") == "/workspace/agent/vm-n1", f"{line}: {cleanup}")
            check(json.loads(out)["cleanup"]["by"] == "run", out)


@case
def vm_delete_sends_one_cleanup_follow_up_that_confirms():
    """No confirmation in the latest turn: one follow-up at effort low with the launch's model and small caps,
    whose turn prints the line; then the project goes to the trash."""
    with tempfile.TemporaryDirectory() as tmp:
        code, out, err, record, calls, waits = cleanup_delete(tmp, [UNCLEANED, UNCLEANED, cleanup_turn(CLEANED)])
        check(code == 0, f"{code} {err}")
        vm = module("vm_worker")
        check(named(calls, "chat_say") == [("chat_say", {"team": "t", "project": "p", "session": "s",
                                                         "text": vm.CLEANUP_TEXT + "\n", "model": "m",
                                                         "reasoning_effort": "low"})], calls)
        check(len(waits) == 1 and waits[0].follow_up and waits[0].effort == "low" and waits[0].max_minutes == 10
              and waits[0].max_input_tokens == 2_000_000, waits)
        ops = [c[0] for c in calls]
        check(named(calls, "project_delete") and ops.index("chat_say") < ops.index("project_download"), ops)
        cleanup = record.get("cleanup", {})
        check(cleanup.get("confirmed") is True and cleanup.get("by") == "follow-up"
              and cleanup.get("workspace") == "/workspace/agent/vm-n1", cleanup)
        check(record["turns"][-1]["user_index"] == len(UNCLEANED) and "awaiting_follow_up" not in record, record)
        check(not Path(tmp, "slots", "p.json").exists(), "the follow-up's slot was not released")
        check(len(json.loads(Path(tmp, "run", "history.json").read_text())) == len(cleanup_turn(CLEANED)),
              "the transcript lacks the cleanup turn")


@case
def vm_delete_without_a_confirmed_cleanup_deletes_nothing():
    """The follow-up's turn ends without the line, or no follow-up can be sent (below the 2% stop, which the
    cleanup follow-up goes down to, rather than the 5% floor): nothing is downloaded or trashed, exit 10, and
    run.json records the failure."""
    said = {"kind": "assistant", "text": "The workspace is already gone."}
    for histories, remaining, sent, exit_of_wait in (([UNCLEANED, UNCLEANED, cleanup_turn(said)], 50.0, 1, 0),
                                                     ([UNCLEANED, UNCLEANED, cleanup_turn(said)], 4.0, 1, 0),
                                                     ([UNCLEANED], 1.0, 0, 7)):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err, record, calls, waits = cleanup_delete(tmp, histories, remaining=remaining)
            check(code == 10, f"{remaining}%: {code} {err}")
            check(len(named(calls, "chat_say")) == sent and len(waits) == 1, f"{remaining}%: {calls}")
            check(not named(calls, "project_download") and not named(calls, "project_delete"),
                  f"{remaining}%: deleted without a confirmed cleanup: {calls}")
            check("not confirmed deleted" in err and "nothing deleted" in err and out == "", err)
            cleanup = record.get("cleanup", {})
            check(cleanup.get("confirmed") is False and cleanup.get("by") == "follow-up"
                  and cleanup.get("detail") == f"cleanup follow-up exit {exit_of_wait}", cleanup)
            check("project_state" not in record and not Path(tmp, "run", "history.json").exists(), record)


@case
def vm_delete_skip_cleanup_sends_nothing_and_says_so():
    with tempfile.TemporaryDirectory() as tmp:
        code, out, err, record, calls, waits = cleanup_delete(tmp, [UNCLEANED], skip_cleanup=True)
        check(code == 0 and not waits and not named(calls, "chat_say"), f"{code} {err} {calls}")
        check(named(calls, "project_delete") == [("project_delete", {"team": "t", "project": "p"})], calls)
        cleanup = record.get("cleanup", {})
        check(cleanup.get("confirmed") is False and cleanup.get("by") == "skipped", cleanup)
        check("--skip-cleanup" in err and json.loads(out)["cleanup"]["by"] == "skipped", f"{err} {out}")


def launch_args(tmp, **overrides):
    brief, upload = Path(tmp, "brief.md"), Path(tmp, "node.tar.gz")
    brief.write_text("Work in {PROJECT_REPO}.\n")
    upload.write_bytes(b"archive")
    return Namespace(**{"run_dir": f"{tmp}/run", "display_name": "vm-x", "session": "node1-high",
                        "brief": str(brief), "upload": [str(upload)], "model": "m", "effort": "high",
                        "max_input_tokens": 10, "max_minutes": 5, "no_footer": False, "no_guard": False,
                        "floor_percent": 5, "stop_percent": 2, "max_vm_workers": 4,
                        "slots_dir": f"{tmp}/slots", "verify_seconds": 1, "route": "api", "team": None,
                        **overrides})


@case
def vm_launch_uses_the_documented_operations():
    """`launch` checks the effort before creating anything, then creates the project, uploads and reads back,
    creates the chat with `--session` as its title, and sends the brief with the model and effort."""
    with tempfile.TemporaryDirectory() as tmp:
        vm, ops, stored, created = vm_module([[]]), [], {}, []

        def call(op, body, timeout=60):
            ops.append((op, body))
            if op == "model_catalog":
                return {"models": [{"id": "m", "enabled": True, "reasoning": ["high", "low"]}]}
            if op == "project_create":
                created.append(body)
                return {"name": "p", "display_name": body["display_name"], "private": False}
            if op == "chat_create":
                return {"project": "p", "session": "chat-1", "title": body["title"]}
            return {"project_training": {}, "chat_say": {"message_id": "oc_1"}}[op]

        def transfer(path, fields=None, upload=None, method="POST", timeout=300):
            ops.append(("transfer", path, fields))
            if upload is not None:
                stored[fields["path"]] = Path(upload).read_bytes()
                return b'{"size": 7}'
            return stored[fields["path"]]

        def verify(run_dir, record, seconds):
            record["launch_check"] = {"result": "ok", "detail": "", "at": "now"}
            return 0
        vm.call, vm.transfer, vm.team_id = call, transfer, lambda given: "t"
        vm.projects = lambda team: [{"name": "p", "display_name": "vm-x", "training": False}] if created else []
        vm.verify_launch, vm.start_guard = verify, lambda run_dir: 4242
        try:
            vm.launch(launch_args(tmp, effort="max"))
            raise AssertionError("an effort the model does not offer was launched")
        except RuntimeError as error:
            check("offers the efforts" in str(error) and [o[0] for o in ops] == ["model_catalog"], f"{error} {ops}")
        ops.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            code = vm.launch(launch_args(tmp))
        check(code == 0, code)
        check([o[0] if o[0] != "transfer" else o[1] for o in ops]
              == ["model_catalog", "project_create", "project_training", "files_upload", "files_download",
                  "chat_create", "chat_say"], ops)
        check(ops[5][1] == {"team": "t", "project": "p", "title": "node1-high"}, ops[5])
        say = ops[6][1]
        check(say["model"] == "m" and say["reasoning_effort"] == "high" and say["session"] == "chat-1"
              and "/workspace/nucleus/work/projects/p/repo" in say["text"] and "Standard rules" in say["text"], say)
        record = json.loads(Path(tmp, "run", "run.json").read_text())
        check(record["session"] == "chat-1" and record["message_id"] == "oc_1" and record["route"] == "api"
              and record["uploads"][0]["sha256"] == hashlib.sha256(b"archive").hexdigest(), record)


@case
def vm_stop_uses_chat_stop_and_leaves_ultramath_alone():
    vm, ops = vm_module([[]]), []
    vm.call = lambda op, body, timeout=60: ops.append((op, body)) or {}
    vm.interrupt({"team": "t", "project": "p", "session": "chat-1"})
    check(ops == [("chat_stop", {"team": "t", "project": "p", "session": "chat-1", "stop_ultramath": False})], ops)


@case
def vm_follow_up_sent_with_model_and_effort_and_checked():
    """`wait --follow-up --send` sends with the launch's model and the asked effort, and stops a turn that the chat
    recorded otherwise (a message without a model runs the platform's default one)."""
    def answered(settings):
        return DONE + [{"kind": "user", "id": "oc_9", "settings": settings},
                       {"kind": "model_call", "input_tokens": 10}, {"kind": "turn_complete"}]
    with tempfile.TemporaryDirectory() as tmp:
        text = Path(tmp, "followup.md")
        text.write_text("Try the other route.\n")
        for settings, expected in (({"model": "m", "reasoning_effort": "low"}, 0),
                                   ({"model": "deepseek/deepseek-v4.1-flash", "reasoning_effort": "default"}, 5)):
            vm, ops, stops = vm_module([DONE, answered(settings)]), [], []
            vm.live_slots = lambda slots_dir: []
            vm.interrupt = lambda record: stops.append(record["session"])
            vm.call = lambda op, body, timeout=60: ops.append((op, body)) or {"message_id": "oc_9"}
            record = vm_record(tmp, model="m", effort="high")
            code = follow(vm, follow_args(tmp, True, send=str(text), effort="low"), record)
            check(code == expected, f"{settings}: {code} {record.get('alerts')}")
            check(ops == [("chat_say", {"team": "t", "project": "p", "session": "s", "text": "Try the other route.\n",
                                        "model": "m", "reasoning_effort": "low"})], ops)
            if expected == 5:
                check("follow-up check failed" in record["alerts"][-1]["alert"], record["alerts"])
        # --send without --follow-up, or with no file: nothing sent.
        Path(tmp, "run.json").write_text(json.dumps(vm_record(tmp)))
        with contextlib.redirect_stderr(io.StringIO()):
            for args in (Namespace(run_dir=tmp, max_minutes=None, follow_up=False, send=str(text), poll=0),
                         Namespace(run_dir=tmp, max_minutes=None, follow_up=True, send=f"{tmp}/none.md", poll=0)):
                check(vm.wait(args) == 1, args)


# wave_check.py

PS_SAMPLE = """\
 101 codex exec --model moonshotai/kimi-k3.1-pro -c model_provider="openmathos" --json --output-last-message /t/r.md
 101 /opt/node codex-helper
 202 codex exec --model gpt-6-astra -c sandbox_mode="read-only" --json --output-last-message /t/a.md
 303 claude -p --model opus --restricted --tools Read,Grep,Glob --permission-mode dontAsk
 404 claude -p --model opus --restricted --tools Read,Edit,Write,Bash(lean-build:*) --permission-mode dontAsk
 505 /bin/zsh -c grep codex exec
 606 /tooling/bin/agy -p brief --model gemini-4-neon-high --mode accept-edits --settings {} --log-file /t/agy.log
 707 agy -p brief --model gemini-4-carbon-high --mode plan --settings {} --log-file /t/b/agy.log
 808 agy -p hello --model gemini-4-neon-high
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
    check(counts == {"kimi": 1, "codex": 1, "claude": 2, "gemini": 2, "compiling": 3}, counts)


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
def wave_check_reads_the_gemini_pool():
    """The Gemini pool from a stand-in `agy usage --json`, its floors, the parallel limit and the Codex fallback."""
    wc = module("wave_check")
    with tempfile.TemporaryDirectory() as tmp:
        agy = Path(tmp, "agy")
        agy.write_text(FAKE_AGY.replace("WORKER", ""))
        agy.chmod(0o755)
        env_backup = dict(os.environ)
        try:
            os.environ.update({"WEEKLY": "40", "FIVE": "80", "POOL_BROKEN": f"{tmp}/broken"})
            pool = wc.gemini(str(agy), 10, 5)
            check(pool == {"weekly": 40.0, "five_hour": 80.0, "room": 30.0}, pool)
            os.environ["FIVE"] = "4"
            check(wc.gemini(str(agy), 10, 5)["room"] < 0, "five-hour floor ignored")
            Path(tmp, "broken").touch()
            check("error" in wc.gemini(str(agy), 10, 5), "unreadable pool not reported")
        finally:
            os.environ.clear(); os.environ.update(env_backup)
    check(wc.gemini(str(Path("/nonexistent/agy")), 10, 5) == {"absent": True}, "absent agy")
    short = [{"name": "a", "room": -1, "server_block": False}]
    notes = wc.notes(wave(codex=short, gemini={"weekly": 40.0, "five_hour": 80.0, "room": 30.0}), 5, 4)
    check(any("Gemini Neon high" in n for n in notes), notes)
    low = wc.notes(wave(gemini={"weekly": 8.0, "five_hour": 80.0, "room": -2.0}), 5, 4)
    check(any("launch no Gemini worker" in n for n in low), low)
    full = wc.notes(wave(gemini={"weekly": 40.0, "five_hour": 80.0, "room": 30.0},
                         machine={"kimi": 0, "codex": 0, "claude": 0, "gemini": 2, "compiling": 1, "lean": 1}), 5, 4)
    check(any("the most allowed at once (2)" in n for n in full), full)
    check(not any("Gemini" in n for n in wc.notes(wave(), 5, 4)), "Gemini notes without agy")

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
def wave_check_queries_only_selected_pools():
    wc = module("wave_check")
    calls = []

    def reader(name, result):
        def read(*_):
            calls.append(name)
            return result
        return read

    wc.open_math = reader("open-math-os", {"error": "fixture"})
    wc.codex = reader("codex", [{"name": "sample", "room": 10, "server_block": False}])
    wc.claude_workers = reader("claude-workers", [])
    wc.gemini = reader("gemini", {"absent": True})
    wc.machine = lambda: dict.fromkeys(("kimi", "codex", "claude", "gemini", "compiling", "lean"), 0)
    wc.live_slots = lambda _: 0
    args = Namespace(pools=[], open_math_floor=5, accounts="unused", codex="unused", claude_workers="unused",
                     agy="unused", gemini_floor_weekly=10, gemini_floor_five_hour=5, slots_dir="unused",
                     plan=None, cap=1, vm_cap=4, lean_cap=4, gemini_max=2)
    result = wc.check(args)
    check(not calls and "compiling-worker places free" in shown(wc, result), result)
    check("Open Math OS:" not in shown(wc, result) and "Codex:" not in shown(wc, result), result)
    args.pools = ["codex"]
    result = wc.check(args)
    check(calls == ["codex"] and "Codex: sample room 10" in shown(wc, result), result)


@case
def wave_check_reads_the_api_pools():
    wc = module("wave_check")
    state = {"accounts": {
        "primary": {"kind": "subscription", "active": 0, "ceiling": 3, "blocks": {}, "quota": None,
                "below_floor": "seven_day window at 95% until 2026-11-30T12:00:00+00:00"},
        "secondary": {"kind": "subscription", "active": 0, "ceiling": 3, "blocks": {"secondary": {"cause": "usage_limit"}},
                "quota": None, "below_floor": None},
        "primary-api": {"kind": "api", "active": 0, "ceiling": 3, "blocks": {}, "enabled": True, "left_usd": 49.99,
                    "monthly_budget_usd": 50},
        "secondary-api": {"kind": "api", "active": 1, "ceiling": 3, "blocks": {}, "enabled": True, "left_usd": 0.4,
                    "monthly_budget_usd": 200}}}  # synthetic amounts, not the real budgets
    with tempfile.TemporaryDirectory() as tmp:
        launcher = Path(tmp) / "claude_worker.py"  # a stand-in launcher: `state` prints the readings above
        launcher.write_text(f"import json\nprint(json.dumps({state!r}))\n")
        rows = wc.claude_workers(str(launcher))
    kinds = {a["name"]: a.get("kind", "subscription") for a in rows}
    check(kinds == {"primary": "subscription", "secondary": "subscription", "primary-api": "api", "secondary-api": "api"}, rows)
    r = wave(claude_workers=rows)
    r["notes"] = wc.notes(r, 5, 4)
    fallback = [n for n in r["notes"] if "go to the API pools" in n]
    check(len(fallback) == 1 and "primary-api 49.99 USD left" in fallback[0] and "secondary-api" not in fallback[0],
          r["notes"])
    check(any("secondary-api has used its monthly budget" in n for n in r["notes"]), r["notes"])
    text = shown(wc, r)
    check("Claude API pools" in text and "primary-api 49.99 of 50 USD" in text and "BELOW ITS FLOOR" in text, text)
    # While a subscription account can take a worker, nothing goes to the API pools.
    rows[0]["below_floor"] = None
    check(not any("API pools" in n for n in wc.notes(wave(claude_workers=rows), 5, 4)), "fallback with primary free")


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
def node_brief_paths_follow_the_nodes_home():
    """The brief's paths are rewritten when the coordinator and node have different home directories."""
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        node.brief.write_text(f"Read {node.local}/R/proj/source/paper.pdf, not /elsewhere{node.local}x.\n")
        found = node.launch("b1", "true")
        check(found.returncode == 0, found.stdout + found.stderr)
        sent = (node.home / "R" / "proj" / ".orchestration" / "b1" / "brief.md").read_text()
        check(f"Read {node.home}/R/proj/source/paper.pdf" in sent and str(node.local) not in sent.split(",")[0],
              sent)
        check(node.brief.read_text().startswith(f"Read {node.local}/"), "the local brief was changed")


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


@case
def import_closure_reads_every_form_of_import():
    ic = module("import_closure")
    header = ("/-! A file. import Hidden -/\nmodule\n\n-- import Commented\npublic import A.B\nmeta import «C D».E\n"
              "import all F\npublic meta import G -- import H\nimport I\n\nnamespace X\nimport J\n")
    check(ic.imports(header) == ["A.B", "«C D».E", "F", "G", "I"], ic.imports(header))
    check(ic.imports("prelude\nimport Init.Core\ndef x := 1\n") == ["Init.Core"], "prelude")
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "lakefile.toml").write_text('[[lean_lib]]\nname = "L"\nsrcDir = "src"\n')
        check(ic.source_dirs(Path(tmp)) == [".", "src"], ic.source_dirs(Path(tmp)))
        Path(tmp, "lakefile.toml").write_text('srcDir = "src"\n\n[[lean_lib]]\nname = "L"\nsrcDir = "lib"\n')
        check("src/lib" in ic.source_dirs(Path(tmp)), ic.source_dirs(Path(tmp)))
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        for name in ("Renamed/Old.lean", "S/Sup.lean"):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("theorem t : True := trivial\n")
        for command in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.com",
                                                        "commit", "-q", "-m", "start")):
            run("git", "-C", str(repo), *command, env=GIT_ENV)
        (repo / "Renamed/Old.lean").rename(repo / "New.lean")
        run("git", "-C", str(repo), "add", "-N", "New.lean", env=GIT_ENV)  # a rename in the working tree: " R"
        (repo / "S/Sup.lean").write_text("theorem t : True := by trivial\n")
        found = ic.uncommitted(repo)
        check({"New.lean", "S/Sup.lean"} <= found and "Renamed/Old.lean" not in found, found)


@case
def sweep_path_dependencies_are_normalized_and_stale_modules_found():
    """Resolve relative dependency paths and detect stale modules whose sources disappeared."""
    cs = module("checkpoint_sweep")
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp, "repo")
        repo.mkdir()
        repo.joinpath("lake-manifest.json").write_text(json.dumps({"packages": [
            {"type": "path", "dir": "vendor/a/../b"}, {"type": "path", "dir": "./c"},
            {"type": "path", "dir": "../outside"}, {"type": "git", "dir": ".lake/packages/m"}]}))
        for command in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.com",
                                                        "commit", "-q", "-m", "start")):
            run("git", "-C", str(repo), *command, env=GIT_ENV)
        found = cs.path_dependencies(repo, "HEAD")
        check(found == ["vendor/b", "c", "../outside"], found)
        build = Path(tmp, "build")
        for name in ("lib/lean/A/B.olean", "lib/lean/A/B.ilean", "lib/lean/A/B/C.olean", "lib/lean/A/B/C.trace",
                     "ir/A/B/C.c", "lib/lean/X.olean", "ir/A/B.c"):
            build.joinpath(name).parent.mkdir(parents=True, exist_ok=True)
            build.joinpath(name).write_text("x")
        modules, files = cs.stale_artifacts(build, ["src/A/B.lean", "X.lean", "notes.md"])
        check(modules == ["A/B/C"] and [f.relative_to(build).as_posix() for f in files]
              == ["ir/A/B/C.c", "lib/lean/A/B/C.olean", "lib/lean/A/B/C.trace"], (modules, files))


@case
def node_snapshot_carries_the_uncommitted_suppliers():
    """snapshot: HEAD plus the uncommitted files of the target's import closure, nothing else, pushed as a branch;
    the worker's change comes back alone; a fetch URL leading elsewhere is refused (C21)."""
    with tempfile.TemporaryDirectory() as tmp:
        node = Node(tmp)
        local, remote_repo, elsewhere = node.local / "R" / "proj", node.home / "R" / "proj", Path(tmp, "elsewhere.git")
        ident = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
        local.mkdir(parents=True)
        for name, text in (("lakefile.toml", 'name = "p"\n'), ("C.lean", "theorem c : True := trivial\n"),
                           ("E.lean", "theorem e : True := trivial\n"),
                           ("A.lean", "import B\nimport Mathlib.Foo\n\ntheorem a : True := trivial\n")):
            local.joinpath(name).write_text(text)
        for command in (git + ["init", "-q", "-b", "main", str(local)], git + ["-C", str(local), "add", "-A"],
                        git + ["-C", str(local), "commit", "-q", "-m", "start"],
                        git + ["init", "-q", "-b", "main", str(remote_repo)],
                        git + ["-C", str(remote_repo), "config", "receive.denyCurrentBranch", "updateInstead"],
                        git + ["-C", str(local), "remote", "add", "node", "user@node:R/proj"],
                        git + ["-C", str(local), "push", "-q", str(remote_repo), "main"],
                        git + ["init", "-q", "--bare", str(elsewhere)]):
            done = run(*command)
            check(done.returncode == 0, f"{command}: {done.stderr}")
        # Uncommitted: B (untracked, in the closure), C (changed, imported by B), D and E (outside the closure).
        local.joinpath("B.lean").write_text("module\n/- import D -/\npublic import C -- import E\n")
        local.joinpath("C.lean").write_text("theorem c : True := trivial\ntheorem c2 : True := trivial\n")
        local.joinpath("D.lean").write_text("theorem d : True := trivial\n")
        local.joinpath("E.lean").write_text("theorem e2 : True := trivial\n")
        status = lambda: run("git", "-C", str(local), "status", "--porcelain").stdout
        before, head = status(), run("git", "-C", str(local), "rev-parse", "HEAD").stdout
        node.tool("lake", "exit 0\n")
        remote_repo.joinpath(".lake").mkdir()
        made = node.run("snapshot", "proj", "s1", "A", **ident)
        listed = [line.strip() for line in made.stdout.splitlines() if line.startswith("  ")]
        snap = run("git", "-C", str(local), "rev-parse", "refs/node-snapshots/s1").stdout.strip()
        show = lambda path: run("git", "-C", str(local), "show", f"{snap}:{path}").stdout
        check(made.returncode == 0 and listed == ["B.lean", "C.lean"], made.stdout + made.stderr)
        check(run("git", "-C", str(remote_repo), "rev-parse", "snap-s1").stdout.strip() == snap
              and "c2" in show("C.lean") and "e2" not in show("E.lean") and show("D.lean") == ""
              and status() == before and run("git", "-C", str(local), "rev-parse", "HEAD").stdout == head,
              f"snapshot {snap}: C {show('C.lean')!r} E {show('E.lean')!r}\n{status()}")
        again = node.run("snapshot", "proj", "s1", "A", **ident)
        check(again.returncode == 2 and "exists" in again.stderr, again.stdout + again.stderr)
        missing = node.run("snapshot", "proj", "s2", "Nope", **ident)
        check(missing.returncode == 2 and "has no file" in missing.stdout + missing.stderr,
              missing.stdout + missing.stderr)
        made = node.run("worktree", "proj", "s1", "snap-s1")
        tree = node.home / "R" / "proj-wt" / "s1"
        check(made.returncode == 0 and tree.joinpath("B.lean").is_file(), made.stdout + made.stderr)
        tree.joinpath("A.lean").write_text("import B\n\ntheorem a : True := by trivial\n")
        run(*git, "-C", str(tree), "commit", "-q", "-am", "the worker's change")
        fetched = node.run("fetch", "proj", "s1")
        diff = run("git", "-C", str(local), "diff", "--name-only", snap, "wt-s1").stdout.split()
        check(fetched.returncode == 0 and diff == ["A.lean"], fetched.stdout + fetched.stderr + str(diff))
        run("git", "-C", str(local), "remote", "set-url", "node", str(elsewhere))
        run("git", "-C", str(local), "remote", "set-url", "--push", "node", "user@node:R/proj")
        refused = node.run("fetch", "proj", "s1")
        check(refused.returncode == 2 and "would read" in refused.stderr and "elsewhere.git" in refused.stderr,
              refused.stdout + refused.stderr)
        run("git", "-C", str(local), "remote", "set-url", "node", "user@node:R/proj")
        removed = node.run("remove", "proj", "s1")
        check(removed.returncode == 0 and "removed branch snap-s1" in removed.stdout
              and run("git", "-C", str(local), "rev-parse", "-q", "--verify", "refs/node-snapshots/s1").stdout.strip()
              == snap, removed.stdout + removed.stderr)
        gone_wt = node.run("remove", "proj", "s1")
        check(gone_wt.returncode == 2 and "not removed" in gone_wt.stderr, gone_wt.stdout + gone_wt.stderr)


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
    outcome = {"session_id": "s1", "finished_at": "2026-11-01T12:00:00+00:00", "account": "secondary", "effort": "high",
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
        row = ledger.rows[("Claude worker", "Claude worker (secondary)", "claude-opus-5-5", "high")]
        check(len(ledger.rows) == 1 and row["count"] == 1 and row["input"] == 1000 and row["cached"] == 900
              and row["output"] == 50, dict(ledger.rows))
        check(any("node8" in item and "no model usage" in item for item in ledger.missing), ledger.missing)


# Home paths in publication-scan fixtures name a synthetic user.
MACOS_TEST_HOME = Path("/Users", "sample-user").as_posix()
LINUX_TEST_HOME = Path("/home", "sample-user").as_posix()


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
        commit(repo, {"notes.md": f"Built on {MACOS_TEST_HOME}/proj for secretlab.\nLet $2$ be the base case.\n",
                      "CITED_WORKS_ERRATA.md": "draft\n"}, "start", address="maintainer@example.org")
        commit(repo, {"notes.md": "Let $2$ be the base case.\n", "CITED_WORKS_ERRATA.md": None}, "clean up",
               address="person@private.example")
        code, report = publication_scan(repo, "--terms", str(terms))
        found = [(f["kind"], f["where"].partition(":")[2], f["match"]) for f in report["history"]]
        check(code == 1 and "fresh history" in report["verdict"], report)
        check(("home path", "notes.md:1", MACOS_TEST_HOME) in found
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
        Path(repo, "draft.md").write_text(f"made on {LINUX_TEST_HOME} for SecretLab\n")  # untracked, not ignored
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
                      "corrigendum/CORRIGENDUM.tex": "a real draft\n",
                      # two occurrences of one home path on one line: one finding
                      "notes.md": f"cd {MACOS_TEST_HOME} && ls {MACOS_TEST_HOME}\n"}, "start")
        code, report = publication_scan(repo, "--terms", str(terms))
        found = [(f["kind"], f["where"].partition(":")[2], f["match"]) for f in report["history"]]
        drafts = [where for kind, where, _ in found if kind == "private draft"]
        check(code == 1 and sorted(drafts) == ["CITED_WORKS_ERRATA.md", "corrigendum/CORRIGENDUM.tex"], found)
        check(("private term", ".agents/skills/lean-workflow/assets/ERRATUM.tex:1", "secretlab") in found, found)
        check(found.count(("home path", "notes.md:1", MACOS_TEST_HOME)) == 1, found)
        tree = [(f["kind"], f["where"], f["match"]) for f in report["tree"]]
        check(tree.count(("home path", "notes.md:1", MACOS_TEST_HOME)) == 1
              and sorted(w for k, w, _ in tree if k == "private draft")
              == ["CITED_WORKS_ERRATA.md", "corrigendum/CORRIGENDUM.tex"], tree)


@case
def publication_scan_tree_only_at_the_checked_out_commit():
    with tempfile.TemporaryDirectory() as tmp:
        repo = git_repo(Path(tmp, "repo"))
        terms = Path(tmp, "terms.txt")
        terms.write_text("secretlab\n")
        commit(repo, {"README.md": "Let $2$ be prime.\n"}, "start")
        done = run("git", "-C", str(repo), "checkout", "-q", "-b", "other", env=GIT_ENV)
        check(done.returncode == 0, done.stderr)
        commit(repo, {"other.md": f"built on {LINUX_TEST_HOME}\n"}, "other work")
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
        commit(repo, {"notes.md": f"built on {MACOS_TEST_HOME}/drafts\n"}, "leak")
        done = push()
        check(done.returncode != 0 and "push refused" in done.stderr, done.stdout + done.stderr)
        run("git", "-C", str(repo), "config", "remote.origin.leanPublicationScan", "false", env=GIT_ENV)
        done = push()
        check(done.returncode == 0, f"an exempted remote was refused: {done.stderr}")


# gemini_worker.py



# lean-publication's challenge_anchors.py

CHALLENGE_ANCHORS = PUBLICATION_SCAN.parent / "challenge_anchors.py"


def anchors(tmp, source, theorems, definitions=()):
    """Run challenge_anchors.py on SOURCE with a comparator.json selecting THEOREMS and DEFINITIONS."""
    Path(tmp, "Challenge.lean").write_text(source)
    Path(tmp, "comparator.json").write_text(json.dumps({
        "challenge_module": "Challenge", "solution_module": "Solution", "theorem_names": list(theorems),
        "definition_names": list(definitions), "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"]}))
    done = run(sys.executable, "-I", "-B", str(CHALLENGE_ANCHORS), f"{tmp}/Challenge.lean", f"{tmp}/comparator.json")
    return done.returncode, done.stdout + done.stderr


# Synthetic Challenge with an explicit declaration for every selected auxiliary lemma.
ANCHORED = """\
module

public import Mathlib

/-! # Challenge -/

@[expose] public section
set_option autoImplicit false
universe u

namespace Example.Maps
structure D (T : ℝ) (E : Type*) [TopologicalSpace E] where
  toFun : Set.Icc (0 : ℝ) T → E
variable {T : ℝ} {E : Type*}
end Example.Maps

noncomputable def Example.Maps.instMetricSpace.{u_1} : {T : ℝ} → {E : Type u_1} → [inst : MetricSpace E] →
    MetricSpace (D T E) := by sorry -- definition hole
theorem Example.Maps.instBorelSpace.{u_1} : ∀ {T : ℝ} {E : Type u_1} [inst : MetricSpace E], True := by sorry
theorem Example.Maps.instFunLikeD._proof_1.{u_1} : True := by sorry
instance Example.Maps.instFunLikeD [TopologicalSpace E] : FunLike (D T E) (Set.Icc (0 : ℝ) T) E where
  coe f := f.toFun
  coe_injective' := Example.Maps.instFunLikeD._proof_1

namespace SimpleGraph
variable {V : Type*} {G : SimpleGraph V}
theorem Connected.metricSpace._proof_1 : True := by sorry
@[instance_reducible] noncomputable def Connected.metricSpace (hG : G.Connected) : MetricSpace V := by sorry
end SimpleGraph

namespace Example.Geometry.Shapes
noncomputable section
protected theorem sampleDist._proof_1 : ((1 : ℕ) + (1 : ℕ)).AtLeastTwo := by sorry
private lemma helper : True := trivial
end
instance instNonemptyPoint (g : C(unitInterval, ℝ)) : Nonempty (Point g) := ⟨⟨0⟩⟩
instance (priority := 100) instCompactSpaceSpace : CompactSpace ℝ := by sorry
abbrev Space (g : C(unitInterval, ℝ)) : Type := SeparationQuotient (Point g)
class inductive Shape | round
inductive Colour | red
end Example.Geometry.Shapes

namespace ExampleResults
open scoped Classical in
theorem sampleBound (n : ℕ) : 0 ≤ n := by sorry
end ExampleResults
"""
ANCHORED_NAMES = [
    "Example.Maps.instBorelSpace", "Example.Maps.instFunLikeD._proof_1", "Example.Maps.instFunLikeD",
    "SimpleGraph.Connected.metricSpace._proof_1", "Example.Geometry.Shapes.sampleDist._proof_1",
    "Example.Geometry.Shapes.instNonemptyPoint", "Example.Geometry.Shapes.instCompactSpaceSpace",
    "Example.Geometry.Shapes.Space", "Example.Geometry.Shapes.Shape", "Example.Geometry.Shapes.Colour",
    "Example.Maps.D", "ExampleResults.sampleBound"]


@case
def challenge_anchors_pass_when_every_name_is_declared():
    """Every selected name declared on its own line (universe suffixes, attributes, modifiers, priorities,
    `open ... in`, an anonymous section) passes, definition names included."""
    with tempfile.TemporaryDirectory() as tmp:
        code, out = anchors(tmp, ANCHORED, ANCHORED_NAMES, ["Example.Maps.instMetricSpace",
                                                            "SimpleGraph.Connected.metricSpace"])
        check(code == 0 and "all 14 selected names" in out, out)


@case
def challenge_anchors_refuse_an_anonymous_instance_proof():
    """Generated proofs of instances lack a declaration line. Names inside comments and strings also fail."""
    source = """\
namespace Example.Maps
structure D (T : ℝ) (E : Type*) [TopologicalSpace E] where
  toFun : Set.Icc (0 : ℝ) T → E
variable {T : ℝ} {E : Type*}
instance [TopologicalSpace E] : FunLike (D T E) (Set.Icc (0 : ℝ) T) E where
  coe f := f.toFun
  coe_injective' f g h := by cases f; cases g; congr
end Example.Maps
namespace Example.Metrics
noncomputable instance SamplePoint.instPseudoMetricSpace (e : ℕ) : PseudoMetricSpace ℝ where
  dist x y := |x - y|
  dist_self := by simp
-- theorem SamplePoint.instPseudoMetricSpace._proof_2 : True := by sorry
/-- A docstring that mentions
theorem SamplePoint.instPseudoMetricSpace._proof_3 : True := by sorry -/
def s : String := "theorem SamplePoint.instPseudoMetricSpace._proof_4 : True"
end Example.Metrics
"""
    selected = ["Example.Maps.D", "Example.Maps.instFunLikeDElemRealIccOfNat._proof_1",
                "Example.Metrics.SamplePoint.instPseudoMetricSpace",
                *[f"Example.Metrics.SamplePoint.instPseudoMetricSpace._proof_{i}" for i in (1, 2, 3, 4)]]
    with tempfile.TemporaryDirectory() as tmp:
        code, out = anchors(tmp, source, selected)
        listed = [line.split()[0] for line in out.splitlines()[1:]]
        check(code == 1 and "5 of 7 selected names" in out and listed == selected[1:2] + selected[3:]
              and out.count("(auto-generated)") == 5, out)


@case
def challenge_anchors_follow_namespaces():
    """Names are qualified by the enclosing namespaces: nested and dotted namespaces closed one part at a time,
    named sections and `mutual` blocks adding nothing, `_root_`, dotted names inside a namespace, a keyword and
    its name on two lines; a name selected in the wrong namespace is reported."""
    source = """\
namespace A.B
def inB : ℕ := 0
section S
theorem inS : True := trivial
end S
mutual
def even : ℕ → Bool | 0 => true | n + 1 => odd n
def odd : ℕ → Bool | 0 => false | n + 1 => even n
end
end B
def Foo.bar : ℕ := 1
theorem _root_.Top.level : True := trivial
theorem
  split : True := trivial
def «quoted name» : ℕ := 2
end A
def outside : ℕ := 3
"""
    right = ["A.B.inB", "A.B.inS", "A.B.even", "A.B.odd", "A.Foo.bar", "Top.level", "A.split", "A.quoted name",
             "outside"]
    with tempfile.TemporaryDirectory() as tmp:
        code, out = anchors(tmp, source, right)
        check(code == 0, out)
        code, out = anchors(tmp, source, right + ["A.inB", "A.B.S.inS", "A.Top.level", "B.inB"])
        listed = [line.strip() for line in out.splitlines()[1:]]
        check(code == 1 and listed == ["A.inB", "A.B.S.inS", "A.Top.level", "B.inB"], out)


@case
def challenge_anchors_unreadable_input_exits_2():
    """A missing Challenge or a comparator.json that is not JSON exits 2, not a pass."""
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "comparator.json").write_text("{not json")
        Path(tmp, "Challenge.lean").write_text("def x : ℕ := 0\n")
        for challenge in (f"{tmp}/Challenge.lean", f"{tmp}/Missing.lean"):
            done = run(sys.executable, "-I", "-B", str(CHALLENGE_ANCHORS), challenge, f"{tmp}/comparator.json")
            check(done.returncode == 2 and "cannot read" in done.stderr, done.stdout + done.stderr)


@case
def challenge_anchors_require_module_headers_in_a_repository():
    """Require module headers on tracked Lean sources, including the root import file.
    Ignore untracked files and the exempt lakefile."""
    with tempfile.TemporaryDirectory() as tmp:
        run("git", "-C", tmp, "init", "-q")
        Path(tmp, "Project").mkdir()
        Path(tmp, "Project", "Defs.lean").write_text("/-! # Defs -/\n-- a comment\nmodule\n\npublic import Mathlib\n")
        Path(tmp, "Project.lean").write_text("import Project.Defs\n")
        Path(tmp, "Scratch.lean").write_text("import Mathlib\n")
        Path(tmp, "lakefile.lean").write_text("import Lake\nopen Lake DSL\n\npackage project\n")
        Path(tmp, "Challenge.lean").write_text(ANCHORED)
        Path(tmp, "comparator.json").write_text(json.dumps({"theorem_names": ["ExampleResults.sampleBound"]}))
        run("git", "-C", tmp, "add", "Project/Defs.lean", "Project.lean", "Challenge.lean", "comparator.json",
            "lakefile.lean")
        cmd = (sys.executable, "-I", "-B", str(CHALLENGE_ANCHORS), f"{tmp}/Challenge.lean", f"{tmp}/comparator.json")
        done = run(*cmd)
        out = done.stdout + done.stderr
        check(done.returncode == 1 and "1 tracked Lean file(s)" in out and "  Project.lean" in out
              and "Scratch.lean" not in out and "Defs.lean" not in out and "lakefile" not in out, out)
        Path(tmp, "Project.lean").write_text("module\n\npublic import Project.Defs\n")
        done = run(*cmd)
        check(done.returncode == 0 and "tracked Lean file" not in done.stdout, done.stdout + done.stderr)


def gemini_env(tmp, worker=""):
    """A task, a stand-in `agy` (its pool from $WEEKLY and $FIVE; it runs WORKER), and the stand-in `ps`."""
    bin_dir = Path(tmp, "bin")
    bin_dir.mkdir()
    for name, text in (("ps", FAKE_PS), ("agy", FAKE_AGY.replace("WORKER", worker))):
        bin_dir.joinpath(name).write_text(text)
        bin_dir.joinpath(name).chmod(0o755)
    Path(tmp, "task").mkdir()
    Path(tmp, "task", "brief.md").write_text("brief\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "PS_BROKEN": f"{tmp}/ps-broken",
           "POOL_BROKEN": f"{tmp}/pool-broken", "MARK": f"{tmp}/mark"}
    args = ("--task-dir", f"{tmp}/task", "--cd", tmp, "--agy", str(bin_dir / "agy"),
            "--slots-dir", f"{tmp}/slots")
    return env, args


@case
def gemini_pool_floors_launch_nothing():
    """Below either floor, or with the pool unreadable, nothing is launched (75)."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp)
        for extra_env, note in (({"WEEKLY": "8"}, "below its floor"), ({"FIVE": "3"}, "below its floor"),
                                ({}, "pool unknown")):
            if note == "pool unknown":
                Path(tmp, "pool-broken").touch()
            found = python("gemini_worker.py", "launch", *args, "--allow-command", "lean-build X",
                           env={**env, **extra_env})
            check(found.returncode == 75 and note in found.stdout, found.stdout + found.stderr)
        check(not Path(tmp, "mark.args").exists(), "a worker was started below a floor")


@case
def gemini_launch_passes_the_permissions_and_records_the_result():
    """The command `agy` gets, the brief's rules, result.md, settings.json and refusals reported on stderr."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp, 'print "Tool command(rm) was soft-denied: add a permissions.allow rule" >&2')
        found = python("gemini_worker.py", "launch", *args, "--model", "gemini-4-neon-high",
                       "--allow-command", "lean-build MyLib.Node", "--add-dir", tmp, env=env)
        check(found.returncode == 0, found.stdout + found.stderr)
        argv = Path(tmp, "mark.args").read_text().splitlines()
        check(argv[0] == "-p" and "--mode" in argv and argv[argv.index("--mode") + 1] == "accept-edits", argv)
        perms = json.loads(argv[argv.index("--settings") + 1])
        check(perms == {"permissions": {"allow": ["command(lean-build MyLib.Node)"]}}, perms)
        check("--sandbox" not in argv and argv[argv.index("--model") + 1] == "gemini-4-neon-high", argv)
        attempt = Path(tmp, "task", "attempt-1")
        brief = attempt.joinpath("brief.md").read_text()
        check("Standard rules of every attempt" in brief and "`lean-build MyLib.Node`" in brief, brief)
        check("Do not stop after a plan" in brief and f"run each command as `cd {Path(tmp).resolve()} && COMMAND`"
              in brief, brief)
        check(attempt.joinpath("result.md").read_text() == "Proved. FINAL\n", "result.md")
        settings = json.loads(attempt.joinpath("settings.json").read_text())
        check(settings["agy"]["status"] == "SUCCESS" and settings["pool_before"]["weekly"] == 50
              and settings["soft_denied"] and "soft-denied" in settings["soft_denied"][0], settings)
        check(not list(Path(tmp, "slots").glob("*.json")), "the slot was not released")


@case
def gemini_read_only_and_editing_without_a_check():
    """Read-only runs in agy's plan mode with the read-only rules; an editing attempt needs a granted check."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp)
        found = python("gemini_worker.py", "launch", *args, env=env)
        check(found.returncode == 2 and "--allow-command" in found.stdout, found.stdout)
        found = python("gemini_worker.py", "launch", *args, "--mode", "read-only", env=env)
        check(found.returncode == 0, found.stdout + found.stderr)
        argv = Path(tmp, "mark.args").read_text().splitlines()
        check(argv[argv.index("--mode") + 1] == "plan", argv)
        brief = Path(tmp, "task", "attempt-1", "brief.md").read_text()
        check("Standard rules of every read-only attempt" in brief and "available to you: none" in brief, brief)
        check("Do not stop after a plan" in brief and "run each command as" not in brief, brief)


@case
def gemini_slots_cap_parallel_attempts():
    """With --max-parallel attempts alive, nothing is launched (9); a stale slot is ignored and removed."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp)
        slots = Path(tmp, "slots")
        slots.mkdir()
        sleepers = [subprocess.Popen(["sleep", "30"]) for _ in range(2)]
        try:
            gw = module("gemini_worker")
            for p in sleepers:
                slots.joinpath(f"{p.pid}.json").write_text(json.dumps({"pid": p.pid, "started": gw.cw.start_time(p.pid)}))
            slots.joinpath("999999.json").write_text(json.dumps({"pid": 999999, "started": "gone"}))
            found = python("gemini_worker.py", "launch", *args, "--allow-command", "x", "--max-parallel", "2", env=env)
            check(found.returncode == 9 and "already running" in found.stdout, found.stdout + found.stderr)
            check(not slots.joinpath("999999.json").exists(), "a stale slot was kept")
            sleepers[0].kill(); sleepers[0].wait()
            found = python("gemini_worker.py", "launch", *args, "--allow-command", "x", "--max-parallel", "2", env=env)
            check(found.returncode == 0, "a freed slot was not reused: " + found.stdout + found.stderr)
        finally:
            for p in sleepers:
                p.kill()


@case
def gemini_wait_slot_waits_then_launches_or_exits_9():
    """With --wait-slot, a full machine is waited for: the attempt starts once a slot frees, with the wait in
    settings.json, or the launcher exits 9 when the time runs out; with every slot taken, nothing is started."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp)
        slots = Path(tmp, "slots")
        slots.mkdir()
        gw = module("gemini_worker")
        long_ = subprocess.Popen(["sleep", "60"])
        short = subprocess.Popen(["sleep", "4"])
        try:
            for p in (long_, short):
                slots.joinpath(f"{p.pid}.json").write_text(json.dumps({"pid": p.pid, "started": gw.cw.start_time(p.pid)}))
            threading.Thread(target=short.wait, daemon=True).start()  # reaped when it ends, as a launcher does
            started = time.monotonic()
            found = python("gemini_worker.py", "launch", *args, "--allow-command", "x", "--max-parallel", "2",
                           "--wait-slot", "1", env=env)
            took = time.monotonic() - started
            check(found.returncode == 0 and 3 <= took < 40 and "waiting up to 1 min" in found.stderr,
                  f"{took:.1f} s: " + found.stdout + found.stderr)
            settings = json.loads(Path(tmp, "task", "attempt-1", "settings.json").read_text())
            check(settings["slot_wait_seconds"] >= 3, settings)
            blocker = subprocess.Popen(["sleep", "60"])
            try:
                slots.joinpath(f"{blocker.pid}.json").write_text(
                    json.dumps({"pid": blocker.pid, "started": gw.cw.start_time(blocker.pid)}))
                Path(tmp, "mark.args").unlink()
                started = time.monotonic()
                found = python("gemini_worker.py", "launch", *args, "--allow-command", "x", "--max-parallel", "2",
                               "--wait-slot", "0.05", env=env)
                took = time.monotonic() - started
                check(found.returncode == 9 and "after waiting" in found.stdout and 3 <= took < 30,
                      f"{took:.1f} s: " + found.stdout + found.stderr)
                check(not Path(tmp, "mark.args").exists(), "a worker was started with every slot taken")
            finally:
                blocker.kill()
        finally:
            for p in (long_, short):
                p.kill()


@case
def token_ledger_counts_gemini_attempts():
    """A Gemini attempt's agy.usage is counted under Gemini, cache reads added to the input; one without usage
    and one without settings.json are listed as Gemini attempts, not as Codex ones."""
    tl = module("token_ledger")
    with tempfile.TemporaryDirectory() as tmp:
        flight = Path(tmp)
        for name in ("readback/attempt-1", "nousage/attempt-1", "running/attempt-1"):
            flight.joinpath(name).mkdir(parents=True)
            flight.joinpath(name, "process.json").write_text(json.dumps(
                {"launched_at": "2026-12-09T10:00:00+01:00", "command": ["/tooling/bin/agy", "-p", "<brief.md>"]}))
        flight.joinpath("readback/attempt-1/settings.json").write_text(json.dumps({
            "requested": {"model": "gemini-4-neon-high", "mode": "read-only"},
            "agy": {"status": "SUCCESS", "num_turns": 1, "usage": {
                "input_tokens": 100, "cache_read_tokens": 400, "output_tokens": 50, "thinking_tokens": 30,
                "total_tokens": 150}}}))
        flight.joinpath("nousage/attempt-1/settings.json").write_text(json.dumps({
            "requested": {"model": "gemini-4-carbon-high"}, "agy": {"status": None, "usage": None}}))
        ledger = tl.Ledger()
        tl.add_codex(ledger, flight)
        row = ledger.rows[("Gemini", "Gemini worker", "gemini-4-neon-high", "in the model id")]
        check(len(ledger.rows) == 1 and row["count"] == 1 and row["input"] == 500 and row["cached"] == 400
              and row["output"] == 50 and row["reasoning"] == 30 and "cache_write" in row["unrecorded"],
              dict(ledger.rows))
        check(sorted(ledger.missing) == ["Gemini attempt nousage/attempt-1: no usage recorded",
                                         "Gemini attempt running/attempt-1: no settings.json (still running or "
                                         "interrupted)"], ledger.missing)


@case
def token_ledger_skips_claude_worker_attempts_without_settings():
    """A Claude worker's attempt (an outcome.json with model usage, no settings.json) is not listed as a Codex
    attempt without settings.json; a Codex attempt without either still is."""
    tl = module("token_ledger")
    with tempfile.TemporaryDirectory() as tmp:
        flight = Path(tmp)
        for name in ("faces-opus/attempt-1", "codex/attempt-1"):
            flight.joinpath(name).mkdir(parents=True)
            flight.joinpath(name, "process.json").write_text(json.dumps({"launched_at": "2026-12-09T10:00:00+01:00"}))
            flight.joinpath(name, "exit-status").write_text("0")
        flight.joinpath("faces-opus/attempt-1/outcome.json").write_text(json.dumps({
            "session_id": "s1", "finished_at": "2026-12-09T11:00:00+01:00", "account": "secondary", "effort": "xhigh",
            "status": "completed", "model_usage": {"claude-opus-5-5": {"inputTokens": 1, "outputTokens": 1}}}))
        ledger = tl.Ledger()
        tl.add_codex(ledger, flight)
        check(ledger.missing == ["Codex attempt codex/attempt-1: no settings.json (finished)"], ledger.missing)


@case
def gemini_time_limit_stops_the_worker():
    """At the time limit the worker and its child are stopped, the slot released, and the launcher exits 124."""
    with tempfile.TemporaryDirectory() as tmp:
        env, args = gemini_env(tmp, 'sleep 60 &\nprint $! > "$MARK"\nwait\n')
        started = time.monotonic()
        found = python("gemini_worker.py", "launch", *args, "--allow-command", "x", "--max-minutes", "0.05",
                       "--grace", "2", env=env)
        check(found.returncode == 124 and time.monotonic() - started < 40, found.stdout + found.stderr)
        worker = json.loads(Path(tmp, "task", "attempt-1", "process.json").read_text())["pid"]
        child = int(Path(tmp, "mark").read_text())
        check(gone(worker) and gone(child), f"still running: worker {worker}, child {child}")
        check(not list(Path(tmp, "slots").glob("*.json")), "the slot was not released")
        state = python("gemini_worker.py", "status", "--task-dir", f"{tmp}/task", env=env)
        check(json.loads(state.stdout)["state"] == "finished", state.stdout)


def main():
    for name, error in RESULTS:
        print(f"{'PASS' if error is None else 'FAIL'} {name}" + ("" if error is None else f": {error}"))
    failed = sum(error is not None for _, error in RESULTS)
    print(f"{len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

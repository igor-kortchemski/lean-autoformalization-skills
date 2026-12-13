#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regression cases for `freeze_check.py` (format 5, `check-many`, `rerecord`) and `checkpoint_sweep.py`.

Needs Elan and the toolchain below (no Mathlib, no network). A Lake project, with a vendored path dependency and
the two scripts installed in `.agents/skills` as in a campaign, is written in a temporary directory, committed in a
Git repository and built; records are taken outside it. The suite checks the following cases.

1. `check-many` prints, for each record, exactly the lines `check` prints alone, in one session and with
   `--chunk 1 --jobs 2`;
2. a delaborator: imported with other records it changes nothing (format 5 reads structure, not printed text);
   placed in a record's own imports to hide a changed definition, it is caught alone and in a batch;
3. two records whose modules declare the same name are checked in separate sessions;
4. a changed definition, a renamed declaration and a module that no longer builds fail their records;
5. a theorem moved to another record's module fails its record in the batch, as alone;
6. `check-many --axioms` with a stale `--module` builds it and reports `sorryAx`;
7. frozen paths: an absolute path inside the project is stored relative, one outside is refused, and a record
   holding an absolute path fails;
8. a constant whose name holds U+2028 is checked alone and in a batch;
9. a pretty-printer attribute in a helper module is reported;
10. a format 4 record passes with a warning, even when a delaborator hides a change, while its replacement by
    `rerecord` (in a worktree at its commit) catches it; `rerecord` refuses a worktree at another commit and a
    record that does not pass at its own;
11. `rerecord --later` refuses a project whose `.lean` files hold code that changes printing;
12. `checkpoint_sweep.py`: `init` refuses a missing or empty records folder, a folder inside the project, a
    non-empty one and a library check holding a shell operator; two parts (one reversed) accept; a per-record manifest is not satisfied by batch results nor
    the library check by another command; the main checkout, an untracked or ignored `.lean` file and a changed
    copy of a record stop the run; `valid` refuses an unaccepted checkpoint, then accepts a later commit that
    touches only allowed paths and refuses one touching a Lean file (with a non-ASCII name), a note, a vendored
    README (even with `--may-change '*.md'`) or the freeze checker;
13. `rerecord --later`, in a second project with no code that changes printing: refused without
    `--later`; two records converted at a later commit in one run (`--jobs 2`), keeping the approved hole text,
    and passing there; no overwrite; an untracked `.lean` file and a commit that is not an ancestor are refused; a
    delaborator added at a later commit hides a change from the format 4 record, and `--later` refuses that
    commit while the converted record fails; once the printing code is gone, `--later` accepts again;
14. `checkpoint_sweep.py seed`: it refuses a seed sweep that is not accepted, a kept build whose commit
    is not an ancestor, a changed toolchain or lakefile, a kept worktree with an untracked file or a running
    `lean`, a worktree that has a `.lake`, a second seed and a sweep whose run has started; seeded, a sweep gives
    the verdicts of a cold one (an unchanged record passes; a changed definition, a deleted module and a record
    importing it fail), with the deleted module's `.olean` removed and an unchanged module not rebuilt, while a
    failed copy leaves nothing behind; `valid` accepts
    the merge of a checkpoint with a plan-only commit and refuses one bringing a Lean change.

    python3 validation/check_freeze_test.py [--toolchain leanprover/lean4:v4.35.0]
"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/lean-orchestrator/scripts"
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
INSTALLED = ".agents/skills/lean-orchestrator/scripts"

LAKEFILE = """name = "toy"
defaultTargets = ["Toy"]

[leanOptions]
autoImplicit = false

[[require]]
name = "dep"
path = "vendor/dep"

[[lean_lib]]
name = "Toy"
globs = ["Toy.*"]
"""

DELAB = ("open Lean Meta PrettyPrinter Delaborator SubExpr in\n"
         "@[delab app.HAdd.hAdd] def Toy.delabAdd : Delab := do\n"
         "  let e ← getExpr\n"
         "  guard (e.getAppNumArgs == 6 && e.appFn!.appArg! == e.appArg!)\n"
         "  let a := e.appArg!\n"
         "  let two ← mkNumeral (mkConst ``Nat) 2\n"
         "  let m ← mkAppM ``HMul.hMul #[two, a]\n"
         "  withTheReader SubExpr (fun s => { s with expr := m }) delab\n")

BASE = {
    "Toy.lean": "import Toy.Basic\n",
    "Toy/Basic.lean": "def Toy.double (n : Nat) : Nat := 2 * n\n\n"
                      "theorem Toy.double_eq (n : Nat) : Toy.double n = n + n := by unfold Toy.double; omega\n",
    "Toy/A.lean": "import Toy.Basic\n\ntheorem Toy.a_thm : Toy.double 2 = 4 := by decide\n",
    # A notation and an unexpander for a frozen constant.
    "Toy/B.lean": "import Toy.Basic\n\nnotation \"dbl \" n => Toy.double n\n\n"
                  "@[app_unexpander Toy.double] def Toy.unexpDouble : Lean.PrettyPrinter.Unexpander\n"
                  "  | `($_ $n) => `(dbl $n)\n  | _ => throw ()\n\n"
                  "def Toy.quad (n : Nat) : Nat := Toy.double (Toy.double n)\n\n"
                  "theorem Toy.b_thm (n : Nat) : Toy.quad n = 4 * n := by unfold Toy.quad Toy.double; omega\n",
    # A delaborator that ignores the pretty-printer options.
    "Toy/C.lean": "import Lean\nimport Toy.Basic\n\nopen Lean PrettyPrinter Delaborator in\n"
                  "@[delab app.Toy.double] def Toy.delabDouble : Delab := do\n  `(Nat.zero)\n\n"
                  "theorem Toy.c_thm : 0 = 0 := rfl\n",
    "Toy/Clash1.lean": "theorem Toy.dup : 1 = 1 := rfl\n",
    "Toy/Clash2.lean": "theorem Toy.dup : 2 = 2 := rfl\n",
    "Toy/H.lean": "import Toy.Basic\n\ntheorem Toy.h_thm : Toy.double 3 = 6 := by\n  sorry\n",
    "Toy/HC.lean": "import Toy.C\n\ntheorem Toy.hc_thm : 1 = 1 := by\n  sorry\n",
    "Toy/M.lean": "theorem Toy.m_thm : 2 + 2 = 4 := by decide\n",
    "Toy/S.lean": "def Toy.«w x» : Nat := 1\n\ntheorem Toy.s_thm : Toy.«w x» = 1 := rfl\n",
    "Toy/Énoncé.lean": "theorem Toy.enonce : True := trivial\n",
    "vendor/dep/lakefile.toml": "name = \"dep\"\n\n[[lean_lib]]\nname = \"Dep\"\n",
    "vendor/dep/lean-toolchain": "",
    "vendor/dep/Dep.lean": "def Dep.one : Nat := 1\n",
    "vendor/dep/README.md": "A vendored dependency.\n",
    "notes.md": "notes\n",
    ".gitignore": ".lake/\n",
}
PLAIN_LAKEFILE = 'name = "pl"\ndefaultTargets = ["Pl"]\n\n[[lean_lib]]\nname = "Pl"\nglobs = ["Pl.*"]\n'
PLAIN = {
    "Pl.lean": "import Pl.Basic\n",
    "Pl/Basic.lean": "def Pl.double (n : Nat) : Nat := 2 * n\n\n"
                     "theorem Pl.double_eq (n : Nat) : Pl.double n = n + n := by unfold Pl.double; omega\n",
    "Pl/A.lean": "import Pl.Basic\n\ntheorem Pl.a_thm : Pl.double 2 = 4 := by decide\n",
    "Pl/H.lean": "import Pl.Basic\n\ntheorem Pl.h_thm : Pl.double 3 = 6 := by\n  sorry\n",
    ".gitignore": ".lake/\n",
}
MODULES = ["Toy", "Toy.A", "Toy.B", "Toy.C", "Toy.Clash1", "Toy.Clash2", "Toy.H", "Toy.HC", "Toy.M", "Toy.S",
           "Toy.Énoncé"]


def run(*args, cwd=None):
    return subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, env=GIT_ENV)


def write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


def blocks(output):
    """{record path: its lines} from `check-many`'s output."""
    found, current = {}, None
    for line in output.splitlines():
        if line.startswith("== "):
            current = line[3:]
            found[current] = []
        elif line.startswith("check-many: "):
            current = None
        elif current is not None:
            found[current].append(line)
    return found


def commit(root, message):
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-q", "-m", message, cwd=root)
    return run("git", "rev-parse", "HEAD", cwd=root).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--toolchain", default="leanprover/lean4:v4.35.0")
    args = parser.parse_args()
    if shutil.which("lake") is None:
        print("lake not found: install Elan first", file=sys.stderr)
        return 2
    failures = []

    def expect(name, ok, output=""):
        print(("PASS " if ok else "FAIL ") + name, flush=True)
        if not ok:
            failures.append(name)
            print(str(output)[-3000:])

    with tempfile.TemporaryDirectory(prefix="check-freeze-test-") as temporary:
        tmp = Path(temporary)
        os.environ["GIT_CEILING_DIRECTORIES"] = str(tmp)
        GIT_ENV["GIT_CEILING_DIRECTORIES"] = str(tmp)
        root, records = tmp / "toy", tmp / "records"
        records.mkdir()
        root.mkdir()
        write(root, {"lean-toolchain": args.toolchain + "\n", "lakefile.toml": LAKEFILE, **BASE})
        write(root, {"vendor/dep/lean-toolchain": args.toolchain + "\n"})
        installed = root / INSTALLED
        installed.mkdir(parents=True)
        for script in ("freeze_check.py", "checkpoint_sweep.py"):
            shutil.copy(SCRIPTS / script, installed / script)
        checker, sweeper = installed / "freeze_check.py", installed / "checkpoint_sweep.py"
        built = run("lake", "build", *MODULES, cwd=root)
        if built.returncode != 0:
            print(built.stdout + built.stderr)
            return 2
        run("git", "init", "-q", cwd=root)
        commit(root, "base")

        def record(name, *extra):
            done = run(sys.executable, "-I", checker, "record", "--out", records / f"{name}.json", "--root", root,
                       *extra)
            if done.returncode != 0:
                raise SystemExit(f"record {name} failed:\n{done.stdout}{done.stderr}")
            return records / f"{name}.json"

        rec = {"a": record("a", "--decl", "Toy.a_thm", "--module", "Toy.A"),
               "b": record("b", "--decl", "Toy.b_thm", "--decl", "Toy.quad", "--module", "Toy.B"),
               "c": record("c", "--decl", "Toy.c_thm", "--module", "Toy.C"),
               "dup1": record("dup1", "--decl", "Toy.dup", "--module", "Toy.Clash1"),
               "dup2": record("dup2", "--decl", "Toy.dup", "--module", "Toy.Clash2"),
               "h": record("h", "--holes", "Toy/H.lean", "--decl", "Toy.h_thm", "--module", "Toy.H"),
               "hc": record("hc", "--holes", "Toy/HC.lean"),
               "s": record("s", "--decl", "Toy.s_thm", "--module", "Toy.S")}
        expect("records are format 5", all(json.loads(p.read_text())["format"] == 5 for p in rec.values()))
        write(root, {"Toy/H.lean": BASE["Toy/H.lean"].replace("  sorry", "  decide")})
        run("lake", "build", "Toy.H", cwd=root)

        def alone(path, *extra):
            done = run(sys.executable, "-I", checker, "check", path, "--root", root, *extra)
            return done.returncode, done.stdout.splitlines()

        def many(paths, *extra):
            done = run(sys.executable, "-I", checker, "check-many", *paths, "--root", root, *extra)
            return done.returncode, done.stdout + done.stderr, blocks(done.stdout)

        # 1. The same lines as `check`, record by record.
        group = [rec[k] for k in ("a", "b", "h", "dup1", "s")]
        reference = {str(p): alone(p) for p in group}
        for extra in ((), ("--chunk", "1", "--jobs", "2")):
            code, out, found = many(group, *extra)
            same = all(found.get(p) == lines for p, (_, lines) in reference.items())
            expect(f"check-many {' '.join(extra) or '(one session)'} prints check's lines for each record",
                   code == 0 and same and "5/5 records pass" in out and "checked again alone" not in out,
                   out + "\n---\n" + json.dumps(reference, indent=1))

        # 2. Delaborators.
        code, out, _ = many([rec["a"], rec["b"], rec["c"]])
        expect("a delaborator imported with other records changes nothing (no record checked again)",
               code == 0 and "3/3 records pass" in out and "checked again alone" not in out, out)
        write(root, {"Toy/Basic.lean": "import Lean\n" + BASE["Toy/Basic.lean"].replace("2 * n", "n + n").replace(
                     "by unfold Toy.double; omega", "rfl") + "\n" + DELAB})
        run("lake", "build", "Toy.A", cwd=root)
        code, lines = alone(rec["a"])
        expect("format 5 catches a change hidden by a delaborator in the record's own imports",
               code == 1 and any("CHANGED (Toy.double :=)" in line for line in lines), "\n".join(lines))
        code, out, _ = many([rec["a"], rec["c"]], "--no-confirm")
        expect("... in a batch too", code == 1 and "1/2 records pass" in out, out)
        write(root, {"Toy/Basic.lean": BASE["Toy/Basic.lean"]})
        run("lake", "build", *MODULES, cwd=root)

        # 3. Two modules that cannot be imported together: the session is split.
        code, out, _ = many([rec["dup1"], rec["dup2"], rec["a"]])
        expect("records whose modules clash are checked in separate sessions and pass",
               code == 0 and "3/3 records pass" in out and "checked again alone" not in out, out)

        # 4. A changed definition, a renamed declaration, a module that no longer builds.
        write(root, {"Toy/Basic.lean": BASE["Toy/Basic.lean"].replace("2 * n", "n + n").replace(
                     "by unfold Toy.double; omega", "rfl"),
                     "Toy/Clash2.lean": "theorem Toy.dup : 2 = 2 := (\n",
                     "Toy/Clash1.lean": "theorem Toy.dup_renamed : 1 = 1 := rfl\n"})
        every = [rec[k] for k in ("a", "b", "h", "dup1", "dup2", "c")]
        code, out, found = many(every, "--no-confirm")
        verdicts = {p: (lines[-1] if lines else None) for p, lines in found.items()}
        wanted = {str(rec[k]): "FAIL" for k in ("a", "b", "h", "dup1", "dup2")} | {str(rec["c"]): "PASS"}
        expect("a changed definition, a renamed declaration and a broken module fail their records only",
               code == 1 and verdicts == wanted, out)
        code, out, found = many(every)
        expect("... and the same verdicts after the check of each failing record alone",
               code == 1 and {p: lines[-1] for p, lines in found.items()} == wanted, out)
        write(root, {k: BASE[k] for k in ("Toy/Basic.lean", "Toy/Clash1.lean", "Toy/Clash2.lean")})
        run("lake", "build", *MODULES, cwd=root)

        # 5. A theorem moved to another record's module.
        write(root, {"Toy/A.lean": "import Toy.Basic\n",
                     "Toy/B.lean": BASE["Toy/B.lean"] + "\ntheorem Toy.a_thm : Toy.double 2 = 4 := by decide\n"})
        run("lake", "build", "Toy.A", "Toy.B", cwd=root)
        code, lines = alone(rec["a"])
        code2, out, found = many([rec["a"], rec["b"]], "--no-confirm")
        expect("a theorem moved to another record's module fails alone and in the batch",
               code == 1 and code2 == 1 and found[str(rec["a"])][-1] == "FAIL"
               and found[str(rec["b"])][-1] == "PASS", out)
        write(root, {k: BASE[k] for k in ("Toy/A.lean", "Toy/B.lean")})
        run("lake", "build", "Toy.A", "Toy.B", cwd=root)

        # 6. `--axioms` with a stale `--module`.
        write(root, {"Toy/M.lean": BASE["Toy/M.lean"].replace("by decide", "by sorry")})
        code, out, _ = many([rec["a"]], "--axioms", "Toy.m_thm", "--module", "Toy.M")
        expect("check-many --axioms builds the --module modules and reports sorryAx",
               code == 1 and "FORBIDDEN AXIOM (sorryAx)" in out, out)
        write(root, {"Toy/M.lean": BASE["Toy/M.lean"]})
        run("lake", "build", "Toy.M", cwd=root)

        # 7. Frozen paths.
        done = run(sys.executable, "-I", checker, "record", "--out", records / "abs.json", "--root", root,
                   "--file", root / "Toy/A.lean")
        stored = json.loads((records / "abs.json").read_text())["files"][0]["path"] if done.returncode == 0 else None
        expect("an absolute path inside the project is stored relative", stored == "Toy/A.lean", done.stderr)
        outside = tmp / "outside.lean"
        outside.write_text("theorem x : True := trivial\n")
        done = run(sys.executable, "-I", checker, "record", "--out", records / "out.json", "--root", root,
                   "--file", outside)
        expect("a path outside the project is refused", done.returncode == 2 and "outside" in done.stderr,
               done.stdout + done.stderr)
        forged = json.loads((records / "abs.json").read_text())
        forged["files"][0]["path"] = str(root / "Toy/A.lean")
        (records / "forged.json").write_text(json.dumps(forged))
        code, lines = alone(records / "forged.json")
        expect("a record holding an absolute path fails", code == 1 and any("ABSOLUTE PATH" in l for l in lines),
               "\n".join(lines))
        (records / "abs.json").unlink()
        (records / "forged.json").unlink()

        # 8. A name with U+2028.
        code, out, _ = many([rec["s"], rec["a"]])
        expect("a constant whose name holds U+2028 is checked in a batch", code == 0 and "2/2 records pass" in out,
               out)

        # 9. A pretty-printer attribute in a helper module.
        code, lines = alone(rec["hc"])
        expect("a pretty-printer attribute in a helper module is reported",
               any("pretty-printer attribute" in l and "Toy/C.lean" in l for l in lines), "\n".join(lines))

        # 10. Format 4 records and `rerecord`.
        spec = importlib.util.spec_from_file_location("fc", checker)
        fc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fc)
        old = json.loads(rec["a"].read_text())
        found4, oleans4 = fc.probe_output(root, old["types"]["modules"], old["types"]["decls"], "lake")
        old["format"] = 4
        old["types"] = {"modules": old["types"]["modules"], "decls": old["types"]["decls"],
                        "printed_characters": sum(len(t) for t in found4.values()),
                        "sha256": {k: fc.sha(t.encode()) for k, t in found4.items()},
                        "dependency_oleans": fc.olean_digests(root, oleans4)}
        old4 = records / "a4.json"
        old4.write_text(json.dumps(old, indent=1) + "\n")
        code, lines = alone(old4)
        expect("a format 4 record passes, with a warning", code == 0 and any("format 4 record" in l for l in lines),
               "\n".join(lines))
        code, out, found = many([old4, rec["b"]])
        expect("check-many checks a format 4 record alone", code == 0 and found[str(old4)] == lines, out)
        worktree = tmp / "wt-rerecord"
        run("git", "worktree", "add", "--detach", worktree, old["commit"], cwd=root)
        shutil.copytree(root / ".lake", worktree / ".lake", symlinks=True)
        new5 = tmp / "a5.json"
        done = run(sys.executable, "-I", checker, "rerecord", old4, "--root", worktree, "--out", new5)
        made = json.loads(new5.read_text()) if done.returncode == 0 else {}
        expect("rerecord writes format 5 in a worktree at the record's commit",
               done.returncode == 0 and made.get("format") == 5 and made.get("replaces", {}).get("format") == 4,
               done.stdout + done.stderr)
        write(root, {"Toy/Basic.lean": "import Lean\n" + BASE["Toy/Basic.lean"].replace("2 * n", "n + n").replace(
                     "by unfold Toy.double; omega", "rfl") + "\n" + DELAB})
        run("lake", "build", "Toy.A", cwd=root)
        code4, lines4 = alone(old4)
        code5, lines5 = alone(new5)
        expect("a delaborator hides a change from the format 4 record but not from its replacement",
               code4 == 0 and code5 == 1, "\n".join(lines4 + ["---"] + lines5))
        write(root, {"Toy/Basic.lean": BASE["Toy/Basic.lean"]})
        run("lake", "build", *MODULES, cwd=root)
        done = run(sys.executable, "-I", checker, "rerecord", old4, "--root", root, "--out", tmp / "x.json")
        expect("rerecord refuses the main checkout at another commit... (here the same commit, but with changes)",
               done.returncode == 2, done.stdout + done.stderr)
        stale = json.loads(old4.read_text())
        stale["types"]["sha256"] = {k: "0" * 64 for k in stale["types"]["sha256"]}
        (records / "stale4.json").write_text(json.dumps(stale))
        done = run(sys.executable, "-I", checker, "rerecord", records / "stale4.json", "--root", worktree,
                   "--out", tmp / "y.json")
        expect("rerecord refuses a record that does not pass at its own commit", done.returncode == 1,
               done.stdout + done.stderr)
        run("git", "worktree", "remove", "--force", worktree, cwd=root)
        (records / "stale4.json").unlink()

        # 11. `rerecord --later` in a project with a delaborator and an unexpander (Toy/B.lean, Toy/C.lean).
        commit_c = commit(root, "filled hole")
        done = run(sys.executable, "-I", checker, "rerecord", old4, "--root", root, "--out", tmp / "p.json",
                   "--later")
        expect("rerecord --later refuses a project whose .lean files hold code that changes printing",
               done.returncode == 2 and "change how Lean prints" in done.stderr and not (tmp / "p.json").exists(),
               done.stdout + done.stderr)
        old4.unlink()

        # 12. The checkpoint sweep.
        active = tmp / "active"
        active.mkdir()
        for k in ("a", "b", "h", "dup1"):
            shutil.copy(rec[k], active / rec[k].name)

        def sweep(*extra, cwd=root):
            done = run(sys.executable, "-I", sweeper, *extra, cwd=cwd)
            return done.returncode, done.stdout + done.stderr

        code, out = sweep("init", "--out", tmp / "s0", "--root", root, "--commit", commit_c, "--records",
                          tmp / "nowhere")
        code2, out2 = sweep("init", "--out", tmp / "s0", "--root", root, "--commit", commit_c, "--records",
                            tmp / "s0-empty-records" if (tmp / "s0-empty-records").mkdir() is None else tmp)
        code3, out3 = sweep("init", "--out", root / "sweep-inside", "--root", root, "--commit", commit_c,
                            "--records", active)
        expect("init refuses a missing or empty records folder, and a folder inside the project",
               code == 2 and code2 == 2 and code3 == 2, out + out2 + out3)
        code, out = sweep("init", "--out", tmp / "s0-shell", "--root", root, "--commit", commit_c, "--records",
                          active, "--library-check", "lake build Toy && lake build Toy")
        expect("init refuses a library check with a shell operator",
               code == 2 and "without a shell" in out and not (tmp / "s0-shell" / "manifest.json").exists(), out)
        sweep_dir = tmp / "sweep"
        code, out = sweep("init", "--out", sweep_dir, "--root", root, "--commit", commit_c, "--records", active,
                          "--library-check", "lake build Toy")
        manifest = json.loads((sweep_dir / "manifest.json").read_text()) if code == 0 else {}
        expect("init writes the manifest and copies the records",
               code == 0 and manifest.get("mode") == "batch" and len(manifest.get("entries", {})) == 4
               and len(list((sweep_dir / "records").glob("*.json"))) == 4
               and manifest.get("checker_path") == f"{INSTALLED}/freeze_check.py", out)
        code, out = sweep("init", "--out", sweep_dir, "--root", root, "--commit", commit_c, "--records", active)
        expect("init refuses a folder that is not empty", code == 2, out)
        code, out = sweep("run", "--out", sweep_dir, "--worktree", root)
        expect("run refuses the main checkout", code == 2 and "main checkout" in out, out)
        worktree = tmp / "wt"
        run("git", "worktree", "add", "--detach", worktree, commit_c, cwd=root)
        shutil.copytree(root / ".lake", worktree / ".lake", symlinks=True)
        (worktree / "Toy/Untracked.lean").write_text("theorem t : True := trivial\n")
        code, out = sweep("run", "--out", sweep_dir, "--worktree", worktree)
        expect("run refuses an untracked Lean file in the worktree", code == 2 and "Untracked.lean" in out, out)
        (worktree / "Toy/Untracked.lean").unlink()
        code, out = sweep("valid", "--out", sweep_dir, "--root", root)
        expect("valid refuses a checkpoint that is not accepted", code == 1 and "not accepted" in out, out)
        code1, out1 = sweep("run", "--out", sweep_dir, "--worktree", worktree, "--part", "0/2", "--batch", "1")
        code2, out2 = sweep("run", "--out", sweep_dir, "--worktree", worktree, "--part", "1/2", "--reverse")
        code3, out3 = sweep("status", "--out", sweep_dir)
        expect("two parts, one reversed, then status accepts with the library check",
               code1 == 0 and code2 == 0 and code3 == 0 and "4/4 records pass" in out3
               and "library check passed" in out3, out1 + out2 + out3)
        code, out = sweep("run", "--out", sweep_dir, "--worktree", worktree)
        expect("a run after acceptance checks nothing again", code == 0 and out.startswith("0 to check"), out)

        # Mode and library-command binding.
        per = tmp / "sweep-per"
        sweep("init", "--out", per, "--root", root, "--commit", commit_c, "--records", active, "--per-record",
              "--library-check", "lake build Toy")
        per_digest = __import__("hashlib").sha256((per / "manifest.json").read_bytes()).hexdigest()
        per_manifest = json.loads((per / "manifest.json").read_text())
        forged = [{"manifest_sha256": per_digest, "commit": commit_c, "checker_sha256": per_manifest["checker_sha256"],
                   "name": n, "record_sha256": h, "mode": "check-many", "exit": 0}
                  for n, h in per_manifest["entries"].items()]
        forged.append({"manifest_sha256": per_digest, "commit": commit_c,
                       "checker_sha256": per_manifest["checker_sha256"], "name": "__library_check__",
                       "command": "true", "exit": 0})
        (per / "results-forged.jsonl").write_text("".join(json.dumps(f) + "\n" for f in forged))
        code, out = sweep("status", "--out", per)
        expect("batch results do not satisfy a per-record manifest, nor another library command",
               code == 1 and "0/4 records pass" in out and "library check NOT passed" in out, out)
        code, out = sweep("run", "--out", per, "--worktree", worktree)
        code2, out2 = sweep("status", "--out", per)
        expect("the per-record run then checks every record and accepts", code == 0 and "4 to check" in out
               and code2 == 0, out + out2)

        # The sweep reads its own copy of the records.
        changed = json.loads((sweep_dir / "records" / rec["a"].name).read_text())
        changed["recorded_at"] = "changed"
        other = tmp / "sweep2"
        sweep("init", "--out", other, "--root", root, "--commit", commit_c, "--records", active)
        (other / "records" / rec["a"].name).write_text(json.dumps(changed))
        code, out = sweep("run", "--out", other, "--worktree", worktree)
        expect("a changed copy of a record stops the run", code == 2 and "differs" in out, out)

        # Evidence at later commits.
        write(root, {f"{INSTALLED}/../SKILL.md": "a skill update\n"})
        commit(root, "skills")
        code, out = sweep("valid", "--out", sweep_dir, "--root", root)
        expect("valid at a later commit that changes only allowed paths", code == 0, out)
        for path, text, why in (("Toy/Énoncé.lean", "theorem Toy.enonce : True := by trivial\n", "Toy/"),
                                ("notes.md", "more notes\n", "notes.md"),
                                ("vendor/dep/README.md", "changed\n", "path dependency"),
                                (f"{INSTALLED}/freeze_check.py", checker.read_text() + "\n# edited\n",
                                 "freeze checker")):
            write(root, {path: text})
            head = commit(root, f"change {path}")
            code, out = sweep("valid", "--out", sweep_dir, "--root", root, "--commit", head)
            expect(f"not valid after a change of {path}", code == 1 and why in out, out)
            run("git", "reset", "-q", "--hard", "HEAD~1", cwd=root)
        relaxed = tmp / "sweep-md"
        sweep("init", "--out", relaxed, "--root", root, "--commit", commit_c, "--records", active,
              "--may-change", "*.md", "--may-change", ".agents/*")
        sweep("run", "--out", relaxed, "--worktree", worktree)
        write(root, {"vendor/dep/README.md": "changed\n"})
        head = commit(root, "vendored README")
        code, out = sweep("valid", "--out", relaxed, "--root", root, "--commit", head)
        expect("a vendored README stays a build input even with --may-change '*.md'",
               code == 1 and "path dependency" in out, out)
        run("git", "worktree", "remove", "--force", worktree, cwd=root)

        # 13. `rerecord --later` in a project with no code that changes printing.
        plain = tmp / "plain"
        plain.mkdir()
        write(plain, {"lean-toolchain": args.toolchain + "\n", "lakefile.toml": PLAIN_LAKEFILE, **PLAIN})
        built = run("lake", "build", "Pl.A", "Pl.H", cwd=plain)
        if built.returncode != 0:
            print(built.stdout + built.stderr)
            return 2
        run("git", "init", "-q", cwd=plain)
        first = commit(plain, "approved")

        def format4(name, *extra):
            """A format 5 record of the plain project, converted to the legacy format 4 representation."""
            done = run(sys.executable, "-I", checker, "record", "--out", records / f"{name}.json", "--root", plain,
                       *extra)
            if done.returncode != 0:
                raise SystemExit(f"record {name} failed:\n{done.stdout}{done.stderr}")
            data = json.loads((records / f"{name}.json").read_text())
            found, oleans = fc.probe_output(plain, data["types"]["modules"], data["types"]["decls"], "lake")
            data["format"] = 4
            data["types"] = {"modules": data["types"]["modules"], "decls": data["types"]["decls"],
                             "printed_characters": sum(len(t) for t in found.values()),
                             "sha256": {k: fc.sha(t.encode()) for k, t in found.items()},
                             "dependency_oleans": fc.olean_digests(plain, oleans)}
            (records / f"{name}.json").unlink()
            (records / f"{name}4.json").write_text(json.dumps(data, indent=1) + "\n")
            return records / f"{name}4.json"
        pa4 = format4("pa", "--decl", "Pl.a_thm", "--module", "Pl.A")
        ph4 = format4("ph", "--holes", "Pl/H.lean", "--decl", "Pl.h_thm", "--module", "Pl.H")
        write(plain, {"Pl/H.lean": PLAIN["Pl/H.lean"].replace("  sorry", "  decide"),
                      "Pl/N.lean": "theorem Pl.n_thm : True := trivial\n"})
        run("lake", "build", "Pl.A", "Pl.H", "Pl.N", cwd=plain)
        later = commit(plain, "hole filled, new module")

        def rerecord(*extra):
            done = run(sys.executable, "-I", checker, "rerecord", *extra)
            return done.returncode, done.stdout + done.stderr

        code, out = rerecord(pa4, "--root", plain, "--out", tmp / "pa5.json")
        expect("rerecord without --later refuses a later commit", code == 2 and "--later" in out, out)
        converted = tmp / "converted"
        code, out = rerecord(pa4, ph4, "--root", plain, "--out", converted, "--later", "--jobs", "2")
        made = {p.name: json.loads(p.read_text()) for p in converted.glob("*.json")} if code == 0 else {}
        replaced = all(m["format"] == 5 and m["commit"] == later and m["replaces"]["commit"] == first
                       and m["replaces"]["at"] == "a later commit" for m in made.values())
        checks = [run(sys.executable, "-I", checker, "check", converted / n, "--root", plain).returncode
                  for n in made]
        expect("rerecord --later replaces two records at a later commit, keeping the approved hole text",
               code == 0 and set(made) == {pa4.name, ph4.name} and replaced and checks == [0, 0]
               and "  sorry" in made[ph4.name]["holes"][0]["text"] and "2/2 records replaced" in out, out)
        code, out = rerecord(pa4, ph4, "--root", plain, "--out", converted, "--later")
        expect("rerecord never overwrites a record", code == 2 and "never overwritten" in out, out)
        (plain / "Pl/Stray.lean").write_text("theorem Pl.stray : True := trivial\n")
        code, out = rerecord(pa4, "--root", plain, "--out", tmp / "stray.json", "--later")
        expect("rerecord refuses an untracked .lean file in the worktree", code == 2 and "Stray.lean" in out, out)
        (plain / "Pl/Stray.lean").unlink()
        side = run("git", "commit-tree", f"{first}^{{tree}}", "-p", first, "-m", "side", cwd=plain).stdout.strip()
        forged = json.loads(pa4.read_text())
        forged["commit"] = side
        (records / "side4.json").write_text(json.dumps(forged))
        code, out = rerecord(records / "side4.json", "--root", plain, "--out", tmp / "side.json", "--later")
        expect("rerecord --later refuses a record whose commit is not an ancestor", code == 2 and "ancestor" in out,
               out)
        write(plain, {"Pl/Basic.lean": "import Lean\n" + PLAIN["Pl/Basic.lean"].replace("2 * n", "n + n").replace(
                      "by unfold Pl.double; omega", "rfl") + "\n" + DELAB.replace("Toy.", "Pl.")})
        run("lake", "build", "Pl.A", "Pl.H", "Pl.N", cwd=plain)
        commit(plain, "a delaborator hides a changed definition")
        code4 = run(sys.executable, "-I", checker, "check", pa4, "--root", plain).returncode
        code, out = rerecord(pa4, "--root", plain, "--out", tmp / "hidden.json", "--later")
        code5 = run(sys.executable, "-I", checker, "check", converted / pa4.name, "--root", plain).returncode
        expect("a delaborator at a later commit: format 4 passes, --later refuses, the converted record fails",
               code4 == 0 and code == 2 and "change how Lean prints" in out and code5 == 1,
               f"format 4 exit {code4}, converted exit {code5}\n{out}")
        write(plain, {"Pl/Basic.lean": PLAIN["Pl/Basic.lean"]})
        run("lake", "build", "Pl.A", "Pl.H", "Pl.N", cwd=plain)
        commit(plain, "printing code removed")
        code, out = rerecord(pa4, "--root", plain, "--out", tmp / "after.json", "--later")
        expect("once no commit at either end holds printing code, --later accepts again", code == 0, out)

        # 14. Seeding a sweep's build from an accepted checkpoint's.
        write(plain, {"Pl/G.lean": "theorem Pl.g_thm : True := trivial\n",
                      "Pl/U.lean": "import Pl.G\n\ntheorem Pl.u_thm : True := Pl.g_thm\n"})
        run("lake", "build", "Pl.A", "Pl.N", "Pl.U", cwd=plain)
        s0 = commit(plain, "seed base")
        seed_records = tmp / "seed-records"
        seed_records.mkdir()
        for name, decl, module in (("sa", "Pl.a_thm", "Pl.A"), ("sn", "Pl.n_thm", "Pl.N"),
                                   ("su", "Pl.u_thm", "Pl.U"), ("sg", "Pl.g_thm", "Pl.G"),
                                   ("sd", "Pl.double", "Pl.Basic")):
            done = run(sys.executable, "-I", checker, "record", "--out", seed_records / f"{name}.json", "--root",
                       plain, "--decl", decl, "--module", module)
            if done.returncode != 0:
                raise SystemExit(f"record {name} failed:\n{done.stdout}{done.stderr}")

        def fresh(name, at):
            run("git", "worktree", "add", "--detach", tmp / name, at, cwd=plain)
            return tmp / name

        def new_sweep(name, at, *extra):
            code, out = sweep("init", "--out", tmp / name, "--root", plain, "--commit", at, "--records",
                              seed_records, *extra)
            if code != 0:
                raise SystemExit(f"init {name} failed:\n{out}")
            return tmp / name

        def seed(folder, wt, source_sweep=None):
            return sweep("seed", "--out", folder, "--worktree", wt, "--from", kept, "--from-sweep",
                         source_sweep or sweep0)

        def verdicts(folder):
            found = {}
            for path in folder.glob("results-*.jsonl"):
                for line in path.read_text().splitlines():
                    entry = json.loads(line)
                    found[entry["name"]] = entry["exit"]
            return found

        kept = fresh("kept", s0)
        sweep0 = new_sweep("seed-sweep0", s0, "--may-change", "plan/*")
        code, out = sweep("run", "--out", sweep0, "--worktree", kept)
        code2, out2 = sweep("status", "--out", sweep0)
        expect("a cold sweep at the seed's commit is accepted", code == 0 and code2 == 0, out + out2)
        write(plain, {"Pl/Basic.lean": PLAIN["Pl/Basic.lean"].replace("2 * n", "n + n").replace(
                      "by unfold Pl.double; omega", "rfl")})
        (plain / "Pl/G.lean").unlink()
        c1 = commit(plain, "candidate: a changed definition, a deleted module")
        landing, swc = fresh("landing", c1), new_sweep("seed-c1", c1)
        code, out = seed(swc, landing, new_sweep("seed-unaccepted", s0))
        expect("seed refuses a sweep that is not accepted", code == 2 and "not accepted" in out, out)
        old_wt, old_sweep = fresh("landing-old", first), new_sweep("seed-old", first)
        code, out = seed(old_sweep, old_wt)
        expect("seed refuses a kept build whose commit is not an ancestor", code == 2 and "ancestor" in out, out)
        for path, text in (("lean-toolchain", args.toolchain + "\n\n"), ("lakefile.toml", PLAIN_LAKEFILE + "# x\n")):
            write(plain, {path: text})
            head = commit(plain, f"change {path}")
            code, out = seed(new_sweep(f"seed-{path}", head), fresh(f"landing-{path}", head))
            expect(f"seed refuses a changed {path}", code == 2 and "build configuration" in out and path in out, out)
            run("git", "worktree", "remove", "--force", tmp / f"landing-{path}", cwd=plain)
            run("git", "reset", "-q", "--hard", "HEAD~1", cwd=plain)
        (kept / "Pl/Stray.lean").write_text("theorem Pl.stray : True := trivial\n")
        code, out = seed(swc, landing)
        expect("seed refuses a kept worktree with an untracked file", code == 2 and "Stray.lean" in out, out)
        (kept / "Pl/Stray.lean").unlink()
        fake = tmp / "bin" / "lean"
        fake.parent.mkdir()
        if sys.platform == "darwin":
            shutil.copy("/bin/sleep", fake)
            busy = subprocess.Popen([str(fake), "60"], cwd=kept)
        else:  # Ubuntu's coreutils is one multi-call binary, which refuses to run under the name `lean`;
            # a script waiting on its input runs as `lean` for lsof, with no child process
            fake.write_text("#!/bin/sh\nread line\n")
            fake.chmod(0o755)
            busy = subprocess.Popen([str(fake)], stdin=subprocess.PIPE, cwd=kept)
        try:
            code, out = seed(swc, landing)
        finally:
            busy.kill()
            busy.wait()
        expect("seed refuses while a lean process works in the kept worktree",
               code == 2 and "Lake or Lean is running" in out, out)
        (landing / ".lake").mkdir()
        code, out = seed(swc, landing)
        expect("seed refuses a worktree that has a .lake", code == 2 and ".lake exists" in out, out)
        (landing / ".lake").rmdir()
        locked = kept / ".lake/build/lib/lean/Pl/N.ilean"
        locked.chmod(0)
        try:
            code, out = seed(swc, landing)
        finally:
            locked.chmod(0o644)
        expect("a seed whose copy fails leaves no .lake and no temporary folder, and no seed.json",
               code == 2 and not (landing / ".lake").exists() and not (landing / ".lake-seed-tmp").exists()
               and not (swc / "seed.json").exists(), out)
        code, out = seed(swc, landing)
        info = json.loads((swc / "seed.json").read_text()) if code == 0 else {}
        stale = landing / ".lake/build/lib/lean/Pl/G.olean"
        expect("seed clones the kept build and removes the deleted module's files",
               code == 0 and info.get("seed_commit") == s0 and info.get("stale_modules") == ["Pl/G"]
               and not stale.exists() and (kept / ".lake/build/lib/lean/Pl/G.olean").exists()
               and (landing / ".lake/build/lib/lean/Pl/N.olean").exists(), out)
        code, out = seed(swc, fresh("landing-again", c1))
        expect("seed refuses a second seed", code == 2 and "already seeded" in out, out)
        started = new_sweep("seed-started", c1)
        (started / "results-elsewhere.jsonl").write_text("")
        code, out = seed(started, fresh("landing-started", c1))
        expect("seed refuses a sweep whose run has started", code == 2 and "has started" in out, out)
        n_olean = landing / ".lake/build/lib/lean/Pl/N.olean"
        before = n_olean.stat().st_mtime_ns
        code, out = sweep("run", "--out", swc, "--worktree", landing)
        cold_sweep, cold_wt = new_sweep("seed-c1-cold", c1), fresh("landing-cold", c1)
        code2, out2 = sweep("run", "--out", cold_sweep, "--worktree", cold_wt)
        seeded, cold = verdicts(swc), verdicts(cold_sweep)
        expect("a seeded sweep gives the cold sweep's verdicts (unchanged passes; changed, deleted, deleted import "
               "fail)",
               seeded == cold and seeded.get("sn") == 0 and seeded.get("sd") == 1 and seeded.get("su") == 1
               and seeded.get("sg") == 1
               and code == 1 and code2 == 1, f"seeded {seeded}, cold {cold}\n{out}\n{out2}")
        expect("the seeded build reuses an unchanged module", n_olean.stat().st_mtime_ns == before,
               f"{before} -> {n_olean.stat().st_mtime_ns}")
        code, out = sweep("status", "--out", swc)
        expect("status names the seed", "seeded from the build at " + s0[:12] in out, out)

        def tree_commit(base, files, *parents):
            """A commit with BASE's tree and FILES, made without touching the checkout."""
            env = {**GIT_ENV, "GIT_INDEX_FILE": str(tmp / "plumbing-index")}
            git = lambda *a, text=None: subprocess.run(["git", *a], cwd=plain, env=env, input=text, text=True,
                                                       capture_output=True, check=True).stdout.strip()
            git("read-tree", base)
            for path, text in files.items():
                git("update-index", "--add", "--cacheinfo",
                    f"100644,{git('hash-object', '-w', '--stdin', text=text)},{path}")
            return git("commit-tree", git("write-tree"), *[x for p in parents for x in ("-p", p)], "-m", "plumbing")

        p0 = run("git", "rev-parse", f"{s0}^", cwd=plain).stdout.strip()
        plan = {"plan/notes.md": "plan\n"}
        merged = tree_commit(s0, plan, s0, tree_commit(p0, plan, p0))
        lean = {"Pl/N.lean": "theorem Pl.n_thm : True := by trivial\n"}
        merged2 = tree_commit(s0, lean, s0, tree_commit(p0, lean, p0))
        code, out = sweep("valid", "--out", sweep0, "--root", plain, "--commit", merged)
        code2, out2 = sweep("valid", "--out", sweep0, "--root", plain, "--commit", merged2)
        expect("valid accepts a checkpoint merged with a plan-only commit, not with a Lean change",
               code == 0 and code2 == 1 and "Pl/N.lean" in out2, out + out2)

    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

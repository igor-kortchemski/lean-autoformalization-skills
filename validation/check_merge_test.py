#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regression cases for lean-orchestrator's `merge_check.py` on throwaway Lake projects.

Needs Elan and the toolchain below (no Mathlib, no network). A base project is written in a
temporary directory, committed in a Git repository and built; each case copies it, makes a
worker's uncommitted changes (built or not) and runs the check:

1. a clean change passes, with a `scratch/` file excluded by default, and `--build` passes; with `--strict`, a
   warning fails the changed module and `--build` (`lake build --wfail`), a new module without warnings and a
   `--consumer` pass, and `--lean-option linter.missingDocs=true` fails an undocumented definition, which
   passes once documented;
2. an added `#print axioms`, `sorry`, `axiom` and `native_decide` are reported at their lines,
   while the `sorry` already in the base version is not; `--json` gives the same findings; an added
   pretty-printer attribute is reported, and so is an added `import all`, except in the files an
   `--allow-import-all` glob names;
3. a `sorry` or `#print` in a comment or a string is not reported;
4. `set_option maxHeartbeats N in` passes, and without `in` fails;
5. a name declared in a changed module and in another module, both built, is reported (a module of
   the module system among them), and so is a theorem written twice with the same statement;
   `private` helpers with the same short name, and the equation lemma `f.eq_1` that two modules
   generate for the same imported `f`, are not, nor is a name restated in the Challenge module that
   `comparator.json` names (reported without that file);
6. a changed module not built, or built before its last change, makes the check incomplete (2);
   a failed `--build` is a finding (1) even then;
7. outside a Git repository, or with an unknown base, the check cannot run (2).

    python3 validation/check_merge_test.py [--toolchain leanprover/lean4:v4.35.0]
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SCRIPT = Path(__file__).resolve().parents[1] / "skills/lean-orchestrator/scripts/merge_check.py"
# Git without the user's configuration, so signing, hooks or excludes set there change nothing.
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

LAKEFILE = """name = "toy"
defaultTargets = ["Toy"]

[[lean_lib]]
name = "Toy"
globs = ["Toy.*"]
"""

BASE = {
    ".gitignore": ".lake\n",
    "Toy.lean": "import Toy.Basic\n",
    "Toy/Basic.lean": ("def f (n : Nat) : Nat := n + 1\n"
                       "theorem shared : 1 + 1 = 2 := rfl\n"
                       "theorem sameStatement : True := trivial\n"
                       "private theorem helper : 1 = 1 := rfl\n"
                       "def modName : Nat := 2\n"
                       "theorem hiddenThm : 1 = 1 := rfl\n"),
    "Toy/Holes.lean": "theorem hole1 : 1 = 1 := sorry\n",
    "Toy/UseF.lean": "import Toy.Basic\ntheorem useF : f 0 = 1 := by simp [f]\n",
}


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=GIT_ENV,
                          stdin=subprocess.DEVNULL, timeout=900)


def write(root: Path, files: dict[str, str], append: bool = False) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a" if append else "w", encoding="utf-8") as f:
            f.write(text)


def check(root: Path, *args: str) -> tuple[int, str]:
    done = run(sys.executable, "-I", str(SCRIPT), "--root", str(root), *args)
    return done.returncode, done.stdout + done.stderr


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--toolchain", default="leanprover/lean4:v4.35.0")
    args = parser.parse_args()
    if shutil.which("lake") is None:
        print("lake not found: install Elan first", file=sys.stderr)
        return 2
    failures = []

    def expect(name: str, ok: bool, output: str) -> None:
        print(("PASS " if ok else "FAIL ") + name, flush=True)
        if not ok:
            failures.append(name)
            print(output[-3000:])

    with tempfile.TemporaryDirectory(prefix="check-merge-test-") as temporary:
        # Git looks for a repository no higher than the temporary directory.
        GIT_ENV["GIT_CEILING_DIRECTORIES"] = temporary
        base = Path(temporary) / "base"
        write(base, {"lean-toolchain": args.toolchain + "\n", "lakefile.toml": LAKEFILE, **BASE})
        built = run("lake", "build", cwd=base)
        if built.returncode != 0:
            print(built.stdout + built.stderr)
            print("the base project does not build", file=sys.stderr)
            return 2
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"]):
            done = run("git", *command, cwd=base)
            if done.returncode != 0:
                print(done.stderr, file=sys.stderr)
                return 2

        def worker(case: str, files: dict[str, str], build: bool = True, append: bool = True) -> Path:
            """A copy of the base project with the worker's uncommitted changes, built or not."""
            root = Path(temporary) / case
            shutil.copytree(base, root, symlinks=True)
            write(root, files, append)
            if build:
                done = run("lake", "build", cwd=root)
                if done.returncode != 0:
                    raise SystemExit(f"case {case}: the worker's change does not build\n{done.stdout}")
            return root

        root = worker("clean", {"Toy/Basic.lean": "theorem added : 2 + 2 = 4 := rfl\n",
                                "scratch/Try.lean": "#eval 1\ntheorem t : 1 = 2 := sorry\n"})
        code, out = check(root)
        expect("a clean change passes, with scratch/ excluded",
               code == 0 and "PASS" in out and "excluded: scratch/Try.lean" in out, out)
        code, out = check(root, "--build", "Toy")
        expect("--build of a clean change passes", code == 0 and "build Toy: OK" in out, out)

        # Strict compilation: what the library check rejects, caught before the merge.
        root = worker("strict", {"Toy/Basic.lean": "def unusedArg (n : Nat) : Nat := 0\n"})
        code, out = check(root, "--build", "Toy")
        expect("a warning passes the ordinary check", code == 0, out)
        code, out = check(root, "--strict", "--build", "Toy")
        expect("--strict fails on a warning, in the module and in --build",
               code == 1 and "strict Toy.Basic (lake build --wfail): FAILED" in out
               and "build Toy: FAILED" in out, out)
        root = worker("strict-docs", {"Toy/New.lean": "def undocumented : Nat := 1\n"}, append=False)
        code, out = check(root, "--strict", "--consumer", "Toy.UseF")
        expect("--strict passes a new module without warnings, and its consumer",
               code == 0 and "strict compilation of the changed modules and 1 consumer(s): OK" in out, out)
        code, out = check(root, "--lean-option", "linter.missingDocs=true")
        expect("--lean-option compiles with the library check's options: a missing docstring fails",
               code == 1 and "strict Toy.New (lake env lean -DwarningAsError=true -Dlinter.missingDocs=true)"
               in out, out)
        write(root, {"Toy/New.lean": "/-- One. -/\ndef undocumented : Nat := 1\n"}, False)
        run("lake", "build", cwd=root)
        code, out = check(root, "--lean-option", "linter.missingDocs=true")
        expect("... and passes once documented", code == 0 and "with linter.missingDocs=true: OK" in out, out)

        root = worker("added", {"Toy/Holes.lean": "#print axioms hole1\n"
                                                  "theorem hole2 : 2 = 2 := sorry\n"
                                                  "axiom ax : 1 = 1\n"
                                                  "theorem nd : 10 < 20 := by native_decide\n"})
        code, out = check(root)
        expect("added #print, sorry, axiom and native_decide are reported at their lines",
               code == 1 and "Toy/Holes.lean:2: ADDED #print" in out
               and "Toy/Holes.lean:3: ADDED sorry (1 in the base version, 2 now)" in out
               and "Toy/Holes.lean:4: ADDED axiom" in out and "Toy/Holes.lean:5: ADDED native_decide" in out,
               out)
        expect("a sorry already in the base version is not reported", "Toy/Holes.lean:1:" not in out, out)
        pretty = worker("pretty", {"Toy/Basic.lean": "@[app_unexpander f] def unexpF : Lean.PrettyPrinter.Unexpander\n"
                                                     "  | _ => throw ()\n"})
        code_p, out_p = check(pretty)
        expect("an added pretty-printer attribute is reported",
               code_p == 1 and "ADDED pretty-printer attribute" in out_p, out_p)
        code, out = check(root, "--json")
        try:
            report = json.loads(out)
            found = sorted((f["line"], f["what"]) for f in report["findings"])
        except (ValueError, KeyError, TypeError):
            report, found = {}, None
        expect("--json gives the same findings",
               code == 1 and report.get("result") == "FAIL"
               and found == [(2, "#print"), (3, "sorry"), (4, "axiom"), (5, "native_decide")], out)

        root = worker("import-all", {
            "Toy/Priv.lean": "module\n\ntheorem hidden : 1 = 1 := rfl\n",
            "Toy/UsePriv.lean": "module\n\nimport all Toy.Priv\n\ntheorem useHidden : 1 = 1 := hidden\n",
            "Toy/Test/UsePriv2.lean": "module\n\nimport all Toy.Priv\n\ntheorem useHidden2 : 1 = 1 := hidden\n"},
            append=False)
        code, out = check(root)
        expect("an added import all is reported",
               code == 1 and "Toy/UsePriv.lean:3: ADDED import all" in out
               and "Toy/Test/UsePriv2.lean:3: ADDED import all" in out, out)
        code, out = check(root, "--allow-import-all", "Toy/Test/*")
        code2, out2 = check(root, "--allow-import-all", "Toy/Test/*", "--allow-import-all", "Toy/UsePriv.lean")
        expect("--allow-import-all exempts only the files it names",
               code == 1 and "Toy/UsePriv.lean:3: ADDED import all" in out and "UsePriv2.lean:3" not in out
               and code2 == 0, out + out2)

        root = worker("literals", {"Toy/Basic.lean": "-- sorry here\n/- sorry, #print axioms -/\n"
                                                     'def msg : String := "sorry #print"\n'
                                                     "/-- A docstring with sorry. -/\ntheorem doc : True := trivial\n"})
        code, out = check(root)
        expect("sorry and #print in comments and strings are not reported", code == 0 and "PASS" in out, out)

        root = worker("heartbeats-in", {"Toy/Basic.lean": "set_option maxHeartbeats 400000 in\n"
                                                          "theorem hb : 3 = 3 := rfl\n"})
        code, out = check(root)
        expect("set_option maxHeartbeats ... in passes", code == 0, out)
        root = worker("heartbeats-global", {"Toy/Basic.lean": "set_option maxHeartbeats 400000\n"
                                                              "theorem hb : 3 = 3 := rfl\n"})
        code, out = check(root)
        expect("set_option maxHeartbeats without in fails",
               code == 1 and "Toy/Basic.lean:7: ADDED set_option maxHeartbeats without `in`" in out, out)

        root = worker("duplicates", {
            "Toy/Other.lean": ("theorem shared : 2 + 2 = 4 := rfl\n"
                               "theorem sameStatement : True := trivial\n"
                               "private theorem helper : 1 = 1 := rfl\n"),
            "Toy/UseF2.lean": "import Toy.Basic\ntheorem useF2 : f 1 = 2 := by simp [f]\n",
            "Toy/Mod.lean": "module\n\npublic def modName : Nat := 1\ntheorem hiddenThm : 1 = 1 := rfl\n"})
        code, out = check(root)
        expect("a name declared in two built modules is reported",
               code == 1 and "duplicate shared: in Toy.Basic, Toy.Other (Toy/Other.lean, changed) "
               "(a module importing both does not build)" in out, out)
        expect("a name in a changed module-system module is reported",
               "duplicate modName: in Toy.Basic, Toy.Mod (Toy/Mod.lean, changed)" in out, out)
        expect("a theorem written twice with the same statement is reported",
               "duplicate sameStatement: in Toy.Basic, Toy.Other (Toy/Other.lean, changed) "
               "(same statement" in out, out)
        expect("private helpers, a module-system private theorem and generated f.eq_1 are not reported",
               "helper" not in out and "hiddenThm" not in out and "eq_1" not in out
               and out.count("duplicate ") == 3, out)
        code, out = check(root, "--json")
        try:
            skipped = json.loads(out)["generated_duplicates_skipped"]
        except (ValueError, KeyError):
            skipped = None
        expect("f.eq_1, generated in both Toy.UseF and Toy.UseF2, is counted as skipped",
               code == 1 and skipped == 1, out)

        root = worker("challenge", {
            "lakefile.toml": '\n[[lean_lib]]\nname = "Challenge"\n',
            "Challenge.lean": "theorem shared : 1 + 1 = 2 := rfl\n",
            "Toy/Basic.lean": "theorem later : 5 = 5 := rfl\n"})
        done = run("lake", "build", "Challenge", cwd=root)
        if done.returncode != 0:
            raise SystemExit(f"case challenge: Challenge does not build\n{done.stdout}")
        code, out = check(root)
        expect("without comparator.json, a name restated in Challenge is reported",
               code == 1 and "duplicate shared: in Challenge (Challenge.lean, changed), Toy.Basic" in out, out)
        write(root, {"comparator.json": '{"challenge_module": "Challenge"}\n'})
        code, out = check(root)
        expect("comparator.json's challenge_module is not compared, with a note",
               code == 0 and "duplicate" not in out
               and "note: Challenge, comparator.json's challenge_module, is not compared" in out, out)

        root = worker("not-built", {"Toy/Basic.lean": "theorem later : 5 = 5 := rfl\n",
                                    "Toy/Fresh.lean": "theorem fresh : 6 = 6 := rfl\n"}, build=False)
        code, out = check(root)
        expect("a changed module built before its last change, or never, makes the check incomplete",
               code == 2 and "INCOMPLETE Toy/Basic.lean: no up-to-date .olean" in out
               and "INCOMPLETE Toy/Fresh.lean: no up-to-date .olean" in out and out.rstrip().endswith("INCOMPLETE"),
               out)
        write(root, {"Toy/Basic.lean": "theorem bad : 1 = 2 := rfl\n"}, append=True)
        code, out = check(root, "--build", "Toy")
        expect("a failed --build is a finding even when the check is incomplete",
               code == 1 and "build Toy: FAILED" in out and "INCOMPLETE Toy/Basic.lean" in out, out)

        plain = Path(temporary) / "plain"
        plain.mkdir()
        code, out = check(plain)
        expect("outside a Git repository the check cannot run", code == 2 and "cannot run" in out, out)
        code, out = check(base, "--base", "no-such-ref")
        expect("an unknown base makes the check unable to run",
               code == 2 and "unknown base 'no-such-ref'" in out, out)

    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

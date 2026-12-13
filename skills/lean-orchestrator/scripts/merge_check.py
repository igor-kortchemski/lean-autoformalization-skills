#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pre-merge check of a worker's uncommitted Lean changes: what it added, the names it clashes with, the build.

    python3 -I merge_check.py [--root DIR] [--base REF] [--exclude GLOB]... [--build MODULE]...
                              [--allow-import-all GLOB]... [--strict] [--lean-option NAME=VALUE]...
                              [--consumer MODULE]... [--lake PATH] [--json]

Run it from (or with `--root`) the Lake project root of the worktree that holds the worker's uncommitted
changes, before integrating them. It compares that tree with the commit `--base` (default `HEAD`):

1. Changed Lean files: the `.lean` files that differ from the base (`git diff --name-status -M BASE`, a
   rename compared with its old path) and the untracked ones (`git ls-files --others --exclude-standard`),
   except those under `.lake` and those matching an `--exclude` glob (fnmatch on the path relative to the
   root, where `*` also matches `/`; default `scratch/*`, which a given `--exclude` replaces).
2. Lexical checks: in each changed file and in its base version (`git show BASE:path`, empty for a new
   file), with comments, strings, raw strings, character literals and `«…»` names blanked by
   `freeze_check.py`'s `strip_code`, it counts `#print`, `#eval` (`#eval!` too), `#check`, `#exit`,
   `#reduce`, `#synth`, `sorry`, `admit`, `axiom` (a declaration: Lean has no other use of the keyword),
   `native_decide` (and `decide +native`), and `set_option maxHeartbeats` (or
   `synthInstance.maxHeartbeats`) not followed by `in` on the same command, as `freeze_check.py` reads
   `set_option … in`, and `import all`, which opens a module's private declarations to the importer and so
   hides a missing `public` (except in files matching an `--allow-import-all` glob, such as the project's
   test folder). Only what the worker added counts: a token whose count grew, reported at the lines
   of the current file that a line diff with the base version marks as new. A comment, string or `«…»`
   name left open, which hides the rest of the file, is reported too.
3. Duplicate declaration names, read from the compiled modules, not from the text (namespaces, `private`
   and generated names make the real names). Lake gives the `.olean` of each changed file
   (`lake query --no-build FILE:olean`, which also refuses one that is not up to date); the other project
   modules are the `.olean` files under the same build directory (so not `.lake/packages`) whose source
   file still exists. One Lean program, run with `lake env lean --run`, reads each module's data without
   importing it, as Lean's importer does: `Lean.readModuleData` on the `.olean`, and for a module of the
   module system its `.olean.server` and `.olean.private` parts (`CompactedRegion.read`), whose
   `constNames` hold every constant of the module, private ones included. A name held by a changed
   module and by another module is reported when a module importing both would fail to build (Lean
   refuses two copies of a constant unless both are theorems with the same statement and universe
   parameters: `subsumesInfo` in `Lean.Environment`), and when the user wrote it twice, even with the
   same statement (a written name has a source position, Lean's declaration ranges). Two copies that
   Lean merges and that nobody wrote are skipped: Lean generates them in each module that needs them,
   such as the equation lemmas `f.eq_1` and `f.eq_def` of a definition `f` imported by two modules.
   Private names carry their module (`_private.Mod.0.helper`), so two `private` helpers never clash. A
   name under a reported name (`Foo.mk` under `Foo`) is listed with it. A changed file without an
   up-to-date `.olean`, or that Lake does not know as a module (exclude a file outside the libraries
   with `--exclude`), makes the check incomplete; other Lean files without an `.olean` are listed in a
   note, since they were not compared. The `challenge_module` that a `comparator.json` at the root names
   (a Palomar Challenge, which restates the development's names by design) is not compared, with a note.
4. Build: with `--build MODULE` (repeatable), `lake build MODULE...`, typically the library root.
5. Strict compilation, last, with `--strict`: what the project's library check would reject, caught at the
   seal rather than at the next checkpoint. Each changed module, and each `--consumer MODULE` (repeatable),
   is built with `lake build --wfail` (the lakefile's options apply; any warning, replayed ones included,
   fails it), and `--build` runs with `--wfail` too. With `--lean-option NAME=VALUE` (repeatable), the options
   the library check passes on Lean's command line (header, style or long-file linters, say), each of those
   modules is also compiled with `lake env lean -DwarningAsError=true -DNAME=VALUE... FILE`. A changed file
   that Lake does not know as a module is noted, not compiled. `--lean-option` and `--consumer` imply
   `--strict`.

`--lake` (default `lake`) is the Lake executable of every Lake call (`query`, `env`, `build`), so a
project's compile gate can wrap it, as with `freeze_check.py`. `--json` prints one JSON object instead
of the report.

Exit codes: 0 when everything passes; 1 when there is a finding (an added token, a duplicate name, a
failed build or strict compilation), even if another part is incomplete; 2 when the check could not run (not a Git
repository, an unknown base, Git failing) or is incomplete (a changed module not built or not up to
date, the Lean probe failing). It changes nothing: it runs only Git commands that read (with
`GIT_OPTIONAL_LOCKS=0`, so not even the index is refreshed), writes only temporary files, and Lake
writes only under `.lake` (its `--no-build` markers; the build itself with `--build`).
"""
import argparse
import difflib
import fnmatch
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DEFAULT_EXCLUDE = ["scratch/*"]
GIT_ENV = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}


def sibling(name):
    """A script of this folder, loaded as a module (run as `python3 -I`, the folder is not on sys.path)."""
    sys.dont_write_bytecode = True  # leave no `__pycache__` behind
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


freeze = sibling("freeze_check")
BEFORE, AFTER = freeze.BEFORE, freeze.AFTER
# `#eval!` is `#eval`; `#check_failure` is another command.
HASH_COMMAND = re.compile(BEFORE + r"#(print|eval|check|exit|reduce|synth)(?![\w'?])")
WORDS = ((freeze.SORRY, "sorry"), (re.compile(BEFORE + r"admit" + AFTER), "admit"),
         (re.compile(BEFORE + r"axiom" + AFTER), "axiom"),
         (re.compile(BEFORE + r"(?:native_decide|decide\s+\+native)" + AFTER), "native_decide"),
         # A delaborator or unexpander can make a changed declaration print as an approved one (format 4 records).
         (freeze.PRETTY, "pretty-printer attribute"))
IMPORT_ALL = re.compile(BEFORE + r"import\s+all" + AFTER)
HEARTBEATS = re.compile(BEFORE + r"set_option\s+(?:synthInstance\.)?maxHeartbeats" + AFTER)
GLOBAL_HEARTBEATS = "set_option maxHeartbeats without `in`"


class CannotRun(Exception):
    """The check cannot run at all: not a Git repository, an unknown base, Git failing."""


def git(root, *args):
    """Standard output (bytes) of a Git command that only reads; or raise CannotRun."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, env=GIT_ENV,
                              stdin=subprocess.DEVNULL)
    except OSError as error:
        raise CannotRun(f"git: {error}")
    if done.returncode:
        message = done.stderr.decode(errors="replace").strip().splitlines()
        raise CannotRun(f"git {args[0]}: {message[-1] if message else f'exit {done.returncode}'}")
    return done.stdout


def changed_files(root, base, excludes):
    """([(path, base path or None)], [excluded paths]) of the changed Lean files, paths relative to the root."""
    fields = git(root, "diff", "--name-status", "-z", "-M", "--relative", base, "--").decode(
        "utf-8", "surrogateescape").split("\0")
    found, i = {}, 0
    while i < len(fields) and fields[i]:
        status = fields[i]
        if status[0] in "RC":
            old, new, i = fields[i + 1], fields[i + 2], i + 3
        else:
            old = new = fields[i + 1]
            i += 2
        if status[0] == "D":
            continue
        found[new] = old if status[0] in "MRTU" else None  # A (added), C (a copy: new text)
    for path in git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".").decode(
            "utf-8", "surrogateescape").split("\0"):
        if path:
            found.setdefault(path, None)
    kept, excluded = [], []
    for path in sorted(found):
        if not path.endswith(".lean") or ".lake" in PurePosixPath(path).parts \
                or not (root / path).is_file():
            continue
        if any(fnmatch.fnmatchcase(path, glob) for glob in excludes):
            excluded.append(path)
        else:
            kept.append((path, found[path]))
    return kept, excluded


def occurrences(code, import_all=True):
    """(what, offset) of each counted token of `code`, a text with comments and literals blanked."""
    found = [("#" + m.group(1), m.start()) for m in HASH_COMMAND.finditer(code)]
    for pattern, what in WORDS + (((IMPORT_ALL, "import all"),) if import_all else ()):
        found += [(what, m.start()) for m in pattern.finditer(code)]
    found += [(GLOBAL_HEARTBEATS, m.start()) for m in HEARTBEATS.finditer(code)
              if not freeze.SET_OPTION_IN.match(code, m.start())]
    return found


def new_lines(base_code, code):
    """Line numbers (from 1) of `code` that a line diff with `base_code` marks as inserted or replaced."""
    matcher = difflib.SequenceMatcher(None, base_code.split("\n"), code.split("\n"), autojunk=False)
    return {line + 1 for tag, _, _, j1, j2 in matcher.get_opcodes() if tag in ("insert", "replace")
            for line in range(j1, j2)}


def lexical_findings(path, text, base_text, import_all=True):
    """The tokens and lexer problems that `text` adds to `base_text`, as findings (`import all` counted only
    with IMPORT_ALL)."""
    code, problems = freeze.strip_code(text)
    base_code, base_problems = freeze.strip_code(base_text)
    now, before = occurrences(code, import_all), occurrences(base_code, import_all)
    fresh, lines = new_lines(base_code, code), text.split("\n")
    findings = []
    for what in sorted({w for w, _ in now}):
        count, base_count = sum(w == what for w, _ in now), sum(w == what for w, _ in before)
        if count <= base_count:
            continue
        at = sorted({code.count("\n", 0, offset) + 1 for w, offset in now if w == what} & fresh)
        for line in at:
            findings.append({"kind": "added", "file": path, "line": line, "what": what,
                             "base_count": base_count, "count": count,
                             "text": lines[line - 1].strip()[:120]})
    for problem in sorted(set(problems) - set(base_problems)):
        findings.append({"kind": "lexer", "file": path, "line": None, "what": problem})
    return findings


def lake(lake_path, root, *args):
    """(exit code, stdout, stderr) of a Lake command run in the root; exit None when it could not start."""
    try:
        done = subprocess.run([lake_path, *args], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    except OSError as error:
        return None, "", str(error)
    return done.returncode, done.stdout, done.stderr


def last_line(text):
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def built_oleans(root, files, lake_path):
    """({file: .olean path} of the changed files Lake finds up to date, {file: why not})."""
    def query(batch):
        code, out, err = lake(lake_path, root, "query", "--no-build", "--json", *(f + ":olean" for f in batch))
        if code != 0:
            return None, last_line(err or out)
        try:
            values = [json.loads(line) for line in out.splitlines() if line.strip()]
        except ValueError:
            values = []
        if len(values) != len(batch) or not all(isinstance(v, str) for v in values):
            return None, f"unexpected output of lake query: {last_line(out)}"
        return values, None

    paths, _ = query(files)
    if paths is not None:
        return {f: str(root / p) for f, p in zip(files, paths)}, {}
    found, missing = {}, {}
    for path in files:  # find which ones
        one, why = query([path])
        if one is not None:
            found[path] = str(root / one[0])
        else:
            missing[path] = why
    return found, missing


def module_of(path, olean):
    """(module name parts, build library directory) of a source file and its `.olean`."""
    source, built = PurePosixPath(path).with_suffix("").parts, Path(olean).with_suffix("").parts
    k = 0
    while k < min(len(source), len(built)) and source[-1 - k] == built[-1 - k]:
        k += 1
    k = max(k, 1)
    return built[-k:], Path(*built[:-k])


def lean_sources(root):
    """The `.lean` files under the root, outside hidden folders (`.lake`, `.git`, ...), relative to it."""
    found = []
    for parent, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        found += [Path(parent, n).relative_to(root).as_posix() for n in sorted(names) if n.endswith(".lean")]
    return found


def suffixes(path):
    parts = PurePosixPath(path).with_suffix("").parts
    return [parts[k:] for k in range(len(parts))]


# Reads each module's data as Lean's importer does, without importing it, and prints one JSON line per
# name that a changed module shares with another module, then an end line with the number of modules
# read and of those with declaration ranges (none would mean an unknown format: the probe fails).
PROBE = r"""import Lean
open Lean

/-- The data of a compiled module with all its constants: for a module of the module system, its
private part, read after the exported and server parts as `readModuleDataPartsOfMod` does. -/
unsafe def load (path : System.FilePath) : IO ModuleData := do
  let (main, region) ← readModuleData path
  if !main.isModule then return main
  let (_, server) ← CompactedRegion.read (α := ModuleData) (path.addExtension "server") #[region]
  let (priv, _) ← CompactedRegion.read (α := ModuleData) (path.addExtension "private") #[region, server]
  return priv

/-- The names that have a source position (declaration ranges): those written in the module. -/
unsafe def written (data : ModuleData) : Option NameSet := do
  let (_, entries) ← data.entries.find? (·.1 == `Lean.declRangeExt)
  return entries.foldl (fun s e => s.insert (unsafeCast e : Name × DeclarationRanges).1) {}

/-- Whether Lean keeps one copy when a module imports both (`subsumesInfo` of `Lean.Environment`,
without its case of two axioms, reported as a clash). -/
def merged (a b : ConstantInfo) : Bool :=
  a.type == b.type && a.levelParams == b.levelParams &&
  match a, b with
  | .thmInfo x, .thmInfo y => x.all == y.all
  | .thmInfo x, .axiomInfo y | .axiomInfo y, .thmInfo x => x.all == [y.name] && !y.isUnsafe
  | _, _ => false

unsafe def main (args : List String) : IO UInt32 := do
  let [list, nonce] := args | throw <| IO.userError "usage: LIST NONCE"
  let mut mods : Array ModuleData := #[]
  let mut changed : Array Bool := #[]
  for line in (← IO.FS.lines list) do
    if let [flag, path] := line.splitOn "\t" then
      mods := mods.push (← load path)
      changed := changed.push (flag == "1")
  let mut copies : Std.HashMap Name (Array (Nat × ConstantInfo)) := {}
  for i in [:mods.size] do
    if changed[i]! then
      for n in mods[i]!.constNames, c in mods[i]!.constants do
        copies := copies.insert n ((copies.getD n #[]).push (i, c))
  for i in [:mods.size] do
    if !changed[i]! then
      for n in mods[i]!.constNames, c in mods[i]!.constants do
        if let some found := copies[n]? then
          copies := copies.insert n (found.push (i, c))
  let sets := mods.map written
  for (n, found) in copies.toList do
    if found.size < 2 then continue
    let first := found[0]!.2
    let json := Json.mkObj [
      ("name", toJson (toString n)),
      ("components", toJson (n.components.map toString)),
      ("modules", toJson (found.map (·.1))),
      ("written", toJson (found.filterMap fun (i, _) =>
        if (sets[i]!.getD {}).contains n then some i else none)),
      ("merged", toJson (found.all fun (_, c) => merged first c))]
    IO.println s!"[merge {nonce}] {json.compress}"
  IO.println s!"[merge {nonce}] end {mods.size} {(sets.filter (·.isSome)).size}"
  return 0
"""


def run_probe(root, entries, lake_path):
    """The probe's JSON records for `entries` [(changed, .olean path)]; or raise RuntimeError."""
    nonce = os.urandom(8).hex()
    with tempfile.TemporaryDirectory(prefix="merge-check-") as temporary:
        probe, listing = Path(temporary, "Probe.lean"), Path(temporary, "modules.txt")
        probe.write_text(PROBE, encoding="utf-8")
        listing.write_text("".join(f"{int(changed)}\t{path}\n" for changed, path in entries),
                           encoding="utf-8")
        code, out, err = lake(lake_path, root, "env", "lean", "--run", str(probe), str(listing), nonce)
    marker, records, end = f"[merge {nonce}] ", [], None
    for line in out.splitlines():
        if line.startswith(marker + "end "):
            end = line[len(marker) + 4:].split()
        elif line.startswith(marker):
            try:
                records.append(json.loads(line[len(marker):]))
            except ValueError:
                raise RuntimeError(f"unreadable probe line: {line[:200]}")
    if code != 0 or end is None or len(end) != 2:
        raise RuntimeError(f"exit {code}: {last_line(err or out)}")
    if end[0] != str(len(entries)) or (entries and end[1] == "0"):
        raise RuntimeError(f"read {end[0]} of {len(entries)} modules, {end[1]} with declaration ranges "
                           "(an .olean format this probe does not know?)")
    return records


def duplicate_findings(records, modules):
    """Findings from the probe's records; `modules` [(parts, file or None)] by probe index."""
    def label(i):
        parts, path = modules[i]
        return ".".join(parts) + (f" ({path}, changed)" if path else "")

    reported, skipped = {}, 0
    for record in records:
        if record["merged"] and not record["written"]:
            skipped += 1  # generated by Lean in each module that needs it, merged at import
            continue
        reported[tuple(record["components"])] = record
    findings = {}
    for key in sorted(reported):
        top = next((key[:k] for k in range(1, len(key)) if key[:k] in reported), None)
        if top is not None:  # shown with the shortest reported name above it
            findings[top]["under"].append(reported[key]["name"])
            continue
        record = reported[key]
        findings[key] = {"kind": "duplicate", "name": record["name"],
                         "modules": [label(i) for i in sorted(set(record["modules"]),
                                                              key=lambda i: modules[i][0])],
                         "merged_by_lean": record["merged"], "under": []}
    return list(findings.values()), skipped


def challenge_module(root):
    """The module parts of `comparator.json`'s `challenge_module` at the root, or None."""
    try:
        name = json.loads((Path(root) / "comparator.json").read_text(encoding="utf-8")).get("challenge_module")
    except (OSError, ValueError, AttributeError):
        return None
    return tuple(name.split(".")) if isinstance(name, str) and name else None


def duplicates(root, changed, lake_path, excludes):
    """(findings, incomplete reasons, notes, names skipped) of the duplicate-name check."""
    files = [path for path, _ in changed if PurePosixPath(path).name != "lakefile.lean"]
    if not files:
        return [], [], [], 0
    oleans, missing = built_oleans(root, files, lake_path)
    incomplete = [f"{path}: no up-to-date .olean, duplicate names not checked ({why}; build it, or "
                  "--exclude it if no library holds it)" for path, why in sorted(missing.items())]
    challenge = challenge_module(root)
    notes = [f"{'.'.join(challenge)}, comparator.json's challenge_module, is not compared: it restates the "
             "development's names by design"] if challenge else []
    oleans = {path: olean for path, olean in oleans.items() if module_of(path, olean)[0] != challenge}
    if not oleans:
        return [], incomplete, notes, 0
    entries, modules, seen, libraries = [], [], set(), set()
    if challenge:
        seen.add(challenge)
    for path, olean in sorted(oleans.items()):
        parts, library = module_of(path, olean)
        entries.append((True, olean))
        modules.append((parts, path))
        seen.add(parts)
        libraries.add(library)
    sources = lean_sources(root)
    live = {suffix for path in sources for suffix in suffixes(path)}
    built = set()
    for library in sorted(libraries):
        for olean in sorted(library.rglob("*.olean")):
            parts = olean.relative_to(library).with_suffix("").parts
            built.add(parts)
            if parts not in seen and parts in live:  # an .olean whose source is gone is stale
                seen.add(parts)
                entries.append((False, str(olean)))
                modules.append((parts, None))
    try:
        records = run_probe(root, entries, lake_path)
    except RuntimeError as error:
        return [], incomplete + [f"Lean probe failed, duplicate names not checked: {error}"], notes, 0
    findings, skipped = duplicate_findings(records, modules)
    unbuilt = [path for path in sources if PurePosixPath(path).name != "lakefile.lean"
               and path not in missing and not any(fnmatch.fnmatchcase(path, g) for g in excludes)
               and not any(s in built for s in suffixes(path))]
    notes += [f"{len(unbuilt)} other Lean file(s) have no .olean and were not compared "
              f"(not built, or in no library): {', '.join(unbuilt[:5])}{' ...' if len(unbuilt) > 5 else ''}"
              ] if unbuilt else []
    return findings, incomplete, notes, skipped


def build(root, modules, lake_path, wfail=False):
    """{"modules", "ok", "output"} of `lake build MODULES` (with `--wfail`: any warning fails it)."""
    code, out, err = lake(lake_path, root, "build", *(["--wfail"] if wfail else []), *modules)
    return {"modules": modules, "ok": code == 0, "output": (out + err).strip()[-2000:]}


def strict(root, changed, consumers, options, lake_path):
    """(findings, notes) of the strict compilation: each changed module and each consumer built with
    `lake build --wfail` (the Lake options apply, any warning fails), then, when OPTIONS are given, compiled again
    with `lake env lean -DwarningAsError=true -DOPTION...`, as the project's library check compiles it."""
    findings, notes, modules = [], [], []
    for path, _ in changed:
        if (root / path).is_file():
            modules.append(PurePosixPath(path).with_suffix("").as_posix().replace("/", "."))
    for module in dict.fromkeys(modules + consumers):
        code, out, err = lake(lake_path, root, "build", "--wfail", module)
        text = (out + err).strip()
        if code != 0 and "unknown target" in text and module not in consumers:
            notes.append(f"{module}: not a module of a Lake library, not compiled strictly")
            continue
        if code != 0:
            findings.append({"kind": "strict", "how": "lake build --wfail", "module": module, "output": text[-2000:]})
            continue
        if options:
            flags = ["-DwarningAsError=true"] + [f"-D{option}" for option in options]
            code, out, err = lake(lake_path, root, "env", "lean", *flags, module.replace(".", "/") + ".lean")
            if code != 0:
                findings.append({"kind": "strict", "how": "lake env lean " + " ".join(flags), "module": module,
                                 "output": (out + err).strip()[-2000:]})
    return findings, notes


def describe(finding):
    if finding["kind"] == "added":
        return (f"{finding['file']}:{finding['line']}: ADDED {finding['what']} ({finding['base_count']} in "
                f"the base version, {finding['count']} now): {finding['text']}")
    if finding["kind"] == "lexer":
        return f"{finding['file']}: LEXER ({finding['what']}: the rest of the file is not checked)"
    if finding["kind"] == "duplicate":
        why = ("same statement, which Lean merges at import, but written twice" if finding["merged_by_lean"]
               else "a module importing both does not build")
        more = finding["under"]
        under = (f"; with {len(more)} name(s) under it: {', '.join(more[:5])}{' ...' if len(more) > 5 else ''}"
                 if more else "")
        return f"duplicate {finding['name']}: in {', '.join(finding['modules'])} ({why}{under})"
    if finding["kind"] == "build":
        return f"build {' '.join(finding['modules'])}: FAILED\n{finding['output'][-1500:]}"
    if finding["kind"] == "strict":
        return f"strict {finding['module']} ({finding['how']}): FAILED\n{finding['output'][-1500:]}"
    return json.dumps(finding)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="Lake project root in the worker's worktree (default: .)")
    parser.add_argument("--base", default="HEAD", help="Git ref to compare with (default: HEAD)")
    parser.add_argument("--exclude", action="append", metavar="GLOB",
                        help="skip changed files matching GLOB (repeatable; default: scratch/*)")
    parser.add_argument("--allow-import-all", action="append", default=[], metavar="GLOB",
                        help="files where an added `import all` is not reported, e.g. 'Test/*' (repeatable)")
    parser.add_argument("--build", action="append", default=[], metavar="MODULE",
                        help="run `lake build MODULE` after the checks (repeatable)")
    parser.add_argument("--strict", action="store_true",
                        help="compile each changed module (and each --consumer) as the library check does: "
                             "`lake build --wfail`, and with --lean-option `lake env lean` with those options")
    parser.add_argument("--lean-option", action="append", default=[], metavar="NAME=VALUE",
                        help="an option of the project's library check, e.g. linter.style.header=true "
                             "(repeatable; implies --strict)")
    parser.add_argument("--consumer", action="append", default=[], metavar="MODULE",
                        help="a module that imports the changed ones, compiled strictly too (implies --strict)")
    parser.add_argument("--lake", default="lake", help="Lake executable (default: lake)")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of the report")
    args = parser.parse_args()
    args.strict = args.strict or bool(args.lean_option or args.consumer)
    root = Path(args.root).resolve()
    excludes = DEFAULT_EXCLUDE if args.exclude is None else args.exclude
    report = {"root": str(root), "base": args.base, "commit": None, "changed": [], "excluded": [],
              "findings": [], "incomplete": [], "notes": [], "generated_duplicates_skipped": 0,
              "build": None, "strict": None}
    try:
        if not root.is_dir():
            raise CannotRun(f"{root} is not a directory")
        git(root, "rev-parse", "--show-toplevel")
        try:
            report["commit"] = git(root, "rev-parse", "--verify", "--quiet",
                                   args.base + "^{commit}").decode().strip()
        except CannotRun:
            raise CannotRun(f"unknown base {args.base!r}")
        changed, report["excluded"] = changed_files(root, args.base, excludes)
        report["changed"] = [path for path, _ in changed]
        for path, base_path in changed:
            try:
                text = (root / path).read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                report["findings"].append({"kind": "lexer", "file": path, "line": None, "what": "not UTF-8"})
                continue
            base_text = "" if base_path is None else git(root, "show", f"{args.base}:./{base_path}").decode(
                "utf-8", "replace")
            report["findings"] += lexical_findings(
                path, text, base_text, not any(fnmatch.fnmatchcase(path, g) for g in args.allow_import_all))
    except (CannotRun, OSError) as error:
        report["incomplete"].append(f"cannot run: {error}")
        report["result"], report["exit"] = "CANNOT RUN", 2
        print(json.dumps(report, ensure_ascii=False) if args.json else
              f"cannot run: {error}\nINCOMPLETE")
        return 2
    found, incomplete, notes, skipped = duplicates(root, changed, args.lake, excludes)
    report["findings"] += found
    report["incomplete"] += incomplete
    report["notes"] += notes
    report["generated_duplicates_skipped"] = skipped
    if args.build:
        report["build"] = build(root, args.build, args.lake, wfail=args.strict)
        if not report["build"]["ok"]:
            report["findings"].append({"kind": "build", **report["build"]})
    if args.strict:
        found, notes = strict(root, changed, args.consumer, args.lean_option, args.lake)
        report["strict"] = {"options": args.lean_option, "consumers": args.consumer, "ok": not found}
        report["findings"] += found
        report["notes"] += notes
    code = 1 if report["findings"] else 2 if report["incomplete"] else 0
    report["result"], report["exit"] = ("FAIL", "INCOMPLETE", "PASS")[[1, 2, 0].index(code)], code
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
        return code
    print(f"base: {args.base} ({report['commit'][:12]})")
    print(f"changed Lean files: {', '.join(report['changed']) or 'none'}")
    if report["excluded"]:
        print(f"excluded: {', '.join(report['excluded'])}")
    for finding in report["findings"]:
        print(describe(finding))
    for reason in report["incomplete"]:
        print(f"INCOMPLETE {reason}")
    if report["build"] and report["build"]["ok"]:
        print(f"build {' '.join(args.build)}{' (--wfail)' if args.strict else ''}: OK")
    if report["strict"] and report["strict"]["ok"]:
        print("strict compilation of the changed modules"
              + (f" and {len(args.consumer)} consumer(s)" if args.consumer else "")
              + (f" with {' '.join(args.lean_option)}" if args.lean_option else "") + ": OK")
    for note in report["notes"]:
        print(f"note: {note}")
    print(report["result"] + (f" ({len(report['findings'])} finding(s))" if report["findings"] else ""))
    return code


if __name__ == "__main__":
    sys.exit(main())

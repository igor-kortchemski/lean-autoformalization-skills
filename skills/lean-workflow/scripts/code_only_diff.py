#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check that edits to Lean files changed only their comments and docstrings.

Usage: `code_only_diff.py [--ref REF] [PATH...] [--json]`, run inside the project's Git repository. Run it
before publishing a pass that rewrites docstrings or comments, to know whether the files need a rebuild. It
compares each Lean file between REF (default HEAD; its content is `git show REF:path`) and the working
tree: the PATHs given, or else every `.lean` file that `git diff --name-only REF` reports, with the
untracked `.lean` files that Git does not ignore (outside `.lake`). A renamed file counts as one deleted
and one added.

Each version is reduced to its code text: a small Lean lexer blanks the line comments `-- ...` and the
block comments `/- ... -/` (nested), and the doc comments `/-- ... -/` and module docs `/-! ... -/` keep
only their opening marker, at its place. The lexer skips string literals (escapes included), raw strings
`r#"..."#`, character literals such as `'"'` and `«...»` names, which are code: a `--` or `/-` inside them
opens no comment. Blanks are not collapsed, because Lean's layout is code (the column of a token, and which
tokens share a line, decide how a tactic block or a `where` clause parses): a comment is blanked in place,
so the code after it on its line keeps its column, and only trailing blanks and blank lines are dropped.
Two cases are stricter: the doc comment of `#guard_msgs` is the expected output of the command, so it is
compared as code; and a new version that leaves a comment or a string open fails (Lean rejects it).

It reports each file as:
- `identical`: the code text is byte for byte the same. The change cannot alter any declaration, its
  statement or its proof, so this file needs no rebuild for it;
- `doc comments added, removed or moved`: the code is the same apart from where a doc comment or module
  doc stands. Lean accepts a doc comment only before a declaration, a field or a constructor, so the
  file must still be built;
- `code changed`, with the first differing position (the line and column in the new file, and that line in
  both versions); `added` or `deleted` (a new or removed file is a code change).
For anything but `identical`, the coordinator rebuilds the files (or compares the declarations with
`lean-orchestrator`'s `freeze_check.py`). The lexer does not follow nested strings inside an interpolated
string `s!"...{f "x"}..."`. `identical` does not check the docstrings themselves: where a project makes
Lean check them (a docstring linter, docstrings that Lean elaborates), the next build does.

Output: text, or JSON with `--json`. Exit codes: 0 when the code of every file is identical, 1 when any
file's code differs, 2 when a file cannot be read (not UTF-8, absent from both REF and the working tree,
outside the repository), REF is unknown, or the directory is not in a Git repository. Standard library
only.
"""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

# The character before a raw string or character literal, which must not continue a name.
NAME_CHAR = re.compile(r"[\w'!?.]")
RAW_OPEN = re.compile(r'r(#*)"')
CHAR = re.compile(r"'(?:\\.[^']*|[^\\'])'")
NEXT = re.compile(r"[-/\"'«r]")  # where a comment, string, character literal or «name» can start
CONTEXT = 100  # characters of a differing line printed


def git(top, *args, binary=False):
    """Git's output, or None when it fails."""
    try:
        done = subprocess.run(["git", "-C", str(top), "-c", "core.quotePath=false", *args], capture_output=True)
    except OSError:
        return None
    if done.returncode != 0:
        return None
    return done.stdout if binary else done.stdout.decode("utf-8", "replace")


def lex(text):
    """(comments, problems): each comment as (start, end, kind), kind 'plain', 'doc' or 'module'."""
    comments, problems, i, n = [], [], 0, len(text)

    def line(offset):
        return text.count("\n", 0, offset) + 1
    while i < n:
        c = text[i]
        if text.startswith("/-", i):
            kind = "doc" if text.startswith("/--", i) else "module" if text.startswith("/-!", i) else "plain"
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith("/-", j):
                    depth, j = depth + 1, j + 2
                elif text.startswith("-/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if depth:
                problems.append(f"line {line(i)}: a comment is opened and not closed")
            # The doc comment of `#guard_msgs` is the expected output of the command it precedes: code.
            if not (kind == "doc" and text[j:].lstrip().startswith("#guard_msgs")):
                comments.append((i, j, kind))
            i = j
        elif text.startswith("--", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            comments.append((i, j, "plain"))
            i = j
        elif c == "r" and (i == 0 or not NAME_CHAR.match(text, i - 1)) and (m := RAW_OPEN.match(text, i)):
            j = text.find('"' + m.group(1), m.end())
            if j < 0:
                problems.append(f"line {line(i)}: a raw string is opened and not closed")
            i = n if j < 0 else j + 1 + len(m.group(1))
        elif c == "«":
            j = text.find("»", i + 1)
            if j < 0:
                problems.append(f"line {line(i)}: a «name» is opened and not closed")
            i = n if j < 0 else j + 1
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                problems.append(f"line {line(i)}: a string is opened and not closed")
            i = min(j + 1, n)
        elif c == "'" and (i == 0 or not NAME_CHAR.match(text, i - 1)) and (m := CHAR.match(text, i)):
            i = m.end()
        else:
            found = NEXT.search(text, i + 1)
            i = found.start() if found else n
    return comments, problems


def code_lines(text, comments, markers=True):
    """[(line number, code line)]: comments blanked in place (doc markers kept when MARKERS), trailing blanks
    and blank lines dropped."""
    parts, last = [], 0
    for start, end, kind in comments:
        blanked = re.sub(r"[^\n]", " ", text[start:end])
        if markers and kind != "plain":
            blanked = ("/--" if kind == "doc" else "/-!") + blanked[3:]
        parts += [text[last:start], blanked]
        last = end
    parts.append(text[last:])
    return [(number, line.rstrip()) for number, line in enumerate("".join(parts).split("\n"), 1) if line.strip()]


def first_difference(old, new):
    """(index in the code lines, column) of the first difference of two lists of code lines."""
    for k, ((_, a), (_, b)) in enumerate(zip(old, new)):
        if a != b:
            column = next((c for c, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
            return k, column + 1
    return min(len(old), len(new)), 1


def shown(line, column):
    """A differing line, cut around the column when it is long."""
    line = line.rstrip()
    if len(line) <= CONTEXT:
        return line
    start = max(0, min(column - CONTEXT // 2, len(line) - CONTEXT))
    return ("..." if start else "") + line[start:start + CONTEXT] + ("..." if start + CONTEXT < len(line) else "")


def compare(old_text, new_text):
    """{status, line, column, old, new, problems} for one file present in both versions."""
    old_text, new_text = old_text.replace("\r\n", "\n"), new_text.replace("\r\n", "\n")
    old_comments, _ = lex(old_text)
    new_comments, problems = lex(new_text)
    old, new = code_lines(old_text, old_comments), code_lines(new_text, new_comments)

    def same(a, b):  # the code lines, not their numbers
        return [line for _, line in a] == [line for _, line in b]
    if problems:
        return {"status": "code changed", "problems": problems}
    if same(old, new):
        return {"status": "identical"}
    if same(code_lines(old_text, old_comments, False), code_lines(new_text, new_comments, False)):
        return {"status": "doc comments added, removed or moved"}
    k, column = first_difference(old, new)
    found = {"status": "code changed", "line": new[k][0] if k < len(new) else None, "column": column}
    found["new"] = shown(new_text.split("\n")[new[k][0] - 1], column) if k < len(new) else "(end of file)"
    found["old"] = shown(old_text.split("\n")[old[k][0] - 1], column) if k < len(old) else "(end of file)"
    if k >= len(new):
        found["line"] = (new[-1][0] + 1) if new else 1
    return found


def changed_files(top, commit):
    """The changed `.lean` files against COMMIT, with the untracked ones outside `.lake`, or None."""
    changed = git(top, "diff", "--name-only", "-z", "--no-renames", commit)
    untracked = git(top, "ls-files", "-z", "--others", "--exclude-standard")
    if changed is None or untracked is None:
        return None
    files = set(filter(None, changed.split("\0")))
    files |= {p for p in filter(None, untracked.split("\0")) if ".lake" not in PurePosixPath(p).parts}
    return sorted(p for p in files if p.endswith(".lean"))


def given_files(top, paths, commit):
    """The repository paths of the PATHs (a directory: its changed `.lean` files), or (None, problem)."""
    files = []
    for path in paths:
        absolute = Path(os.path.realpath(os.path.dirname(os.path.abspath(path)))) / os.path.basename(path)
        try:
            relative = absolute.relative_to(top).as_posix()
        except ValueError:
            return None, f"{path} is outside the repository {top}"
        if absolute.is_dir():
            changed = changed_files(top, commit) or []
            files += [p for p in changed if relative in ("", ".") or p.startswith(relative.rstrip("/") + "/")]
        else:
            files.append(relative)
    return list(dict.fromkeys(files)), None


def check(top, commit, files):
    """{path: result} for each file, and the reading problems."""
    results, unreadable = {}, []
    for path in files:
        old = git(top, "cat-file", "blob", f"{commit}:{path}", binary=True) \
            if (git(top, "cat-file", "-t", f"{commit}:{path}") or "").strip() == "blob" else None
        file = Path(top, path)
        try:
            new = file.read_bytes() if file.is_file() else None
        except OSError as error:
            unreadable.append(f"{path}: {error.strerror or error}")
            continue
        if old is None and new is None:
            unreadable.append(f"{path}: neither in the ref nor in the working tree")
            continue
        if old is None or new is None:
            results[path] = {"status": "added" if old is None else "deleted"}
            continue
        try:
            results[path] = compare(old.decode("utf-8"), new.decode("utf-8"))
        except UnicodeDecodeError:
            unreadable.append(f"{path}: not UTF-8")
    return results, unreadable


def show(report):
    print(f"Code-only diff of {len(report['files'])} Lean files: {report['ref']}"
          + (f" ({report['commit'][:12]})" if report["commit"] else "")
          + f" -> working tree, in {report['repository']}")
    for path, result in report["files"].items():
        status = result["status"]
        if status == "identical":
            print(f"  {path}: identical code")
        elif status == "code changed" and result.get("problems"):
            print(f"  {path}: CODE CHANGED ({'; '.join(result['problems'])})")
        elif status == "code changed":
            print(f"  {path}: CODE CHANGED at line {result['line']}, column {result['column']}")
            print(f"      {report['ref']}: {result['old']}")
            print(f"      now: {result['new']}")
        else:
            print(f"  {path}: {status.upper()}")
    for problem in report["unreadable"]:
        print(f"UNREADABLE: {problem}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="Lean files (or directories) to compare (default: every changed .lean file)")
    parser.add_argument("--ref", default="HEAD", help="the commit to compare against (default HEAD)")
    parser.add_argument("--json", action="store_true", help="print the comparison as JSON")
    args = parser.parse_args()
    report = {"repository": None, "ref": args.ref, "commit": None, "files": {}, "unreadable": []}
    top = (git(".", "rev-parse", "--show-toplevel") or "").strip()
    commit = (git(top, "rev-parse", "--verify", "--quiet", f"{args.ref}^{{commit}}") or "").strip() if top else ""
    files, problem = (None, "not in a Git repository (or no working tree)") if not top else \
        (None, f"{args.ref} is not a commit of this repository") if not commit else \
        given_files(top, args.paths, commit) if args.paths else (changed_files(top, commit), None)
    if files is None and not problem:
        problem = "git cannot list the changed files"
    report.update(repository=top or None, commit=commit or None)
    if problem:
        report["unreadable"].append(problem)
    else:
        report["files"], report["unreadable"] = check(top, commit, files)
    differ = [path for path, result in report["files"].items() if result["status"] != "identical"]
    code = 2 if report["unreadable"] else 1 if differ else 0
    verdict = ("UNREADABLE: the comparison is incomplete; rebuild, or fix the problem and run it again"
               if code == 2 else
               f"FAIL: the code of {len(differ)} files differs: rebuild them (or compare their declarations with "
               "freeze_check.py)" if code == 1 else
               "PASS: the code text of every file is identical once comments and docstrings are removed: the change "
               "cannot alter any declaration" + ("" if report["files"] else " (no changed .lean file)"))
    if args.json:
        print(json.dumps({**report, "exit": code, "verdict": verdict}, indent=1, ensure_ascii=False))
    else:
        show(report)
        print(verdict)
    return code


if __name__ == "__main__":
    sys.exit(main())

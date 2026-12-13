#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The project's `.lean` files in the import closure of some modules, read from the files' headers.

    import_closure.py --root ROOT [--uncommitted] MODULE...

It prints one path per line, relative to ROOT and sorted: the file of each MODULE and of every module it imports,
transitively, that lies in the project. A module `A.B` is looked for as `<dir>/A/B.lean`, for `.`, every
`srcDir` of ROOT's lakefile and every two of them joined (a library's `srcDir` lies in the package's); a module
found nowhere (Mathlib, a dependency) is not followed. Every form of import
in a header counts (`import`, `public import`, `meta import`, `import all`). With `--uncommitted`, it prints only
the files Git reports untracked, added or changed, whose working-tree version is what a snapshot needs
(`node_worker.sh snapshot`). A MODULE found nowhere is an error. Exit codes: 0 done, 2 bad arguments, a MODULE
not found, or Git failing. Standard library only.
"""
import argparse
import re
from pathlib import Path
import subprocess
import sys

NAME = r"(?:«[^»]*»|[^\s.«»]+)(?:\.(?:«[^»]*»|[^\s.«»]+))*"
TOKEN = re.compile(NAME)
MODIFIERS = {"public", "meta", "private"}


def strip_comments(text):
    """TEXT with its `--` and (nested) `/- -/` comments replaced by spaces; string literals are not expected in
    a header, which is all that is read."""
    out, i, depth, n = [], 0, 0, len(text)
    while i < n:
        if text.startswith("/-", i):
            depth, i = depth + 1, i + 2
        elif depth and text.startswith("-/", i):
            depth, i = depth - 1, i + 2
        elif depth:
            i += 1
        elif text.startswith("--", i):
            while i < n and text[i] != "\n":
                i += 1
        else:
            out.append(text[i])
            i += 1
        if depth and out and out[-1] != " ":
            out.append(" ")
    return "".join(out)


def imports(text):
    """The modules the header of TEXT imports."""
    tokens = TOKEN.findall(strip_comments(text))
    found, i = [], 0
    while i < len(tokens):
        if tokens[i] in ("module", "prelude"):
            i += 1
            continue
        j = i
        while j < len(tokens) and tokens[j] in MODIFIERS:
            j += 1
        if j >= len(tokens) or tokens[j] != "import":
            break  # the first command after the header
        j += 1
        if j < len(tokens) and tokens[j] == "all":
            j += 1
        if j < len(tokens):
            found.append(tokens[j])
        i = j + 1
    return found


def source_dirs(root):
    """`.`, the `srcDir`s of the root lakefile, and each two of them joined: a library's `srcDir` is read inside the
    package's."""
    found = []
    for name in ("lakefile.toml", "lakefile.lean"):
        try:
            text = (root / name).read_text(errors="replace")
        except OSError:
            continue
        found += [d.strip("/") for d in re.findall(r'srcDir\s*(?:=|:=)\s*"([^"]*)"', text)]
    found = [d for d in found if d and d != "."]
    joined = [f"{a}/{b}" for a in found for b in found if a != b]
    return list(dict.fromkeys(["."] + found + joined))


def locate(root, dirs, module):
    parts = [p.strip("«»") for p in re.findall(r"«[^»]*»|[^.]+", module)]
    for d in dirs:
        path = root / d / Path(*parts).with_suffix(".lean")
        if path.is_file():
            return path
    return None


class GitFailed(Exception):
    pass


def uncommitted(root):
    """The paths, relative to ROOT, that Git reports untracked, added or changed."""
    done = subprocess.run(["git", "-C", str(root), "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                          capture_output=True)
    if done.returncode != 0:
        raise GitFailed(f"git status failed: {done.stderr.decode(errors='replace').strip()}")
    fields, found, i = done.stdout.decode("utf-8", "surrogateescape").split("\0"), set(), 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if "R" in status or "C" in status:
            i += 1  # the original path follows (a rename or copy in the index or the working tree)
        if status == "??" or "D" not in status:
            found.add(path)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True)
    parser.add_argument("--uncommitted", action="store_true", help="only the untracked, added or changed files")
    parser.add_argument("modules", nargs="+")
    try:
        args = parser.parse_args()
    except SystemExit as error:
        return 2 if error.code else 0
    root = Path(args.root).resolve()
    dirs = source_dirs(root)
    seen, todo = {}, list(args.modules)
    for module in args.modules:
        if locate(root, dirs, module) is None:
            print(f"import_closure: module {module} has no file under {root} (looked in {', '.join(dirs)})",
                  file=sys.stderr)
            return 2
    while todo:
        module = todo.pop()
        if module in seen:
            continue
        path = locate(root, dirs, module)
        seen[module] = path
        if path is not None:
            todo += imports(path.read_text(errors="replace"))
    files = sorted({p.relative_to(root).as_posix() for p in seen.values() if p is not None})
    if args.uncommitted:
        try:
            changed = uncommitted(root)
        except GitFailed as error:
            print(f"import_closure: {error}", file=sys.stderr)
            return 2
        files = [f for f in files if f in changed]
    for f in files:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())

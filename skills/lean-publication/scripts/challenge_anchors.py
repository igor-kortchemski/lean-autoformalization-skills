#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""List the names `comparator.json` selects that have no declaration line of their own in the Challenge source.

    challenge_anchors.py CHALLENGE.lean COMPARATOR.json

Palomar's intake renders the Challenge and refuses every theorem, definition or instance that `comparator.json`
selects (`theorem_names` and `definition_names`) without a compiler-backed declaration anchor in it. An
anonymous instance has none, and neither has an auxiliary lemma Lean generates, such as the `X._proof_N` of a
structure instance (`where`) or of a `def` built with structure syntax: Comparator and the full preflight accept
them, intake does not. Run this script on the Challenge as soon as it is drafted, and before intake.

It reads the source only, without Lean. A name is anchored when a command of the source declares it:
`theorem`, `lemma`, `def`, `abbrev`, `instance` with an explicit name, `structure`, `class` (`class inductive`),
`inductive`, `opaque` or `axiom`, after any attributes (`@[...]`) and modifiers (`private`, `protected`,
`public`, `noncomputable`, `partial`, `unsafe`, `nonrec`, `scoped`, `local`, `meta`), and after `open ... in`
or `set_option ... in`. The declared name is prefixed with the enclosing namespaces (`namespace A.B` ...
`end B` ... `end A`; `section` and `mutual` blocks add none), except after `_root_.`; a universe suffix `.{u}`
and `«»` quotes are dropped. Comments and string literals are ignored, and a declaration's keyword and name
may be on separate lines. Fields of a `where` body, constructors, and names Lean derives from a declaration
(`X._proof_1`, `X.mk`, the `inst...` of an anonymous instance) are not anchors.

It also checks Palomar's source requirement that every Lean file begins with the `module` header (after
comments): when the Challenge is in a Git repository, every tracked `.lean` file of that repository whose first
command is not `module` is listed, the root import file included. Lake's `lakefile.lean` is exempt. Outside a Git repository this check is skipped silently.

Exit 0 when every selected name is anchored and no tracked Lean file lacks the `module` header, 1 with the list
of the others (auto-generated names marked) or of those files, 2 when a file cannot be read. Standard library
only.
"""
import argparse
import json
import os
import re
import subprocess
import sys

PART = r"(?:«[^»\n]*»|[^\s()\[\]{}⦃⦄:,.«»@#;=|`\"]+)"
IDENT = re.compile(rf"{PART}(?:\.{PART})*")
ATTRIBUTES = re.compile(r"(?:@\[(?:[^\[\]]|\[[^\[\]]*\])*\]\s*)*")
MODIFIERS = r"(?:(?:private|protected|public|noncomputable|partial|unsafe|nonrec|scoped|local|meta)\s+)*"
PREFIXES = re.compile(r"(?:(?:open\b[^\n]*?\bin|set_option\s+\S+\s+\S+\s+in)\s+)*")
DECLARATION = re.compile(
    rf"{MODIFIERS}(?P<kind>theorem|lemma|def|abbrev|instance|structure|class\s+inductive|class\s+abbrev|class"
    rf"|inductive|opaque|axiom)\b")
SCOPE = re.compile(rf"(?P<kind>namespace|section|end|mutual)\b(?:[ \t]+(?P<name>{IDENT.pattern}))?")
SECTION_MODIFIERS = re.compile(rf"{MODIFIERS}(?=section\b)")
SPACE = re.compile(r"\s*")
PRIORITY = re.compile(r"(?:\(\s*priority\s*:=[^)]*\)\s*)?")
CHAR = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)|[^'\\\n])'")
GENERATED = re.compile(r"(?:^|\.)(?:_proof_\d+|proof_\d+|match_\d+|eq_\d+|_private|_auxLemma)")


def strip(text):
    """TEXT with comments, string and character literals replaced by spaces, newlines kept."""
    out, i, depth, n = [], 0, 0, len(text)
    while i < n:
        two = text[i:i + 2]
        if depth:
            if two in ("/-", "-/"):
                depth += 1 if two == "/-" else -1
                out.append("  ")
                i += 2
            else:
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
        elif two == "/-":
            depth = 1
            out.append("  ")
            i += 2
        elif two == "--":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif text[i] == '"':
            out.append(" ")
            i += 1
            while i < n and text[i] != '"':
                step = 2 if text[i] == "\\" else 1
                out.append("".join("\n" if c == "\n" else " " for c in text[i:i + step]))
                i += step
            out.append(" ")
            i += 1
        elif text[i] == "'" and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_'!?»")) \
                and CHAR.match(text, i):
            end = CHAR.match(text, i).end()
            out.append(" " * (end - i))
            i = end
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def name_of(raw):
    """A source identifier as a declaration name, its `«»` quotes dropped."""
    return ".".join(part[1:-1] if part.startswith("«") else part for part in raw.split("."))


def declared(text):
    """Every name the source declares, fully qualified, in order of appearance."""
    source, names, scopes = strip(text), [], []  # scopes: (component or None, is_namespace)
    for line in re.finditer(r"^[ \t]*", source, re.M):
        pos = ATTRIBUTES.match(source, line.end()).end()
        modifiers = SECTION_MODIFIERS.match(source, pos)
        scope = SCOPE.match(source, modifiers.end() if modifiers else pos)
        if scope:
            kind, label = scope.group("kind"), scope.group("name")
            parts = name_of(label).split(".") if label else []
            if kind == "namespace" and parts:
                scopes.extend((part, True) for part in parts)
            elif kind == "section" and parts:
                scopes.extend((part, False) for part in parts)
            elif kind in ("section", "mutual"):
                scopes.append((None, False))
            elif kind == "end":
                del scopes[len(scopes) - min(max(len(parts), 1), len(scopes)):]
            continue
        found = DECLARATION.match(source, PREFIXES.match(source, pos).end())
        if not found:
            continue
        pos = SPACE.match(source, found.end()).end()
        if found.group("kind") == "instance":
            pos = PRIORITY.match(source, pos).end()
            if source[pos:pos + 1] in "[({⦃:":
                continue  # an anonymous instance: Lean names it, the source does not
        ident = IDENT.match(source, pos)  # stops before a universe suffix `.{u}`
        if not ident:
            continue
        name = name_of(ident.group(0))
        if name.startswith("_root_."):
            names.append(name[len("_root_."):])
        else:
            names.append(".".join([part for part, is_ns in scopes if is_ns] + [name]))
    return names


MODULE = re.compile(r"\s*module\b")


def without_module_header(challenge):
    """Tracked `.lean` files of the Git repository holding CHALLENGE whose first command is not `module`, or None
    outside a Git repository. `lakefile.lean` is exempt, as in Palomar's source requirements."""
    folder = os.path.dirname(os.path.abspath(challenge))
    try:
        top = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             check=True).stdout.strip()
        listed = subprocess.run(["git", "-C", top, "ls-files", "-z", "--", "*.lean"], capture_output=True,
                                check=True).stdout.decode("utf-8").split("\0")
    except (OSError, subprocess.CalledProcessError, UnicodeDecodeError):
        return None
    missing = []
    for path in sorted(p for p in listed if p and os.path.basename(p) != "lakefile.lean"):
        try:
            with open(os.path.join(top, path), encoding="utf-8") as handle:
                text = handle.read()
        except (OSError, UnicodeDecodeError):
            continue  # a deleted or unreadable file is not this check's business
        if not MODULE.match(strip(text)):
            missing.append(path)
    return missing


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("challenge", help="the Challenge's Lean source")
    parser.add_argument("config", help="comparator.json")
    args = parser.parse_args()
    try:
        with open(args.challenge, encoding="utf-8") as handle:
            text = handle.read()
        with open(args.config, encoding="utf-8") as handle:
            config = json.load(handle)
        selected = [str(n) for key in ("theorem_names", "definition_names") for n in config.get(key) or []]
    except (OSError, UnicodeDecodeError, ValueError, AttributeError, TypeError) as error:
        print(f"challenge_anchors: cannot read the input: {error}", file=sys.stderr)
        return 2
    anchors = set(declared(text))
    missing = [n for n in selected if n not in anchors]
    status = 0
    if not missing:
        print(f"challenge_anchors: all {len(selected)} selected names have a declaration line in {args.challenge}")
    else:
        print(f"challenge_anchors: {len(missing)} of {len(selected)} selected names have no declaration line in "
              f"{args.challenge}:")
        for name in missing:
            print(f"  {name}" + ("  (auto-generated)" if GENERATED.search(name) else ""))
        status = 1
    headerless = without_module_header(args.challenge)
    if headerless:
        print(f"challenge_anchors: {len(headerless)} tracked Lean file(s) do not begin with the `module` header "
              f"(Palomar's source requirement):")
        for path in headerless:
            print(f"  {path}")
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())

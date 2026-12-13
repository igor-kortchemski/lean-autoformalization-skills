#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Scan what a Git repository would publish for private drafts, home paths, private terms and commit addresses.

Run it before the first push of a public repository, before each later push, and before Palomar intake (with
`--ref` the intake commit): Palomar keeps the whole ancestry of a registered commit. It reads:
- the published history, the ancestry of REF (default HEAD): the name of every file a commit touches, every
  added line (`git log -p`, and the lines a merge adds), the commit messages, and the author and committer
  addresses;
- when REF is the checked-out commit, the working tree's tracked and untracked files that are not ignored,
  reported apart: they would be published if committed (for another REF it says the tree was not scanned).
It reports each finding once, with `commit:path:line`:
- the private drafts of `lean-workflow` and `lean-book`, by file name: `MANUSCRIPT_CORRECTIONS.md`, the
  erratum (`ERRATUM.tex`, its PDF and build files), `CITED_WORKS_ERRATA.md`, and any file whose name contains
  "errata", "erratum", "corrigendum" or "corrigenda" (a book's errata register, a corrigendum), unless passed
  with `--allow` (only when `AGENTS.md` records the decision to publish it). The skills' templates are not drafts: file names are not checked inside an
  installed skill copy (`.agents/skills/`, `.claude/skills/`) or the package's `skills/lean-workflow/assets/`
  and `skills/lean-book/assets/`, whose content is still scanned like any other file;
- home paths, `/Users/<name>` and `/home/<name>`;
- the private terms of the terms file, case-insensitive, as whole words, in the lines, the file names and the
  commit messages (prefer distinctive terms: a short word such as `math` also matches "Math." in journal
  abbreviations);
- commit addresses that are empty, or neither noreply (GitHub's, Anthropic's) nor allowed in the terms file.
The terms file (default ~/.config/lean-orchestrator/publication-terms.txt, kept outside every repository) holds
one private term per line (worker account labels, machine and organization names, words such as "USD"),
`address: <email>` lines for the allowed commit addresses, `#` comments and blank lines.

It does not read other branches, tags or stashes, or the content of binary files; it judges no mathematics and
changes nothing. Exit codes: 1 on a finding in the published history (a history finding needs a fresh history,
not a tree edit), 2 when the scan is incomplete (a shallow clone, no terms file, an unknown REF, not a Git
repository, a Git command that failed, as in a damaged or partial clone), 0 otherwise. Standard library only.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

TERMS = "~/.config/lean-orchestrator/publication-terms.txt"
NOREPLY = re.compile(r"[^@\s]+@users\.noreply\.github\.com|noreply@github\.com|noreply@anthropic\.com", re.I)
HOME = re.compile(r"(?<![\w.-])/(?:Users|home)/[\w.-]+")  # not inside a URL path such as example.org/home/x
DRAFT = re.compile(r"(?:^|/)MANUSCRIPT_CORRECTIONS\.md$|(?:errat(?:a|um)|corrigend(?:um|a))[^/]*$", re.I)
# The skills' templates bear the drafts' names: an installed copy, or the package's own assets.
TEMPLATES = re.compile(r"(?:^|/)(?:\.agents/skills|\.claude/skills|skills/lean-workflow/assets|"
                       r"skills/lean-book/assets)/")
SHOWN = 40  # findings printed per section; --json gives them all


def git(repo, *args):
    """Git's output, or None when it fails."""
    try:
        done = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def read_terms(path):
    """(private terms, allowed addresses) of the terms file, or None when it cannot be read."""
    try:
        lines = Path(path).expanduser().read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    terms, addresses = [], set()
    for line in (raw.strip() for raw in lines):
        if line.lower().startswith("address:"):
            addresses.add(line.split(":", 1)[1].strip().lower())
        elif line and not line.startswith("#"):
            terms.append(line)
    return terms, addresses


def term_pattern(terms):
    """One case-insensitive pattern for the terms, each as a whole word (so "art" does not match "partial")."""
    parts = [(r"(?<![^\W_])" if t[0].isalnum() else "") + re.escape(t) + (r"(?![^\W_])" if t[-1].isalnum() else "")
             for t in terms]
    return re.compile("|".join(parts), re.I) if parts else None


def in_text(text, terms):
    """(kind, match) for each home path and private term of TEXT."""
    found = [("home path", m.group(0)) for m in HOME.finditer(text)]
    return found + ([("private term", m.group(0)) for m in terms.finditer(text)] if terms else [])


def draft(path, allow):
    private = DRAFT.search(path) and not TEMPLATES.search(path) and path not in allow
    return [("private draft", "by its file name")] if private else []


def in_name(path, terms):
    """Findings in a file name: a published path is as public as the file's lines."""
    return [(f"{kind} in a file name", match) for kind, match in in_text(path, terms)]


def history(repo, ref, terms, addresses, allow, incomplete):
    """Findings (kind, where, match) in the ancestry of REF; a Git command that fails is added to INCOMPLETE."""
    findings, seen, paths = [], set(), set()
    log = git(repo, "log", "-z", "--no-show-signature", "--format=%H%x1f%ae%x1f%ce%x1f%B", ref)
    if log is None:
        incomplete.append("`git log` failed: the commit messages and addresses were not read (a damaged or partial "
                          "clone?)")
        log = ""
    for record in filter(None, log.split("\0")):
        commit, author, committer, message = (record.lstrip("\n").split("\x1f", 3) + ["", "", ""])[:4]
        for role, address in (("author", author), ("committer", committer)):
            if not address.strip():  # an empty identity is published too, and is nobody's allowed address
                if f"<empty {role}>" not in seen:
                    seen.add(f"<empty {role}>")
                    findings.append(("commit address", commit[:12], f"{role} address empty"))
            elif address.lower() not in addresses | seen and not NOREPLY.fullmatch(address):
                seen.add(address.lower())
                findings.append(("commit address", commit[:12], f"{role} {address}"))
        findings += [(kind, f"{commit[:12]}:(message)", match) for kind, match in in_text(message, terms)]
    # Oldest first, so a draft is reported at the commit that added it.
    patch = git(repo, "log", "-p", "--cc", "--root", "--reverse", "--no-renames", "--no-color", "--no-ext-diff",
                "--no-textconv", "--no-show-signature", "--src-prefix=a/", "--dst-prefix=b/", "--format=commit %H",
                ref)
    if patch is None:
        incomplete.append("`git log -p` failed: the file names and lines of the history were not read (a damaged or "
                          "partial clone?)")
        patch = ""
    commit = path = None
    columns, number, in_hunk = 1, 0, False
    for line in patch.split("\n"):
        if line.startswith("commit "):
            commit, in_hunk = line[7:19], False
        elif line.startswith(("diff --git ", "diff --cc ", "diff --combined ")):
            names = line.split(" ", 2)[2]
            # With --no-renames both sides of `diff --git a/P b/P` name the same file.
            quoted = names.startswith('"')
            path = names if not line.startswith("diff --git") else \
                names[3:(len(names) - 1) // 2 - 1] if quoted else names[2:(len(names) - 1) // 2]
            in_hunk = False
            if path not in paths:
                paths.add(path)
                findings += [(kind, f"{commit}:{path}", match)
                             for kind, match in draft(path, allow) + in_name(path, terms)]
        elif line.startswith("@@"):
            columns, start = len(line) - len(line.lstrip("@")) - 1, re.search(r" \+(\d+)", line)
            number, in_hunk = int(start.group(1)) if start else 0, True
        elif in_hunk and not line.startswith("\\"):
            prefix = line[:columns]
            if "-" in prefix:
                continue
            if prefix == "+" * columns:  # new against every parent
                findings += [(kind, f"{commit}:{path}:{number}", match) for kind, match in in_text(line, terms)]
            number += 1
    return findings


def tree(repo, terms, allow, incomplete):
    """Findings in the tracked and untracked files that are not ignored; a failed listing goes to INCOMPLETE."""
    findings = []
    listed = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is None:
        incomplete.append("`git ls-files` failed: the working tree was not scanned")
        return findings
    for path in sorted(set(filter(None, listed.split("\0")))):
        findings += [(kind, path, match) for kind, match in draft(path, allow) + in_name(path, terms)]
        file = Path(repo) / path
        try:  # a symbolic link publishes its target's path, not the file it points to
            data = os.readlink(file).encode() if file.is_symlink() else file.read_bytes()
        except OSError:
            continue  # deleted, or not a file
        if b"\0" not in data:  # text only
            for number, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
                findings += [(kind, f"{path}:{number}", match) for kind, match in in_text(line, terms)]
    return findings


def scan(args):
    report = {"repository": str(Path(args.repo).resolve()), "ref": args.ref, "commit": None, "terms_file":
              str(Path(args.terms).expanduser()), "history": [], "tree": [], "tree_not_scanned": None,
              "incomplete": []}
    top = (git(args.repo, "rev-parse", "--show-toplevel") or "").strip()
    if not top:
        report["incomplete"].append("not a Git repository (or no working tree): nothing scanned")
        return report
    report["repository"] = top
    commit = (git(top, "rev-parse", "--verify", "--quiet", f"{args.ref}^{{commit}}") or "").strip()
    if not commit:
        report["incomplete"].append(f"{args.ref} is not a commit of this repository: history not scanned")
    if (git(top, "rev-parse", "--is-shallow-repository") or "").strip() == "true":
        report["incomplete"].append("shallow clone: the older history is missing (run `git fetch --unshallow`)")
    found = read_terms(args.terms)
    if found is None:
        report["incomplete"].append(f"NO TERMS FILE: {report['terms_file']} cannot be read, so no private term was "
                                    f"searched and only noreply addresses are allowed. Create it: one private term "
                                    f"per line, `address: <email>` for each allowed commit address")
    terms, addresses = found or ([], set())
    pattern, allow = term_pattern(terms), {a.removeprefix("./") for a in args.allow}
    report["commit"] = commit or None

    def once(findings):  # the same kind, place and match once, in order
        return [dict(zip(("kind", "where", "match"), f)) for f in dict.fromkeys(findings)]
    if commit:
        report["history"] = once(history(top, commit, pattern, addresses, allow, report["incomplete"]))
    head = (git(top, "rev-parse", "--verify", "--quiet", "HEAD^{commit}") or "").strip()
    if commit and commit == head:
        report["tree"] = once(tree(top, pattern, allow, report["incomplete"]))
    else:
        report["tree_not_scanned"] = f"{args.ref} is not the checked-out commit"
    return report


def show(report):
    print(f"Publication scan of {report['repository']} at {report['ref']}"
          + (f" ({report['commit'][:12]})" if report["commit"] else ""))
    for key, title in (("history", "Published history (the ancestry of the ref)"),
                       ("tree", "Working tree (would be published if committed)")):
        if key == "tree" and report.get("tree_not_scanned"):
            print(f"Working tree: not scanned, because {report['tree_not_scanned']}")
            continue
        found = report[key]
        print(f"{title}: {len(found)} findings" if found else f"{title}: nothing found")
        for f in found[:SHOWN]:
            print(f"  {f['kind']}: {f['where']}: {f['match']}")
        if len(found) > SHOWN:
            print(f"  ... and {len(found) - SHOWN} more (--json lists them all)")
    for problem in report["incomplete"]:
        print(f"INCOMPLETE: {problem}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", nargs="?", default=".", help="the repository (default: the current directory)")
    parser.add_argument("--ref", default="HEAD", help="the commit to publish (default HEAD; for Palomar, the intake "
                                                      "commit)")
    parser.add_argument("--terms", default=TERMS, help=f"the private terms and allowed addresses (default {TERMS})")
    parser.add_argument("--allow", action="append", default=[], metavar="PATH",
                        help="a draft, by its path in the repository, that AGENTS.md decides to publish (repeatable)")
    parser.add_argument("--json", action="store_true", help="print the findings as JSON")
    args = parser.parse_args()
    report = scan(args)
    code = 1 if report["history"] else 2 if report["incomplete"] else 0
    verdict = ("FAIL: the published history has findings. A history finding needs a fresh history (a new "
               "repository, or the history rewritten before anything is pushed or registered), not a tree edit"
               if code == 1 else "INCOMPLETE: the scan did not cover everything; publish nothing until it does"
               if code == 2 else "PASS: nothing found in the published history"
               + (" (the working tree has findings: see above)" if report["tree"] else ""))
    if args.json:
        print(json.dumps({**report, "exit": code, "verdict": verdict}, indent=1))
    else:
        show(report)
        print(verdict)
    return code


if __name__ == "__main__":
    sys.exit(main())

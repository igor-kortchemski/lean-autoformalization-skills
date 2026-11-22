#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Git pre-push hook: run the publication scan on every commit a push would publish.

Install it once, when publication is planned, as the repository's `pre-push` hook: a symbolic link to this
file, which then finds `publication_scan.py` beside it, or a copy, which looks for the scan in the project's
installed skills (`.claude/skills/` or `.agents/skills/`):

    ln -s "$PWD/.claude/skills/lean-publication/scripts/pre_push.py" .git/hooks/pre-push

For each pushed commit it runs `publication_scan.py --ref <commit>`, and refuses the push (exit 1) when a scan
does not pass: a finding in the published history (scan exit 1) or an incomplete scan (exit 2: a shallow
clone, no terms file). A deletion publishes nothing and is not scanned. A private remote that may hold drafts
is exempted once by the user with `git config remote.<name>.leanPublicationScan false`; another terms file is
named with `git config lean.publicationTerms <path>`. Bypassing the hook (`git push --no-verify`) is the
user's own decision; agents never do it. Standard library only.
"""
from pathlib import Path
import subprocess
import sys


def git(*args):
    found = subprocess.run(["git", *args], capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else None


def scanner():
    """The publication scan: beside this file (a linked hook), else in the project's installed skills."""
    beside = Path(__file__).resolve().parent / "publication_scan.py"
    if beside.is_file():
        return beside
    top = Path(git("rev-parse", "--show-toplevel") or ".")
    for base in (".claude/skills", ".agents/skills"):
        path = top / base / "lean-publication" / "scripts" / "publication_scan.py"
        if path.is_file():
            return path
    return None


def main():
    remote = sys.argv[1] if len(sys.argv) > 1 else ""
    if remote and git("config", "--bool", f"remote.{remote}.leanPublicationScan") == "false":
        return 0
    commits = []
    for line in sys.stdin:  # <local ref> <local commit> <remote ref> <remote commit>
        parts = line.split()
        if len(parts) == 4 and set(parts[1]) != {"0"} and parts[1] not in commits:
            commits.append(parts[1])
    if not commits:
        return 0
    scan = scanner()
    if scan is None:
        print("pre-push: lean-publication's publication_scan.py not found: push refused", file=sys.stderr)
        return 1
    terms = git("config", "lean.publicationTerms")
    failed = []
    for commit in commits:
        code = subprocess.run([sys.executable, "-I", str(scan), "--ref", commit]
                              + (["--terms", terms] if terms else []), stdout=sys.stderr).returncode
        if code:
            failed.append(f"{commit[:12]} (scan exit {code})")
    if failed:
        print(f"pre-push: the publication scan did not pass for {', '.join(failed)}: push refused. Fix the "
              f"findings (a history finding needs a fresh history), or exempt a private remote with "
              f"`git config remote.{remote or '<name>'}.leanPublicationScan false`.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

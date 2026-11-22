#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Regression cases of the text comparison tools, without a model, a network or a Lean build.

`lean-statement-audit`'s `source_diff.py` compares two versions of a paper's LaTeX source: a copy changed only
in comments and blanks is unchanged; a changed statement is `text changed`, with its word diff and line map;
a theorem moved to another section is `moved`; a lemma added and one removed; the numbering of
`\\newtheorem{lemma}[theorem]{Lemma}`, beside a definition with its own counter and a starred environment
outside the numbering; a labelled `align` (and a tagged `\\[ ... \\]`); included files and an unreadable file.
`lean-workflow`'s `code_only_diff.py`, on throwaway Git repositories: a docstring and comment rewrite passes,
a changed term fails, `--` inside a string is code, nested block comments, an added docstring and the doc
comment of `#guard_msgs`, layout, added and deleted files, and an unknown ref.
Every file it writes is under a temporary directory.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
SKILLS = Path(__file__).resolve().parents[1] / "skills"
SOURCE_DIFF = SKILLS / "lean-statement-audit" / "scripts" / "source_diff.py"
CODE_ONLY_DIFF = SKILLS / "lean-workflow" / "scripts" / "code_only_diff.py"
# Git without the user's configuration, so signing, hooks or prefixes set there change nothing.
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "test",
           "GIT_COMMITTER_EMAIL": "t@example.org"}
RESULTS = []


def case(function):
    try:
        function()
        RESULTS.append((function.__name__, None))
    except Exception as error:  # report every case, keep going
        RESULTS.append((function.__name__, f"{type(error).__name__}: {error}"))
    return function


def run(*args, cwd=None):
    # Never the caller's stdin: a command run in the background can hold it open forever.
    return subprocess.run(args, capture_output=True, text=True, env=GIT_ENV, cwd=cwd, stdin=subprocess.DEVNULL,
                          timeout=120)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


# lean-statement-audit's source_diff.py

PAPER = r"""\documentclass{amsart}
\newtheorem{theorem}{Theorem}[section]
\newtheorem{lemma}[theorem]{Lemma}
\newtheorem{definition}{Definition}
\newtheorem*{theorem*}{Theorem}
\begin{document}
\title{A paper}
\maketitle
\section{Setting}
\begin{definition}\label{def:smooth}
A function $f$ is smooth when all its derivatives exist.
\end{definition}
\begin{lemma}\label{lem:diff}
Let $f$ be differentiable at $1$.
Then $f$ is continuous at $1$.
\end{lemma}
\begin{lemma}
Every constant function is smooth.
\end{lemma}
\section{Main result}
\begin{theorem}[Main]\label{thm:main}
If $f$ is smooth, then $f(1) = f(1)$.
\end{theorem}
\begin{align}
a &= b \label{eq:ab}\\
c &= d \nonumber\\
e &= f \label{eq:ef}
\end{align}
\begin{equation*}
x = y
\end{equation*}
\[
  w = z \tag{$\star$}\label{eq:star}
\]
\end{document}
"""
CONSTANT = "\\begin{lemma}\nEvery constant function is smooth.\n\\end{lemma}\n"


def source_diff(old, new):
    """(exit code, JSON report) of source_diff.py on two texts."""
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "old.tex").write_text(old)
        Path(tmp, "new.tex").write_text(new)
        found = run(sys.executable, "-I", "-B", str(SOURCE_DIFF), f"{tmp}/old.tex", f"{tmp}/new.tex", "--json")
    try:
        return found.returncode, json.loads(found.stdout)
    except ValueError:
        raise AssertionError(found.stdout + found.stderr)


def result(report, label=None, text=None):
    """The one result whose statement has LABEL, or whose text contains TEXT."""
    found = [r for r in report["results"] for item in (r["new"] or r["old"],)
             if (label and item["label"] == label) or (text and text in item["text"])]
    check(len(found) == 1, f"{len(found)} results for {label or text}: {report['results']}")
    return found[0]


def statuses(report):
    return {(r["new"] or r["old"])["label"] or (r["new"] or r["old"])["text"][:20]: r["status"]
            for r in report["results"]}


def line_of(text, needle):
    return next(number for number, line in enumerate(text.splitlines(), 1) if needle in line)


@case
def source_diff_comments_and_blanks_only_is_unchanged():
    new = (PAPER.replace("\\maketitle\n", "\\maketitle\n% a comment on its own line\n\n")
           .replace("Let $f$ be differentiable at $1$.\nThen", "Let   $f$ be  differentiable at $1$. Then")
           .replace("continuous at $1$.", "continuous % a comment inside\n   at $1$.")
           .replace("If $f$ is smooth,", "If $f$ is smooth, % 50% of the time\n"))
    code, report = source_diff(PAPER, new)
    check(code == 0 and report["summary"]["unchanged"] == len(report["results"]) == 6, report["summary"])
    check(report["verdict"].startswith("UNCHANGED"), report["verdict"])
    main = result(report, label="thm:main")
    check(main["old"]["lines"] == [21, 23] and main["new"]["lines"] == [23, 26], main)


@case
def source_diff_changed_statement_with_its_line_map():
    """The evidence of a past campaign: 'differentiable at 1' became 'near 1', two lines above it added."""
    new = (PAPER.replace("\\maketitle\n", "\\maketitle\nA new paragraph\nof two lines.\n")
           .replace("differentiable at $1$", "differentiable near $1$"))
    code, report = source_diff(PAPER, new)
    lemma = result(report, label="lem:diff")
    check(code == 1 and lemma["status"] == ["text changed"] and lemma["matched_by"] == "label", lemma)
    check(any("[-at-] {+near+}" in hunk for hunk in lemma["diff"]), lemma["diff"])
    start = line_of(PAPER, "\\label{lem:diff}")
    check(lemma["old"]["lines"] == [start, start + 3] and lemma["new"]["lines"] == [start + 2, start + 5], lemma)
    check({"old": [start, start + 3], "new": [start + 2, start + 5], "environment": "lemma", "label": "lem:diff",
           "status": ["text changed"]} in report["line_map"], report["line_map"])
    others = {k: v for k, v in statuses(report).items() if k != "lem:diff"}
    check(set(map(tuple, others.values())) == {("unchanged",)}, others)


@case
def source_diff_theorem_moved_to_another_section():
    new = PAPER.replace(CONSTANT, "").replace("\\end{theorem}\n", "\\end{theorem}\n" + CONSTANT)
    code, report = source_diff(PAPER, new)
    moved = result(report, text="Every constant function")
    check(code == 1 and moved["status"] == ["moved"] and moved["matched_by"] == "order", moved)
    check(moved["old"]["section"] == 1 and moved["new"]["section"] == 2, moved)
    check(moved["old"]["number"] == "1.2" and moved["new"]["number"] == "2.2", moved)
    check(result(report, label="thm:main")["status"] == ["unchanged"], report["results"])


@case
def source_diff_added_and_removed_lemmas():
    removed = "\\begin{lemma}\\label{lem:diff}\nLet $f$ be differentiable at $1$.\nThen $f$ is continuous at $1$.\n" \
              "\\end{lemma}\n"
    added = "\\begin{lemma}\\label{lem:poly}\nEvery polynomial is smooth.\n\\end{lemma}\n"
    new = PAPER.replace(removed, "").replace("\\section{Main result}\n", "\\section{Main result}\n" + added)
    code, report = source_diff(PAPER, new)
    got = statuses(report)
    check(code == 1 and got["lem:diff"] == ["removed"] and got["lem:poly"] == ["added"], got)
    # Lemmas share the theorem counter: one fewer in section 1, one more before the theorem in section 2.
    check(got["thm:main"] == ["moved"] and result(report, label="thm:main")["new"]["number"] == "2.2", got)
    check(result(report, text="Every constant")["new"]["number"] == "1.1", report["results"])
    check(got["def:smooth"] == ["unchanged"] and report["summary"]["added"] == report["summary"]["removed"] == 1,
          report["summary"])


@case
def source_diff_shared_counter_and_starred_environment():
    """`\\newtheorem{lemma}[theorem]` numbering; a definition has its own counter; a starred one has none."""
    code, report = source_diff(PAPER, PAPER)
    numbers = {(r["new"]["label"] or r["new"]["text"][:14]): r["new"]["number"] for r in report["results"]}
    check(code == 0 and numbers == {"def:smooth": "1", "lem:diff": "1.1", "Every constant": "1.2",
                                    "thm:main": "2.1", "eq:ab": "1, 2", "eq:star": "$\\star$"}, numbers)
    inserted = ("\\begin{theorem*}\nA restated theorem.\n\\end{theorem*}\n"
                "\\begin{definition}\nA new definition.\n\\end{definition}\n")
    new = PAPER.replace("\\section{Setting}\n", "\\section{Setting}\n" + inserted)
    code, report = source_diff(PAPER, new)
    got = statuses(report)
    check(code == 1 and got["lem:diff"] == got["Every constant funct"] == got["thm:main"] == ["unchanged"], got)
    check(got["def:smooth"] == ["moved"] and result(report, label="def:smooth")["moved"] == ["number 1 -> 2"], got)
    starred = result(report, text="A restated theorem")
    check(starred["status"] == ["added"] and starred["new"]["number"] is None, starred)
    check(got["A new definition."] == ["added"], got)


@case
def source_diff_labelled_align_display():
    code, report = source_diff(PAPER, PAPER.replace("e &= f", "e &= g"))
    align = result(report, label="eq:ab")
    check(code == 1 and align["status"] == ["text changed"] and align["new"]["labels"] == ["eq:ab", "eq:ef"], align)
    check(any("[-f-] {+g+}" in hunk for hunk in align["diff"]), align["diff"])
    check(not any(r["new"]["environment"] == "equation*" for r in report["results"]), "an unlabelled display")
    # An unlabelled numbered equation before it shifts its numbers: it is listed as moved, itself not listed.
    new = PAPER.replace("\\begin{align}", "\\begin{equation}\nz = 0\n\\end{equation}\n\\begin{align}")
    code, report = source_diff(PAPER, new)
    align = result(report, label="eq:ab")
    check(code == 1 and align["status"] == ["moved"] and align["moved"] == ["number 1, 2 -> 2, 3"], align)
    check(len(report["results"]) == 6, [r["new"]["environment"] for r in report["results"]])


@case
def source_diff_includes_and_unreadable_file():
    paper = PAPER.replace("\\maketitle\n", "\\maketitle\n\\input{sections/intro}\n")
    code, report = source_diff(paper, paper)
    check(code == 0 and report["new"]["includes"] == [{"line": 9, "command": "\\input{sections/intro}"}], report["new"])
    code, report = source_diff(paper, paper.replace("sections/intro", "sections/intro2"))
    check(code == 1 and report["includes_differ"], report["summary"])
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "old.tex").write_text(PAPER)
        found = run(sys.executable, "-I", "-B", str(SOURCE_DIFF), f"{tmp}/old.tex", f"{tmp}/missing.tex")
    check(found.returncode == 2 and "cannot read" in found.stdout, found.stdout + found.stderr)


# lean-workflow's code_only_diff.py, on throwaway repositories

LEAN = """/-! # Basic facts

Module documentation. -/

namespace Demo

/-- The answer. -/
def answer : Nat := 42 -- the usual one

/- A block comment /- with a nested one -/ that goes on. -/
theorem answer_pos : 0 < answer := by
  decide

def greeting : String := "hello -- not a comment"

def quote : Char := '"' -- a quote character

/-- info: 42 -/
#guard_msgs in
#eval answer

end Demo
"""


def repository(tmp, files):
    """A repository in TMP with FILES committed."""
    repo = Path(tmp, "repo")
    done = run("git", "init", "-q", "-b", "main", str(repo))
    check(done.returncode == 0, done.stderr)
    for name, text in files.items():
        repo.joinpath(name).write_text(text)
    for command in (("add", "-A"), ("commit", "-q", "-m", "start")):
        done = run("git", "-C", str(repo), *command)
        check(done.returncode == 0, done.stderr)
    return repo


def code_only_diff(repo, *args):
    """(exit code, JSON report) of code_only_diff.py run in REPO."""
    found = run(sys.executable, "-I", "-B", str(CODE_ONLY_DIFF), "--json", *args, cwd=repo)
    try:
        return found.returncode, json.loads(found.stdout)
    except ValueError:
        raise AssertionError(found.stdout + found.stderr)


def edited(repo, text):
    repo.joinpath("Demo.lean").write_text(text)
    return code_only_diff(repo)


@case
def code_only_diff_docstring_and_comment_rewrite_passes():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        code, report = code_only_diff(repo)
        check(code == 0 and report["files"] == {}, report)  # nothing changed
        new = (LEAN.replace("/-! # Basic facts\n\nModule documentation. -/",
                            "/-! # Basic facts\n\nThe module documentation,\nrewritten over three lines. -/")
               .replace("/-- The answer. -/", "/--\nThe answer to the question,\nnow longer.\n-/")
               .replace("-- the usual one", "-- the classic choice")
               .replace("-- a quote character", "-- a double quote")
               .replace("namespace Demo\n", "namespace Demo\n-- a new comment line\n\n"))
        code, report = edited(repo, new)
        check(code == 0 and report["files"] == {"Demo.lean": {"status": "identical"}}, report)
        check(report["verdict"].startswith("PASS") and "cannot alter any declaration" in report["verdict"], report)


@case
def code_only_diff_changed_term_fails():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        code, report = edited(repo, LEAN.replace(":= 42 -- the usual one", ":= 43 -- the usual one"))
        found = report["files"]["Demo.lean"]
        check(code == 1 and found["status"] == "code changed" and found["line"] == 8 and found["column"] == 22,
              found)
        check(found["old"] == "def answer : Nat := 42 -- the usual one" and "43" in found["new"], found)


@case
def code_only_diff_dashes_in_a_string_are_code():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        code, report = edited(repo, LEAN.replace("-- not a comment", "-- changed text"))
        found = report["files"]["Demo.lean"]
        check(code == 1 and found["status"] == "code changed" and found["line"] == 14, found)
        # The character literal '"' opens no string: the comment after it is still a comment.
        code, report = edited(repo, LEAN.replace("'\"' -- a quote character", "'\"' -- something else"))
        check(code == 0, report)


@case
def code_only_diff_nested_block_comments():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        # The text after the inner `-/` is still inside the outer comment.
        code, report = edited(repo, LEAN.replace("that goes on. -/", "that /- nests -/ continues. -/"))
        check(code == 0, report)
        code, report = edited(repo, LEAN.replace("that goes on. -/", "that goes on. -/ -/"))
        check(code == 1 and report["files"]["Demo.lean"]["line"] == 10, report)


@case
def code_only_diff_added_docstring_and_guard_msgs():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        # A new doc comment must stand where Lean accepts one: the file must still be built.
        code, report = edited(repo, LEAN.replace("theorem answer_pos", "/-- Positive. -/\ntheorem answer_pos"))
        check(code == 1 and report["files"]["Demo.lean"]["status"] == "doc comments added, removed or moved",
              report)
        # The doc comment of #guard_msgs is the expected output, so it is code.
        code, report = edited(repo, LEAN.replace("info: 42", "info: 43"))
        check(code == 1 and report["files"]["Demo.lean"]["status"] == "code changed", report)


@case
def code_only_diff_layout_is_code():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN})
        code, report = edited(repo, LEAN.replace("  decide", "    decide"))
        check(code == 1 and report["files"]["Demo.lean"]["line"] == 12, report)
        code, report = edited(repo, LEAN.replace("  decide", "  decide   "))  # trailing blanks only
        check(code == 0, report)
        code, report = edited(repo, LEAN.replace("/- A block", "/- An unclosed /- block"))
        check(code == 1 and "not closed" in report["files"]["Demo.lean"]["problems"][0], report)


@case
def code_only_diff_added_deleted_files_paths_and_unknown_ref():
    with tempfile.TemporaryDirectory() as tmp:
        repo = repository(tmp, {"Demo.lean": LEAN, "Old.lean": "def old := 1\n", "notes.md": "Notes.\n"})
        repo.joinpath("Old.lean").unlink()
        repo.joinpath("New.lean").write_text("-- only a comment\n")
        repo.joinpath("notes.md").write_text("Changed notes.\n")
        code, report = code_only_diff(repo)
        check(code == 1 and report["files"] == {"New.lean": {"status": "added"}, "Old.lean": {"status": "deleted"}},
              report)
        code, report = code_only_diff(repo, "Demo.lean")  # a path given: compared even when unchanged
        check(code == 0 and report["files"] == {"Demo.lean": {"status": "identical"}}, report)
        code, report = code_only_diff(repo, "Missing.lean")
        check(code == 2 and "neither in the ref" in report["unreadable"][0], report)
        code, report = code_only_diff(repo, "--ref", "no-such-ref")
        check(code == 2 and "not a commit" in report["unreadable"][0], report)
        found = run(sys.executable, "-I", "-B", str(CODE_ONLY_DIFF), cwd=tmp)  # not a repository
        check(found.returncode == 2 and "not in a Git repository" in found.stdout, found.stdout + found.stderr)


def main():
    for name, error in RESULTS:
        print(f"{'PASS' if error is None else 'FAIL'} {name}" + ("" if error is None else f": {error}"))
    failed = sum(error is not None for _, error in RESULTS)
    print(f"{len(RESULTS) - failed}/{len(RESULTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

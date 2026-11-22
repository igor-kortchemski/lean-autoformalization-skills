# Package check

[`check_package.py`](check_package.py) checks local links and heading anchors,
MacDown-compatible display math, code fences, skill YAML metadata, the
frontmatter of the Claude agent definitions, the syntax of the bundled Python
scripts, and the shell syntax of the examples in the
[Codex worker guide](../skills/lean-orchestrator/references/codex-worker.md).
It uses only the Python standard library and runs `git diff --check` when the
package is a Git repository:

```sh
python3 validation/check_package.py
```

It does not execute a model, launch a worker, install skills, or build Lean.

## Regression cases of the library check

[`check_library_test.py`](check_library_test.py) copies `lean-library`'s
`check_library.py` into throwaway Lake projects (Lean only, no Mathlib, no
network) configured as the skill prescribes, and checks that a clean library
with an unimported module passes, that a `sorry` fails unless `--allow-sorry`
is given, that an added axiom always fails, and that `--names` passes on
resolving names, fails on a missing one, and reports one that depends on
`sorryAx`. It needs Elan and the Lean toolchain it names (default 4.35.0):

```sh
python3 validation/check_library_test.py
```

## Regression cases of the integration check

[`check_merge_test.py`](check_merge_test.py) runs `lean-orchestrator`'s
`merge_check.py` on throwaway Git repositories holding Lake projects (Lean only,
no Mathlib, no network): a clean change passes; added probe commands, `sorry`,
`axiom` and `native_decide` are reported, while a `sorry` already in the base
version and words inside comments and strings are not; `maxHeartbeats` without
`in` fails; names declared in two modules are reported, while `private` helpers
and names Lean generates in both are not; a changed module not built makes the
check incomplete. It needs Elan and Lean 4.35.0:

```sh
python3 validation/check_merge_test.py
```

## Regression cases of the text tools

[`check_text_tools_test.py`](check_text_tools_test.py) runs
`lean-statement-audit`'s `source_diff.py` on small LaTeX sources (unchanged
copies, a changed statement with its line map, a moved theorem, added and
removed lemmas with a shared counter, labelled displays, includes) and
`lean-workflow`'s `code_only_diff.py` on throwaway Git repositories (a
documentation rewrite passes; a changed term, `--` inside a string, a moved
docstring and a re-indentation are code changes). Standard library only:

```sh
python3 validation/check_text_tools_test.py
```

## Regression cases of the orchestrator's scripts

[`check_scripts_test.py`](check_scripts_test.py) reproduces the script defects
found by the 13 November 2026 audit, and the Open Math OS runtime 0.56.0
refusal, and checks their fixes. It covers:

- `freeze_check.py`, including its lexer on a table of fills (proof text
  passes; `local instance`, `open` or `set_option` without `in`, `#exit`, an
  unclosed comment, `theorem`, `attribute` and `end` fail; words in comments,
  strings and character literals do not count), and `record`'s refusal of a
  record inside the project or before the first build;
- `codex_worker.py`, with a stand-in `codex`, and its 45-minute default limit
  with `--provider openmathos` (an explicit `--max-minutes`, `0` included,
  wins, and the default never reaches Codex's provider options);
- `codex_worker.py`'s standard rules appended to a first brief (including the
  rules on helper names, probe commands and what counts as a failed approach): the editing
  variant, the read-only variant for the read-only sandbox, none with
  `--no-footer`, and the choice recorded in `settings.json`;
- `codex_worker.py` with a `ps` stand-in that fails: no launch when `ps` fails
  beforehand; when it fails during the run, the time limit still stops the
  worker and its group (nothing survives), and `status` and `cancel` report
  "unverified";
- `checklist_hook.py`: the profile's checklist and the plan's path printed for
  a compacted session, and exit 0 with a missing plan, an unknown option and
  input that is not JSON;
- `vm_worker.py`'s guard: it leaves its exit code; a later `wait` attaches to a
  live guard, follows the run itself when the guard died, and ignores it after a
  follow-up;
- `token_ledger.py`: a Claude worker's `outcome.json` counted once, even with a
  copy beside it, a Codex attempt skipped, a missing usage listed;
- `vm_worker.py`, with the Platform calls stubbed, including a launch never
  confirmed (`wait` stops it 10 minutes after the brief was sent, not before)
  and the time limit kept from the launch (40 minutes for an older run;
  `wait --max-minutes` overrides it);
- `node_worker.sh worktree`: the paths of `.worktree-sources` cloned into the
  new worktree, and a missing one refused;
- `node_worker.sh init` and `sync`: a remote of the node's name that leads to
  another repository refused before anything is pushed (it receives nothing),
  as is the remote `init` adds when Git rewrites its URL (`insteadOf`) and a
  second push URL beside the right one; once removed, `init` adding the right
  remote and pushing every branch;
- `node_worker.sh`, with the node emulated in a temporary directory by local
  `ssh`, `scp` and `tmux` stand-ins;
- `wave_check.py`: its count of workers from a `ps` sample, its notes on given
  readings, and stale Claude-worker readings;
- `wave_check.py`: the `claude-workers` API pools read from a stand-in
  launcher's `state`, the note sending Claude workers to them when every
  worker account is blocked or below its floor (and none while one is free),
  and a pool that has used its budget;
- `wave_check.py`: counts "unknown", and no compile place advised, when `ps`
  fails or is missing;
- `wave_check.py --plan`: an interrupted attempt and an incomplete VM run
  listed until the plan names them; an attempt finished after the plan's last
  update, and a worktree with uncommitted or untracked files, listed until the
  plan records them; no free compile place advised at the Lean-process cap;
- `freeze_check.py check --axioms`: the axiom-result parser on fake probe
  output (allowed axioms, `sorryAx`, another axiom, a missing declaration,
  incomplete output), and a FAIL without a module to import (the Lean probe
  itself needs Lake and is not run);
- `lean-publication`'s `pre_push.py` hook, through a real `git push` to a local
  bare remote: a clean history passes, a home path in history refuses the
  push, and a remote exempted by `remote.<name>.leanPublicationScan false`
  passes;
- `publication_scan.py`: an empty author and committer address reported, once
  per role;
- `publication_scan.py`: a missing object, a blob or a parent commit, makes the
  scan incomplete (exit 2) rather than a pass; a private term in a file name is
  found, in a deleted file of the history and in an untracked file;
- `lean-publication`'s `publication_scan.py`, on throwaway Git repositories: a
  home path and a private term deleted at `HEAD` but kept in history, a draft
  only in an old commit (and `--allow`), a non-allowed address, a `$2$` line not
  flagged, an untracked file reported apart, a missing terms file and a
  directory outside Git (exit 2), and a clean repository (exit 0);
- `publication_scan.py`: the skills' templates (installed copies, the
  package's assets) not taken for drafts while a private term in them is
  still found, and a repeated home path on one line reported once;
- `publication_scan.py`: the working tree scanned only when the ref is the
  checked-out commit.

It needs no model, network or Lean build, and runs in a few seconds:

```sh
python3 validation/check_scripts_test.py
```

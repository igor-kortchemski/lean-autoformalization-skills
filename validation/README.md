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

It does not execute a model, launch a worker, install skills, or build Lean. The
Lean fixtures and dated evidence of the Codex-orchestrator edition are not
copied here; they test the skills this edition shares with it, not its
orchestration route or its changes to `lean-workflow` and `lean-statement-audit`.

## Statement audit examples

With an existing Mathlib installation, run the optional
[statement audit examples](StatementAudit.lean) from the project root.

```sh
lake env lean -DautoImplicit=false /path/to/lean-skills/validation/StatementAudit.lean
```

Inspect the printed type of `ε` and the axiom lists. Lean infers a natural
number, so there is no witness strictly between zero and one. For the set
of sizes `{1, 2}`, the file also proves that the ambient filter restricted
to the set is bottom, while the subtype filter concentrates on 2 and its
inclusion fails to tend to infinity. The five Python suites below can run
without Mathlib.

## Regression cases of the library check

[`check_library_test.py`](check_library_test.py) copies `lean-library`'s
`check_library.py` into throwaway Lake projects (Lean only, no Mathlib, no
network) configured as the skill prescribes, and checks that a clean library
with an unimported module passes, that a `sorry` fails unless `--allow-sorry`
is given, that an added axiom always fails, and that `--names` passes on
resolving names, fails on a missing one, and reports one that depends on
`sorryAx`; and that `--jobs` compiles every example, prints the outputs in file
order and names every failure, while one job stops at the first. It needs Elan
and the Lean toolchain it names (default 4.35.0):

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
check incomplete; `--strict` fails a warning (`lake build --wfail`) and, with
`--lean-option linter.missingDocs=true`, an undocumented definition; an added
pretty-printer attribute is reported, and so is an added `import all`, except in
the files an `--allow-import-all` glob names. It needs
Elan and Lean 4.35.0:

```sh
python3 validation/check_merge_test.py
```

## Regression cases of the freeze checker and the checkpoint sweep

[`check_freeze_test.py`](check_freeze_test.py) builds a throwaway Lake project
(Lean only, no Mathlib, no network) with a vendored path dependency and the
scripts installed in `.agents/skills`, as in a campaign, and takes freeze
records outside it. It checks the following cases.
- `check-many` prints, for each record, the lines `check` prints alone;
- a delaborator imported with other records changes nothing, while one placed
  in a record's own imports to hide a changed definition is caught by format 5,
  alone and in a batch, and not by format 4;
- two modules declaring the same name are checked in separate sessions;
- a changed definition, a renamed declaration and a broken module fail only
  their records;
- a theorem moved to another record's module fails;
- `check-many --axioms` builds a stale `--module` and reports `sorryAx`;
- frozen paths are stored relative, and an absolute or outside path fails;
- a name holding U+2028 is read correctly;
- a pretty-printer attribute in a helper module is reported;
- `rerecord` replaces a format 4 record from its commit, and refuses a
  worktree with changes or a record that does not pass at its commit;
- `rerecord --later`, in a second project with no printing code:
  - it is refused without `--later`;
  - it replaces two records at a later commit in one run (`--jobs 2`), keeping
    the approved hole text, and the new records pass there;
  - it never overwrites a record, and refuses an untracked `.lean` file and a
    record whose commit is not an ancestor;
  - a delaborator added at a later commit hides a change from the format 4
    record, while `--later` refuses that commit and the converted record
    fails;
  - once the printing code is gone again, it accepts;
  - in the first project, which holds a delaborator and an unexpander, it is
    refused;
- `checkpoint_sweep.py seed`, in the second project:
  - it refuses a seed sweep that is not accepted, a kept build whose commit is
    not an ancestor, a changed `lean-toolchain` or `lakefile.toml`, a kept
    worktree with an untracked file or with a process named `lean` working in
    it, a worktree that already has a `.lake`, a second seed, and a sweep whose
    run has started;
  - a seed whose copy fails (an unreadable file) leaves no `.lake`, no
    temporary folder and no `seed.json`;
  - seeded, a sweep gives the cold sweep's verdicts on the same commit: an
    unchanged record passes; a changed definition, a deleted module and a
    record importing it fail;
  - the deleted module's `.olean` is removed from the clone and kept in the
    seed, and an unchanged module is not rebuilt;
  - `valid` accepts the checkpoint merged with a plan-only commit, and refuses
    it merged with a Lean change;
- `checkpoint_sweep.py`:
  - it refuses missing, empty or inside folders, the main checkout, an
    untracked `.lean` file and a changed copy of a record;
  - it accepts two parts;
  - it binds the mode and the library command;
  - `valid` refuses an unaccepted checkpoint and any change outside the
    allowed paths (a non-ASCII Lean file, a note, a vendored README even with
    `--may-change '*.md'`, the checker), and accepts a skills update.

It needs Elan and Lean 4.35.0:

```sh
python3 validation/check_freeze_test.py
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
- `codex_worker.py` disables apps, plugins, goals and subagents on both launch
  and resume with either provider. Tests inspect the generated commands.
  Further cases use a stand-in `codex` and check the 45-minute default limit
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
- the Open Math OS floor and stop: `codex_worker.py` lets a running worker
  go on below the 5% floor (saying so once), stops it below the 2% stop or
  after three unreadable readings, and refuses a stop above the floor before
  launching anything; `vm_worker.py wait` lets a turn finish below the floor,
  interrupts it below the stop (also for a run launched with only a floor
  recorded) or below a `wait --stop-percent` override, and
  `wait --follow-up` takes no slot below the floor;
- `vm_worker.py delete`, with the Platform stubbed: refused while the chat
  runs, without a fetch, after a fetch made while it ran, for a project of
  that name the run did not create, and when the project's zip cannot be
  read back; otherwise the transcript saved to `history.json`, the zip to
  `project.zip`, and only the run's project moved to the trash, once;
  `restore`; `--unfetched` for a run abandoned without a handoff or a chat
  that never got a message; the workspace's cleanup: confirmed by a
  `CLEANUP DONE` line in the latest turn (shell output or agent text, not an
  earlier turn nor the placeholder), else one follow-up at effort low that
  confirms it, or nothing deleted (exit 10) when its turn does not or when it
  cannot be sent below the floor, and `--skip-cleanup` sending nothing;
- `vm_worker.py` on the documented Platform API, stubbed: `launch` refusing an
  effort the model does not offer before creating anything, then the order
  `model_catalog`, `project_create`, `project_training`, upload and read-back,
  `chat_create` (titled `--session`), `chat_say` with the model and effort;
  `stop` through `chat_stop` with `stop_ultramath: false`; `fetch` through
  `files_list` and `files_download`, and its missing `handoff/` folder on both
  routes; `wait --follow-up --send` sending with the model and effort and
  stopping (exit 5) a turn the chat recorded with another model; `--send`
  refused without `--follow-up` or a file. The stubs fail any case that would
  reach the network;
- `vm_worker.py` on a chat whose finished turn is followed by `reminders_paused`
  or `reminder_*` records (runtime 0.61.0): `state` reads the turn as ended (and
  an interrupted one as interrupted, a running one as running), usage.json as
  complete, `wait` sees the end when the reminder arrives between two polls, and
  `delete` accepts a fetch made before the reminders;
- `checklist_hook.py`: the profile's checklist and the plan's path printed for
  a compacted session, and exit 0 with a missing plan, an unknown option and
  input that is not JSON;
- `vm_worker.py live_slots`: a finished or interrupted turn followed by
  reminder records releases its slot, a running one keeps it;
- `checkpoint_sweep.py`: path dependencies normalized (`vendor/a/../b`, `./c`,
  one outside the project), and the stale modules of a build, those with no
  source at the commit, found with their files;
- `codex_worker.py` and the build gate: the waits a gate notes counted
  once where they overlap, an open one while its process lives; a worker that
  waits 2 s at a stand-in gate and works 2 s passes a 3-second limit, one that
  waits 5 s stops at twice the limit. The launcher keeps the waits in
  `gate-waits.jsonl`. Overlapping waits with the same PID and start second
  count only through their latest recorded poll or admission.
- `codex_worker.py`'s void result: flagged for an editing worker that changes
  nothing and answers in a few words, not for one that changes a file or
  answers at length, nor for a read-only worker or one stopped at the time
  limit;
- `lean_build.sh` with a stand-in `lake` checks the two wait notes,
  arguments containing spaces, the exit code, pause, resume and stale
  pauses. Where `flock` is available, a third build waits while two slots
  are in use, then starts after one of the first two builds is killed.
- `import_closure.py`: every form of import in a header (`public`, `meta`,
  `all`, `«»` names), comments ignored, the lakefile's `srcDir`, a library's
  `srcDir` inside the package's, and a rename in the working tree;
- `node_worker.sh snapshot`: HEAD plus the untracked and changed files of the
  target's import closure, nothing else, pushed as `snap-<task>`, the
  checkout left as it was; a second snapshot of the task and an unknown module
  refused; the worker's change, fetched, is the only difference from the
  snapshot; `fetch` refuses a fetch URL leading to another repository (C21);
  `remove` deletes the node's snapshot branch, keeps the local ref, and still
  reports a failed removal;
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
- `wave_check.py`: counts from a `ps` sample, notes on given readings, stale
  Claude-worker readings, and provider queries restricted to the selected pools;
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
  checked-out commit;
- `lean-publication`'s `challenge_anchors.py`, on small Challenge sources: a
  Challenge declaring every selected name passes (universe suffixes,
  attributes, modifiers, an instance priority, `open ... in`, definition
  names); the `_proof_1` of an anonymous instance and those of a named
  `where` instance are reported, as is a name found only in a comment, a
  docstring or a string; names are qualified through nested and dotted
  namespaces, named sections, `mutual` blocks and `_root_`, and a name
  selected in the wrong namespace is reported; an unreadable input exits 2.

The build gate cases require `flock` or GNU parallel's `sem`. The suite
runs locally without a model, network access or a Lean build.

```sh
python3 validation/check_scripts_test.py
```

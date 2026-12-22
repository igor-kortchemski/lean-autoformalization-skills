# Testing

## Version 3.2.0

- The package check and ShellCheck 0.11.0 on `lean_build.sh` passed on Linux.
  The offline script suite passed 89 cases and the text tools passed 14.
  On Lean 4.35.0 the freeze and checkpoint suite passed 64 checks, the
  library suite 12 and the merge suite 27.
- A new test ran two builds with a stand-in Lake, checked that a third
  waited, killed one build and observed the third take its slot. The test
  disabled `sem` and failed on the previous gate. With `flock` hidden,
  the launch, pause and resume checks also passed through GNU parallel's
  `sem`. The suite also checked overlapping waits with the same simulated
  PID, a launcher unable to see a queued process, and refusal to confirm
  a pause when the slot directory could not be read.
- In a separate Linux test across PID namespaces, a simulated Codex worker
  waited four seconds with a three-second budget. The launcher credited
  three extra seconds and the worker finished successfully.
- A new test checked the Codex feature flags for launch and resume with
  both providers. It failed on the previous launcher. The offline feature
  list in codex-cli 0.179.0 confirmed all five flags.
- A fresh installation ran the checklist hook and built a sample theorem
  through `lean-build`. In a definition, Lean printed the inferred type of
  `ε` in `∃ ε > 0, ε < 1` as `Nat`. The negation was proved without axioms.
- The [statement audit examples](validation/StatementAudit.lean) also passed
  on Lean 4.37.0-rc1 with [Mathlib at 9a422c5](https://github.com/leanprover-community/mathlib4/tree/9a422c5b432b4aff2bbb4f8c6a3dd49f0c778e52).
  They distinguish the two filters on the same admissible sizes and check
  the failure of growth on the subtype.
- The [metadata command](skills/lean-publication/references/requirements.md#metadata-and-mathematical-account)
  accepted the reusable preflight fixture at
  [PalomarSubmission revision c18d9ea](https://github.com/PalomarRegistry/PalomarSubmission/tree/c18d9ea8e9c24a9e334bc0e6c0900b241162ea92)
  and rejected a copy with a 10,001-character `project.description`.

These checks did not cover macOS, live model calls, remote workers,
Palomar preflight or submission.

## Version 3.1.0

- The package checker passed, including syntax checks for the scripts and
  shell examples. ShellCheck 0.11.0 reported no errors in `lean_build.sh`.
- The offline script suite passed all 86 cases, including the check that
  quota readers run only for the selected providers.
- On Lean 4.35.0, the freeze and checkpoint suite passed 64 checks, the
  library suite passed 12, and the merge suite passed 27. The text tools
  passed 14 cases.
- A fresh install in a small Lean 4.35.0 project exposed all eight skill
  directories and ran the checklist hook against a sample plan. Lake built
  the sample theorem and Lean reported that it depends on no axioms.
- This release was checked on Linux with local projects and test doubles.
  Live model, VM, SSH and Palomar operations were outside these checks.

## Version 3.0.0

What was actually checked, between 4 and 22 November 2026, mainly on one
machine: a four-core Mac, now with 32 GB of memory, Lean 4.35.0 and Mathlib
v4.35.0, Claude Code with Opus 5.5 as coordinator, Codex CLI from 0.165.0
(against which the scripts were written). From 12 November a second Mac served
as a worker node over SSH. The full dated log is unpublished; this page
summarizes it.
Nothing here certifies a project: every result a campaign produces must still
pass its own build, axiom check and audits.

Model names and quotas below are those of November 2026 and will age.

### Automatic checks

- [`validation/check_package.py`](validation/README.md) checks the package
  itself: local links and heading anchors, display math, code fences, skill
  and agent frontmatter, the syntax of the bundled scripts (and the executable
  bit of the shell scripts) and of the shell examples. It runs in CI.
- Four regression suites, described in
  [validation/README.md](validation/README.md), all pass on this release:
  - [`check_scripts_test.py`](validation/check_scripts_test.py), 48 cases, no
    model, network or Lean build: the script defects found by the audits of
    13 and 17 November, the Open Math OS runtime 0.56.0 refusal, the later
    script changes, and the defects found by two external reviews of this
    release (a worker-node remote leading to another repository, directly,
    through a second push URL or through Git's URL rewriting; a scan passing
    after a failed Git command; private terms in file names). The cases of
    the 13 November audit and of those reviews all failed on the version
    before the fixes.
  - [`check_merge_test.py`](validation/check_merge_test.py), 17 cases with
    Lean 4.35.0, for `merge_check.py`.
  - [`check_text_tools_test.py`](validation/check_text_tools_test.py),
    14 cases, for `source_diff.py` and `code_only_diff.py`.
  - [`check_library_test.py`](validation/check_library_test.py), 9 cases with
    Lean 4.35.0: a clean library passes, a `sorry` fails unless allowed, an
    added axiom always fails, an unimported module is still built, and
    `--names` holds a listed dependency theorem to the axiom allowlist.

### Scripts, tested without a model

- **`codex_worker.py`**, with stub workers in place of Codex: exit codes are
  propagated; each launch gets a fresh attempt directory; `cancel` stops the
  worker's process group, including a real Lean process started from a shell;
  a process it cannot attribute to the attempt is never signalled; the time
  limit (`--max-minutes`) stops the worker and its builds with exit 124. With a
  fake `codex`, sixteen cases of the choice between several accounts passed
  (weights, quota floors, a server block, no eligible account, a resumed
  session kept on its account).
- **`freeze_check.py`**, on small Lean projects. An early version compared
  only the text outside the proof holes, and Lean accepted this file, which
  proves a false statement from a filled hole:

  ```lean
  theorem first (x : Nat) (h : 0 < x) : 0 < x := by
    exact h
    local instance (priority := high) instLENatTriv : LE Nat := ⟨fun _ _ => True⟩

  theorem second (n : Nat) : n ≤ 0 := by
    trivial
  ```

  The check now rejects commands inside a hole and compares the elaborated
  type of each frozen declaration, and the value of every project definition
  it uses, printed with `pp.all`. Tested: legitimate multi-line proofs pass;
  injected instances, notations, `#exit`, changed hypotheses, appended
  declarations, an instance added in a helper module, and names differing only
  after a space are all reported. Its axiom gate (`check --axioms`) ran on a
  frozen record of a real book campaign: two proved declarations passed with
  the standard axioms, and an invented name made the check fail.
- **Quota readers and floors**: `codex_quota.py` against the live Codex
  `app-server` and a simulated server block; the Open Math OS floors of both
  launchers against simulated Platform API readings (launches refused below
  the floor or on an unreadable quota).
- **Refactoring of 10 November 2026**: old and new hole matching agree on
  hand-written Lean snippets and 20,000 random inputs.
- **`vm_worker.py` and runtime releases** (11 November), against a simulated
  platform (42 cases): a release that keeps IPC 6 is used, with a warning;
  another IPC version, or a missing or malformed version, stops it before
  anything is sent; a launch whose brief, model or effort the chat does not
  record as sent is interrupted, also when `wait` finishes the check; `stop`
  still interrupts after a release during a run. The launch check passed on
  the 25 chats archived from the VM trials, whose records all carried the
  fields it reads. Waking a sleeping VM was tested on a simulated platform and
  live with `runtime --wake`.
- **`node_worker.sh`**, with SSH replaced by a script: `wait` survives two
  dropped connections, exits with 69 when the node never answers, and passes
  on a worker's own exit code, 255 included. The Open Math OS key file was
  tested with dummy values (mode 600 loaded, mode 644 or a missing file
  refused).
- **`wave_check.py --plan`** on a real project found a worktree branch with
  unmerged commits that the plan did not name. **`token_ledger.py`**, on a
  real project's records, now counts the Claude worker attempts it used to
  miss.
- **`source_diff.py`** on real papers found every item of one final version
  unchanged, and reported the changes and moves between two versions of
  another. **`code_only_diff.py`** reported no false change on about 6,000
  real Lean files, Mathlib included.

### Campaign trials

On a published research paper, in copies of its Lean project:

- **One node, one Luna worker** (4 November): statement audited, approved and
  frozen; the worker proved it in 16 minutes under Codex's `workspace-write`
  sandbox; seal passed (frozen text unchanged, build, standard axioms only,
  independent Sonnet re-audit).
- **Five nodes with real dependencies** (4 November): four proved by Luna at
  `xhigh` (18 to 23 minutes each, first attempt), one by a Sonnet worker, all
  sealed. Two workers ran at once in separate worktrees with cloned `.lake`
  directories (`cp -c -R -p`; without `-p` Lake rebuilds everything). A worker
  cancelled during a build was resumed and finished. The cleanup phase replaced
  `import Mathlib` by targeted imports and roughly halved the library build.
- **Open Math OS through Codex** (5 November): three routine nodes, two by
  Kimi K3.1 Pro at `high` (about 11 minutes each) and one by DeepSeek V4.1
  Flash, all compiled at the first handoff with the frozen types and standard
  axioms.
- **Open Math OS VM** (5 and 6 November): replays of nodes already solved, from
  packages with no trace of the solution, re-verified locally. Kimi at `high`
  was the cheapest effort that succeeded on both a routine node (about
  6 minutes) and a hard node (7 holes, 16 minutes); `max` brought no gain, `low`
  sufficed for repairs. One run per cell: suggestive, not a ranking. Four VM
  workers at once fit in memory; each build took about three times as long.
  One failure mode was seen once (Kimi repeating a no-op tool call), hence the
  cost caps and the stop on repeated identical calls.

### Real campaigns

From 10 to 19 November the skills ran real campaigns: paper formalizations, a
book formalization with `lean-book`, and a library consolidation with
`lean-library`, together several hundred Codex, VM and Claude worker attempts.
Background Claude workers ran through a separate launcher, not included here.
What changed the skills:

- **Campaigns side by side** (10 and 11 November): three campaigns with
  overlapping workers on the four-core Mac. With up to 5 workers compiling
  Lean, their Lean commands kept their speed (within about 15%); with 7, they
  took 1.3 to 4 times longer. A Kimi worker spent about half its time in Lean
  commands. Hence the cap of 5 compiling workers per machine.
- **A paper campaign's review** (11 November): a Comparator Challenge built at
  the end met its mismatches one at a time, all about statements and
  definitions that existed at the freeze, hence the draft Challenge before the
  freeze. Only two Codex attempts in about 100 reached the 45-minute limit;
  both had made progress and were finished by a resume, hence one resume at
  the same cap.
- **A book formalization** (13 November): Kimi sealed nodes written by
  GPT 6 Astra and Claude and read statements back; on the VM, Kimi proved five
  of seven items of a hard node. Two hard-node VM runs reached their
  60-million-token cap in about 40 minutes before copying anything to
  `handoff/`; a follow-up recovered the files, hence the interim copies. The
  book's earlier PDF conversion, in which a mechanical glyph diff caught most
  of a vision model's silent symbol changes and reading the page caught the
  rest, shaped
  [source-conversion.md](skills/lean-book/references/source-conversion.md).
- **Runtime 0.56.0 in live use** (13 November): `runtime`, `status` and `stop`
  on a run left unwatched since the change; then a minimal launch whose launch
  check passed, a `wait` to the end, and a `fetch` whose file matched the
  SHA-256 the agent printed.
- **Worker node** (12 and 13 November), a second Mac over SSH:
  `node_worker.sh` ran each step on a real project (`init` on a throwaway
  one); a worktree's `.lake` cloned in about 45 s with no disk space; a Codex
  launch stopped at the quota
  floor on a live reading (exit 75, nothing launched). Astra workers then ran
  there and their proofs were merged; a Claude worker logged in from an SSH
  session ran there too. `wait` reconnected after its SSH connection was killed
  during a run. A build benchmark set the node's gate: three builds at once
  gave 2.2 times the throughput of one, four gave 2.5, six fell back; threads
  beyond two per build changed little, and memory was never the limit.
- **Close notes of three campaigns** (18 and 19 November): VM runs on hard
  nodes hit their caps within about 15 minutes or came back partial and were
  finished by Sol, and one unfollowed VM run overran its cap (hence the smaller
  VM role and the guard); stray probe commands and name clashes appeared at
  integration (hence `merge_check.py`); two Kimi workers stopped before trying
  an approach in Lean; paper versions were compared by hand (hence
  `source_diff.py`).

### Publication

- **READMEs** (11 November): nine READMEs of paper formalizations were
  compared; the two shortest read best, and the outline in
  [github.md](skills/lean-publication/references/github.md) follows them.
- **Cleanup of public repositories** (12 November): rewritten READMEs fit in
  about 120 lines. Some said the result was not registered when the registry
  held it, hence reading the live registry. Palomar keeps public the history
  behind a registered commit, hence the history review before intake.
- **`publication_scan.py`**, tried on a library repository, had three defects
  fixed before release (templates taken for drafts, a working tree scanned
  against another ref, repeated findings). Two short terms of a terms file
  matched unrelated text, hence the advice to use distinctive terms. A
  publication candidate had commits with empty addresses, which the scan now
  reports.

### Library and book skills

`check_library.py` was run on small module-system and non-module projects:
every module built, including an unimported one; a public theorem resting on a
`private` lemma closed by `sorry` failed the axiom audit, as did an unused
`axiom`. `lean-library` and `lean-book` were audited twice, read-only, then
used in the library consolidation and the book formalization above.

### Lean Beam (optional)

A pilot of Lean Beam 0.2.0 on a built project of 83 modules: after a first
call of 23 to 42 seconds per file, probes took 0.04 to 0.27 seconds, against
15 to 45 seconds for a temporary file; about 1 GB per open document plus
1.2 GB for the server; compiled files unchanged after Beam stopped. Read-back
text matches a temporary probe only from a module that opens nothing, which is
why the profile asks for one. Beam also ran inside Codex's sandbox with a
loopback-only network profile; one measured pair with a Kimi worker was
inconclusive, and background workers still do not use it.

### Audits

The package went through several independent read-only audits (Claude
reviewers, Codex, and one review on Open Math OS), among them an audit for
over-engineering that shortened the coordinator's instructions from about
9,300 to about 4,200 words without removing a safeguard. Later audits, on
13 and 17 November, by parallel Claude reviews and an independent Codex review,
found the script defects that `check_scripts_test.py` reproduces; a read-only
Claude worker checked the removal of repeated rules for lost ones.
Every finding of high or medium severity was checked before being fixed.

### Not yet tested

- A Palomar submission, and a new registration following the history review.
- The caps at their limits within one campaign (4 compiling Codex workers
  through a wave, a heavy build while another campaign runs, native subagents
  at their cap), and on a machine other than a four-core Mac.
- The GPT 6.2 models' efforts, set for the previous models and not measured
  again.
- The loss of the coordinator's session while workers run.
- `merge_check.py` and the pre-push hook in a campaign (tested on throwaway
  repositories only); the VM guard and interim `handoff/` copies in a live run
  that reaches its cap; a runtime release with another IPC version (simulated
  only).
- The hidden-content checks of an audit, the unused-hypothesis linter at
  sealing, and the corrections deliverable drafted from real errors.
- `source-conversion.md` on a new book, and its acceptance gate on a released
  region.
- A Kimi worker running on a worker node, a Linux node, an outage longer than
  `wait`'s window, and a node that restarts during a run.
- Background Claude workers with a launcher other than the one used here.

Refine the skills from observed failures, not hypothetical cases.

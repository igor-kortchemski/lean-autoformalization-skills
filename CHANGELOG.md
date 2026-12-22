# Changelog

What was tested is summarized in [TESTING.md](TESTING.md); the history of the
adaptation is in [ATTRIBUTION.md](ATTRIBUTION.md).

## 3.2.0 — 22 December 2026

- Check the inferred types of bounded variables during statement audits
  and blind read-backs. For limits along admissible sizes, check that
  arbitrarily large sizes exist when the source requires them.
- Use `flock` for `lean-build` where available so builds in separate PID
  namespaces can share slots and release them after forced stops. The
  launcher credits wait times from the recorded polls across namespaces. GNU
  parallel's `sem` remains available for systems with a shared PID namespace.
  Drain the gate before replacing a separate installation.
- Disable apps, plugins and goals on both new and resumed Codex workers.
  Check CLI compatibility and review separately configured MCP servers
  before launch.
- Before Palomar preflight, validate the final metadata with the pinned
  pipeline and compare the public claims with the selected declarations and
  proof dependencies. Handle wording fixes and changes to the mathematics
  separately after Palomar review.

The package check and all five regression suites passed on Linux.
See [testing details](TESTING.md#version-320) for checks and limitations.

## 3.1.0 — 13 December 2026

- Start campaigns with Claude Code, native subagents and local builds. An
  optional Codex worker supports bounded proof tasks and independent reviews.
  Additional providers, multiple accounts and SSH workers have opt-in setup.
- Recheck frozen declarations and their dependencies in groups, retain the
  evidence for accepted checkpoints, and run a strict merge check before
  landing worker changes.
- Check degenerate cases during statement review. Library checks can compile
  example files in parallel and report every failure.
- Check Comparator Challenge source anchors and document the intake checks
  for artifact size, publication history and allowed dependencies.

The package check and all five regression suites passed on Linux. A fresh
installation passed the checklist hook and a Lean 4.35.0 build. See
[testing details](TESTING.md#version-310) for coverage and limitations.

## 3.0.0 — 22 November 2026

Real campaigns since 2.1.0 (paper formalizations, a book formalization, a
library consolidation) shaped this release. Skills of the same name changed
substantially: read the [README](README.md) again before replacing a 2.x
installation, and keep one edition per discovery location.

### Upgrade notes

- **Templates moved.** `FORMALIZATION_REPORT.md` and
  `MANUSCRIPT_RECOMMENDATIONS.md` left the package root for
  [`skills/lean-workflow/assets/`](skills/lean-workflow/assets/), so they are
  installed with the skill. Update links or copies that pointed to the root.
- **Install the checklist hook** in each project's `.claude/settings.json`, as
  the [README](README.md) shows: `checklist_hook.py` as a `SessionStart` hook
  on `startup|resume|compact|clear`, with the plan's path. Adjust the path for
  a global installation, and run the command once. Setup now checks for it.
- **Models.** `gpt-6.2-sol` (GPT 6.2 Sol, `medium`) replaces `gpt-6.1-sol`, and
  `gpt-6.2-astra` (GPT 6.2 Astra, `high`) replaces `gpt-6-astra`; the efforts,
  set for the previous models, are unchanged. Update project files naming them.
- **Optional `.worktree-sources`.** A committed list of ignored files that
  workers need (the paper's source, a converted text); the worktree recipe and
  `node_worker.sh worktree` clone them into each new worktree.
- **Briefs and time limits.** The launchers append the standard rules to every
  first brief: drop them from project templates, or launch with `--no-footer`.
  `codex_worker.py --provider openmathos` stops at 45 minutes by default;
  `vm_worker.py` takes its limit at `launch` (default 45), not at each `wait`.
- **Moved text.** The campaign phases moved to
  [`campaign-phases.md`](skills/lean-orchestrator/references/campaign-phases.md),
  the corrections procedure to `lean-workflow`'s `references/corrections.md`,
  its audit checklists to `lean-statement-audit`'s
  `references/correction-audit.md`, and `lean-library`'s setup and release
  material to `references/build-and-check.md`.
- **Removed:** `tool_probe.py --no-ports` and its MacPorts list; the worktree
  variant linking `.lake/packages` to the main checkout.

### Coordinator procedure

- **A five-step checklist** opens the
  [Claude profile](skills/lean-orchestrator/references/claude-profile.md#checklist):
  scope, prepare, dispatch, integrate, close or hand off. The plan holds one
  row per task, written before each launch, and is the resumption record.
- **Routes chosen once** at setup and changed only on a trigger (a floor, a
  refusal, the escalation ladder, an observed problem, the user), and **one
  escalation ladder**: timeout, two failed approaches, one bounded Sol mission,
  the user, Sol at `max`. A Kimi timeout that left compiled progress is resumed
  once; an approach counts as failed only once tried in Lean.
- **Independence by model family:** Claude, GPT and Kimi are three families; a
  proof written by several needs a reviewer from none of them.
- **Phases:** a draft Comparator Challenge before the freeze; conditional
  theorems (`foo_of`) on unproved predecessors; the seal's axiom gate
  `freeze_check.py check --axioms`; elaboration, corrections and publication
  only when they apply; a short close note; an optional token ledger.
- **One copy of each rule** across the skills: about 260 lines left the seven
  `SKILL.md` files.

### Routes and local resources

- **Kimi K3.1 Pro** through Codex, where Open Math OS is authorized, also does
  seal re-audits and blind read-backs of routine Claude or GPT output
  (read-only), and may draft routine statements for Claude review.
- **Hard nodes** go to Sol (up to 3 of a campaign's 4 Codex workers) or a
  Claude worker, not the VM, which takes only short, self-contained tasks.
- **Caps** for a four-core machine with 32 GB: at most 5 workers compiling Lean
  across campaigns, and the compilation cap (4 processes, 1 heavy) machine-wide.
- **One `.lake` per project.** When another project has the same pins, clone
  its `.lake/packages` (`cp -c -R -p` on APFS) instead of downloading.
- **Claude workers.** No launcher is included; the profile says when to use an
  installed one, and `wave_check.py` and `token_ledger.py` read its records.

### Scripts

- **New:** `checklist_hook.py`; `wave_check.py` (each pool's room above its
  floor, the workers of every campaign on the machine, "unknown" rather than
  zero when `ps` fails, and with `--plan` the work the plan does not name);
  `merge_check.py` (added probe commands, `sorry`, `axiom`, `native_decide`,
  duplicate names, before a merge); `node_worker.sh` and `lean_build.sh`;
  `lean-statement-audit`'s `source_diff.py` (two versions of the paper's
  LaTeX); `lean-workflow`'s `code_only_diff.py` (edits that changed only
  comments); `lean-publication`'s `publication_scan.py` and `pre_push.py`.
- `codex_worker.py` never reads a failing `ps` as "no process", and keeps the
  Open Math OS Platform key out of the worker's environment.
- `vm_worker.py` (unofficial and unsupported) works with runtime 0.56.0, wakes
  a sleeping VM, and starts a detached guard (`wait --guard`) that holds a
  run's caps when nobody follows it.
- `freeze_check.py check --axioms`; `check_library.py --names` holds listed
  dependency theorems to the axiom allowlist.
- `node_worker.sh init` and `sync` push only through a remote whose one push
  URL, after Git's rewriting (`insteadOf`), is exactly `user@host:<path>` for
  the project. They refuse, before pushing anything, a remote of the same name
  that leads elsewhere, a second push URL, and a remote `init` has just added
  when Git rewrites its URL.
- `publication_scan.py` searches file names for private terms too, and a Git
  command that fails (a damaged or partial clone) makes the scan incomplete
  (exit 2) rather than a pass. These defects, and the ones above, were found by
  two external reviews of this release candidate.

### Worker nodes over SSH

- A [worker node guide](skills/lean-orchestrator/references/remote-node.md) and
  `node_worker.sh` run Codex or Claude workers on another of the user's
  machines, in worktrees inside `tmux`; branches are merged and recompiled on
  the coordinator's machine. `wait` reconnects after a lost connection.
  `lean_build.sh` (`lean-build`) is a machine-wide build gate. A node is
  initialised at setup and takes dependency-ready work before the VM.

### Statement audit, publication, library and book

- `source_diff.py` in phase 9 when the paper changed; a final fidelity review
  with a blind read-back is recommended.
- **Publication decided early:** public names and results cited by label from
  setup; the repository created locally and the pre-push hook installed before
  the first push. `pre_push.py` runs `publication_scan.py` (history and
  working tree: drafts, home paths, private terms, commit addresses) on every
  push. Palomar keeps the history behind a registered commit, so it is reviewed
  before intake. New:
  [Comparator pitfalls](skills/lean-publication/references/palomar.md#comparator-pitfalls),
  a [README outline](skills/lean-publication/references/github.md#help-readers-find-check-and-use-the-result)
  and a [Hexagon](skills/lean-publication/references/hexagon.md) note.
- `lean-book`:
  [source-conversion.md](skills/lean-book/references/source-conversion.md) for
  a book available only as a PDF, and a printed-page map. `lean-library`: only
  public-interface and dependency changes need the owner's decision.

### Tests

- Four regression suites in [`validation/`](validation/README.md) (48, 17, 14
  and 9 cases); see [TESTING.md](TESTING.md).

## 2.1.0 — 11 November 2026

- `vm_worker.py` no longer stops when the Open Math OS web app releases a new
  runtime version: it was tested on 0.55.0, and it uses any release that keeps
  IPC 6 and the subprotocol `agent-vm-runtime-v1`, says so and records the
  version in `run.json`. It still stops with exit code 5, before sending
  anything, on another IPC version or a refused subprotocol. `wait`, `stop`
  and `fetch` behave the same, so a release during a run no longer prevents
  interrupting it.
- Launch check: after sending the brief, `launch` reads the chat back and
  checks the message id, the brief and the model and effort sent, then that
  the first model call ran that model at that effort; on a difference it
  interrupts the run and exits with 5. `--verify-seconds` (default 120) bounds
  the wait at launch, and `wait` finishes a check left pending.
- `vm_worker.py runtime` prints the platform's runtime version and whether the
  launcher can drive it, without launching anything.
- VM guide: a new [Runtime version](skills/lean-orchestrator/references/openmathos-vm.md#runtime-version)
  section, and what to do on exit code 5. The rule against working around a
  version change now names protocol changes; a runtime release with the same
  IPC version is not one.
- Tested on archived chats and a simulated platform (see
  [TESTING.md](TESTING.md)), not yet against a live release other than 0.55.0.
- `lean-publication`: the review of public content also excludes private
  operational details unless the maintainer chooses to publish them (account,
  workspace, organization or machine names, quotas, plans and costs), and asks
  for a search for the worker account labels and the machine name before
  export. Commits meant for a public repository carry the maintainer's public
  identity, such as a GitHub noreply address, checked before the first push.

## 2.0.0 — 11 November 2026

A new edition in which Claude Code coordinates the campaign. Skills of the same
name changed: read the [README](README.md) again before replacing an
installation of the first edition, and keep one edition per discovery location.

- **Eight skills instead of six.** `lean-library` layers, checks, documents and
  audits a reusable library, with a repository check (`check_library.py`);
  `lean-book` sets up the formalization of a book by other authors, with
  correspondence records and honest coverage claims.
- **`lean-orchestrator` for Claude Code as coordinator.** One editable
  [Claude profile](skills/lean-orchestrator/references/claude-profile.md) holds
  the roles, models, caps, campaign phases, freezing and sealing, escalation
  and quota floors. Sonnet subagent definitions (`lean-auditor`,
  `lean-sonnet-worker`, `lean-readback`) audit and clean up; background Codex
  workers write Lean, with GPT models or, through the Codex CLI, Open Math OS
  models. The Open Math OS VM route is unofficial and unsupported.
- **Scripts** (Apache-2.0): `codex_worker.py` launches, follows and cancels
  Codex workers, with a time limit and a choice among several accounts;
  `codex_quota.py` and `openmathos_quota.py` read quotas; `vm_worker.py` runs
  VM workers; `freeze_check.py` checks that workers changed only the proof
  holes of approved statements, by text and by elaborated type;
  `token_ledger.py` counts tokens per agent; `tool_probe.py` lists local tools.
- **Statement fidelity.** A blind read-back of each main statement; checks for
  content hidden in hypotheses, class fields or hollow definitions; handling of
  unused hypotheses (ideas adapted from AutoformBot, see
  [ATTRIBUTION.md](ATTRIBUTION.md)).
- **Paper companion.** `FORMALIZATION_REPORT.md` gains corrections to the paper,
  verification and assumptions with one status per check, and an account of
  how the formalization was produced; `lean-workflow` adds templates for an
  erratum, manuscript corrections and errata to cited works.
- **Optional Lean Beam** probes on the Claude side; background workers do not
  use it.
- **Packaging.** `TESTING.md` replaces `VALIDATION.md`;
  `PROPOSED_STATEMENT_CHECKPOINT.md` is removed, its checkpoint being part of
  [`lean-statement-audit`](skills/lean-statement-audit/SKILL.md#early-statement-checkpoint).
  A package check (`validation/check_package.py`) runs in CI.

## First edition — 29 October 2026

Six skills adapted from Scott Armstrong's collection: `lean-workflow`,
`lean-project-architecture`, `lean-statement-audit`, `lean-elaboration`,
`lean-orchestrator` and `lean-publication`, with an early statement checkpoint
and Palomar-compatible publication defaults. Not tagged.

# Claude coordinator profile

The Claude Code coordinator's configuration. Read it at setup; at a
resumption, the checklist and the sections the next step needs. Explicit user
choices and stricter project, client or machine limits take precedence. Give
workers only the settings their brief needs.

## Checklist

The plan holds one row per task ([Coordinator context](#coordinator-context)).

1. **Scope** (setup or resumption). Run from the Lean project's root
   ([Apply the settings](#apply-the-settings)). At setup: read the project's
   `AGENTS.md`, this profile and the plan; state the authorizations relied on;
   record the [routes](#routes); record the worker nodes the project may use
   ([Local resources](#local-resources)); do the
   [setup items](campaign-phases.md#at-setup); check the
   [checklist hook](#coordinator-context); give the
   [settings report](#settings-report). At a resumption: the plan and the
   sections the next step needs.
2. **Prepare** (before the first proof launch,
   [phases 1 to 4](campaign-phases.md#phases)): shared interfaces; key
   statements reviewed, read back blind, approved by the user and recorded;
   the Challenge if Comparator is used; the freeze record outside the project,
   its SHA-256 given to the user.
3. **Dispatch** (each wave and launch). Follow the notes of
   `scripts/wave_check.py`: nothing against a pool below its floor
   ([Quota reserves](#quota-reserves)) or beyond the free compile places
   (overflow: [Routes](#routes), compilation). Only dependency-ready work, on the
   chosen routes. Write the task's row first; one background command per
   worker, model and effort explicit ([Apply the settings](#apply-the-settings)).
4. **Integrate** (each return). Exit 124: [Escalation](#escalation); 75, 7 or
   4: that pool is closed. Compare the diff with `result.md`, check
   `settings.json` for a model or effort mismatch, update the row at once.
   Seal by [phase 5](campaign-phases.md#phases): `merge_check.py --strict`,
   `freeze_check.py check --axioms <declarations>` with the node's
   declarations, and an independent re-audit when phase 5 requires one. End each
   integration group with a [checkpoint sweep](campaign-phases.md#checkpoint-sweep).
   Write a decisive failed route into the node's note at once. Trash a VM run
   once done with (`vm_worker.py delete`,
   [Launch and follow](openmathos-vm.md#launch-and-follow)).
5. **Close or hand off** (each milestone, and at the end). Record the work in
   flight that `scripts/wave_check.py --pools --plan <plan>` lists; reconcile every
   in-scope result and every unfinished or unintegrated task; record the
   blockers and the next action; give the settings report. At the end, write
   the [close note](campaign-phases.md#close-note). When publication is
   planned, install `lean-publication`'s pre-push hook; before Palomar intake,
   run `scripts/publication_scan.py --ref <intake commit>`.

## Editable settings

Start with Claude Code, native subagents for review and local Lean builds.
For campaigns that need independent model-family review or background proof
work, configure one logged-in [Codex worker](codex-worker.md). Use one worker at
a time until the project can sustain more. Record which routes are available
and authorized in the plan. With Claude Code alone, keep work requiring a
different model family's review pending until the user can arrange that review.

Open Math OS, Gemini, SSH nodes and a separately installed Claude worker
launcher are optional routes. Skip their setup, quota checks and fallbacks
unless the campaign configures them. Model names below are examples for
documenting the chosen roles and efforts. Check availability at setup.

| Role | Route | Model | Effort |
| --- | --- | --- | --- |
| Coordinator | Claude Code session | `claude-opus-5-5` | `xhigh`; `high` allowed in phase 5 ([Coordinator effort](campaign-phases.md#coordinator-effort)) |
| Audits and read-backs of Kimi's output, key statements, new definitions; coverage, documentation, cleanup, repair, blueprint (one editor at a time) | Native subagent | `sonnet` | agent default |
| Seal re-audits and blind read-backs of routine Claude or GPT output | `codex_worker.py --provider openmathos --sandbox read-only` | `moonshotai/kimi-k3.1-pro` | `high` |
| Long Claude task | [`claude-workers`](#claude-workers) | `sonnet`; `opus` for a hard node ([Routes](#routes)) | agent default |
| Routine Lean with Open Math OS enabled | `codex_worker.py --provider openmathos` | `moonshotai/kimi-k3.1-pro` | `high`; `low` for a resumed repair |
| Routine Lean with Codex; escalation from Kimi | `codex_worker.py` | `gpt-6-luna` | `xhigh` |
| Hard node or shared blocker; second audit of main results; audit fallback | `codex_worker.py` (read-only sandbox for audits) | `gpt-6.2-sol` | `medium` |
| Lean on the Open Math OS VM | `vm_worker.py` | `moonshotai/kimi-k3.1-pro` | `high`; `low` for a repair |
| Optional research before the campaign | `codex_worker.py`, then an Opus subagent audits it | `gpt-6.3-astra`, then `opus` | `high` |
| Routine Lean while every Codex account is short (or Kimi's quota is) | `gemini_worker.py` ([guide](gemini-worker.md)) | `gemini-4-neon-high` | in the model id |
| Hard node while every Codex account is short | `gemini_worker.py` | `gemini-4-carbon-high` | in the model id |
| Review by a fourth model family when Sol is unavailable | `gemini_worker.py --mode read-only` | `gemini-4-neon-high`; `gemini-4-carbon-high` for a main result | in the model id |
| Sleep mode: provisional approval of key statements ([phase 3](campaign-phases.md#phases)), both reviewers approving | `codex_worker.py --sandbox read-only`; `gemini_worker.py --mode read-only` | `gpt-6.3-astra`; `gemini-4-carbon-high` | `high`; in the model id |

Open Math OS, Claude workers and API pools serve only where the user
authorized them.

**Local capacity.** Start with one compiling worker and run one heavy build or
checkpoint sweep at a time. Increase parallelism only after
[measuring a representative build](campaign-phases.md#measuring-local-resources).
Count the Lean processes and other workers already active on the machine.

Set `LEAN_WORKER_CAP` and `LEAN_PROCESS_CAP` for `wave_check.py` to reflect the
measured limits. If you install the [build gate](remote-node.md#build-gate),
set its slots and threads with `LEAN_BUILD_SLOTS` and `LEAN_NUM_THREADS`.
Record the settings in the plan and reduce the caps if builds queue, the
machine starts swapping, or completed work waits for review. Keep native
editing to one subagent per checkout.

## Apply the settings

Start `claude` from the Lean project's root (where the lakefile and
`lean-toolchain` live). Select the coordinator model and effort available in
your client. For a long session, keep the machine awake and the session
open. For example, launch with `caffeinate -is claude` on macOS, or use
`tmux` on a Linux server reached over SSH. Started elsewhere (the folder
above the Lean project, say), it loads neither the checklist hook nor the
agent definitions of `.claude/agents/`. Check at the start: the hook's output
(the checklist and the plan's path) is in the context, and the Agent tool
offers the types `lean-auditor` and `lean-readback`. If not, say so, record
the discrepancy in the plan and ask the user to restart the session from the
root. Until then, run each role as a general-purpose subagent with its model
set and the definition's instructions pasted in the brief; the definition's
tool limits then do not apply, so the brief states them (a blind read-back
receives the statement and its definitions in the brief and reads no file).
Keep the session open while its workers run. If the project
designates another coordinator or limits Claude to bounded reviews, full
coordination needs the user's explicit agreement and an aligned project rule.

Set the model and effort explicitly at every launch: for native subagents,
the Agent tool's `model` (`"sonnet"` or `"opus"`) or the
[agent definitions](../assets/agents/) copied to the project's
`.claude/agents/` (`lean-auditor` for audits and seal re-audits,
`lean-readback` for blind read-backs, `lean-sonnet-worker` for cleanup and
repair); for Codex workers (Kimi, Luna, Sol, Astra), one background
launch of `scripts/codex_worker.py` per attempt ([guide](codex-worker.md));
for VM workers, the [VM worker guide](openmathos-vm.md). Kimi stops at 45
minutes by default; a longer `--max-minutes` goes in the row with its reason.
The launchers append the standard rules to every brief: write only the
task-specific part.

Report an unavailable model or setting; never substitute it silently. Never
run a second coordinator. Never edit, stash or switch branches in a tree that
a check or build is reading: queue the edits. Never pipe a long command into
`head`, which stops it by `SIGPIPE`: write its output to a file.

## Routes

Record the routes at setup: the routine worker, the escalation route, the
independent reviewers, where compilation runs. Change a route only on a
concrete trigger (a pool below its floor or unreadable, a refusal, the
[escalation](#escalation) ladder, an observed performance problem, the user's
decision), with the reason in the row of a single task sent elsewhere. Open
Math OS work waits instead ([Open Math OS unavailable](#open-math-os-unavailable)).
Spare quota is no reason to switch, except to send Claude batches to the
account with more room ([Claude workers](#claude-workers)).

- **Routine nodes** (bounded proofs of dependency-ready nodes, Mathlib
  searches, repairs, mechanical preparation): the coordinator or a native
  subagent on a Claude-only setup. Where configured, use Codex, or Kimi
  when Open Math OS is the chosen route;
  while every Codex account is short, Gemini Neon `high` where the user's
  Gemini authorization covers them ([guide](gemini-worker.md)).
- **Routine statements** (a match to Mathlib or a standard lemma, no new
  definition) may be drafted by Kimi; each draft then gets a blind read-back
  and an independent Claude review before the freeze. New definitions, main
  theorems and corrected statements stay with the coordinator.
- **Hard nodes** (marked at phase 2): the coordinator starts with a focused
  analysis. If the campaign has a Codex worker for hard proofs, send it a
  bounded handoff. Otherwise continue locally or use an authorized route
  named in the plan. A hard node with unproved predecessors can start as a
  conditional theorem ([phase 5](campaign-phases.md#phases)).
- **Compilation:** this machine up to its caps. Overflow, rarely needed on a
  many-core machine: a [worker node](remote-node.md) when compilation stays
  saturated, and the [VM](openmathos-vm.md#when-to-use-it) for short,
  self-contained nodes. Audits, small repairs and nodes with unsealed
  dependencies stay on this machine.
- **Repair:** first the same worker, resumed once with the compiler output
  ([Wait and follow up](codex-worker.md#wait-and-follow-up)), at `low` for
  Kimi with a well-located error; then a Sonnet, for a local, well-specified
  fix. A Sonnet that repaired a proof does not audit it.
- **Audits:** by a reviewer that authored neither the declaration nor its
  proof, as in the table; the decisive audits before the user's approvals go
  to Claude reviewers. Audits change no maintained file (temporary probes, or
  the Lean Beam tools when the brief grants them).
- **Independence** is by model family (Claude, GPT, Kimi, Gemini), not by provider,
  account or model; a proof from several families (started by Kimi, finished
  by Opus) needs a reviewer from none of them. Each seal's row records the
  author and reviewer families. With no Claude reviewer, use the Sol audit
  fallback within the user's authorization, or, with Sol unavailable, a
  read-only Gemini attempt; with no independent reviewer,
  dependent work stays pending.
- **The coordinator** keeps source interpretation, the dependency graph,
  shared interfaces, integration decisions and the user dialogue, and does not
  routinely redo a worker's task.

### Claude workers

If you have installed a compatible Claude worker launcher separately and
authorized it for the project, long Claude tasks
(a batch of audits, the cleanup of phase 7, a blueprint, documentation) go to
the `claude-workers` skill; short tasks stay native subagents. Read-only tasks
use `--profile read-only`; editing tasks get a worktree, `--owned` files and
only the build commands the brief pre-grants. When the coordinator's account
has less weekly room than a worker account, send batches of audits,
read-backs or cleanup there rather than to native subagents. Record each
attempt in its task's row.

**API pools.** Where authorized, the launcher falls back to an API pool,
billed per token within a monthly budget, when no worker account can take the
task; pass `--no-api` when the task can wait. Each API attempt has a spending
cap (`--max-usd` lowers it), and `outcome.json` records its charge under
`billing`. An API worker adds capacity, not an independent reviewer.

## Escalation

1. **Timeout** (exit 124). If the attempt left new work that compiles toward
   its target, in its owned modules or scratch files (its compiler output in
   `events.jsonl`, or a targeted check), resume it once with the same cap
   ([Wait and follow up](codex-worker.md#wait-and-follow-up)), as the same
   attempt. If it compiled nothing new, repeated the same edit or command, or
   timed out again after its resume, it has failed.
2. **Failed attempts.** After two materially different failed approaches to
   one obligation (not minor tactic variations), the worker stops with a
   diagnosis (mathematical obstruction, unsuitable shared interface, or
   elaboration problem), the approaches tried, reusable progress and compiler
   evidence. Then:
   - a real mathematical obstruction, or a shared lemma blocking several
     tasks: Sol at `medium` after a focused coordinator analysis, from a
     handoff brief (with every Sol slot busy, as for hard nodes);
   - any other failure: a second Kimi attempt; after two failed Kimi attempts
     on a node, Luna at `xhigh`, or a Sonnet for a local, well-specified fix;
   - or the coordinator revises the strategy or the interface, or requests a
     performance diagnosis.
3. **One bounded mission:** when Sol at `medium` makes no progress on a
   central lemma with a plausible strategy, one Sol mission at `high` or
   `xhigh` ([Exceptional effort](campaign-phases.md#exceptional-effort)).
4. **Ask the user** ([Human arbitration](#human-arbitration)).
5. **Sol at `max`**, only after that arbitration.

A representation or architecture problem blocking several tasks goes to the
coordinator. Workers never launch their own replacements. A `void_result` (no
file changed, a final message of a few words) is relaunched once with the
same brief and is not an attempt; report a second one to the user, on Open
Math OS as a likely loss of the brief by the provider.

## Human arbitration

Ask the user for a concrete decision when:

- a source ambiguity or missing assumption persists after examination, or a
  choice would change the mathematical content or declared scope;
- a key statement needs approval (in sleep mode, provisional approval first:
  [phase 3](campaign-phases.md#phases)), or a frozen statement a versioned
  successor (beyond binder names and linter attributes);
- an `xhigh` mission finds no usable avenue (before `max`), or a `max` attempt
  makes no progress (before another expensive attempt).

The coordinator settles the following itself, recording each in the plan,
unless the project's `AGENTS.md` says otherwise:
- comments and docstrings, private helpers, and a worker's choice of tactic
  or approach;
- moving a declaration when its public name, import paths, instances and
  attributes stay usable;
- integration mechanics: gates, batching, scheduling, evidence format, and
  successor records certified equal to their predecessor (by `rfl`);
- blocked work: continue on the independent holes and hold the dependent
  acceptance;
- an unused hypothesis with one of the three causes of
  [phase 5](campaign-phases.md#phases);
- a proof-only `import all` of one named, sealed supplier module, used only
  by private proofs, with the public interface unchanged, the allowance
  recorded in the node's note in the plan, and the import closure checked.

The user's approval stays needed for a change to a frozen statement (beyond
binder names and linter attributes) or to a definition it rests on, removing a
hypothesis, new prerequisite statements, and abandoning a proof strategy the
user required.

Give the blocker and why it matters, approaches tried, reusable results, and
one question with a recommendation. Suspend only the affected branch. Silence
is not approval. If the user prohibited questions, record the blocker and keep
dependent work pending. Keep one note per blocked obligation; read it after a
resume or compaction.

## Coordinator context

The coordinator re-reads its whole context at every step: keep it small. Give
long reads (large files, logs, transcripts, long diffs) to a subagent that
returns what matters. Wait for worker notifications; do not poll.

- **The plan is the resumption record:** one row per task,
  `node | state | worker/worktree/run | evidence or blocker | next action`,
  written before each launch; open nodes with their notes; blockers; the next
  step. Coverage stays in the report or catalog, linked by node. Times come
  from `date`, never from memory. After a compaction or resumption, reread the
  [checklist](#checklist) and the plan, and follow the running workers its
  rows list with the launcher's `wait` or `status`.
- **Commits while workers edit the checkout** name their paths
  (`git commit PLAN.md …`), never `-a`, which would sweep in unfinished modules.
- **The checklist hook:** the project's `.claude/settings.json` runs
  `scripts/checklist_hook.py` with the plan's path as a `SessionStart` hook on
  `startup|resume|compact|clear` (entry in its docstring); check that it
  prints this list. A setup without it is a discrepancy for the settings
  report.

## Settings report

Each task's row records its attempts: role, model and effort requested and
confirmed (from `settings.json` for a Codex worker, otherwise from the
launch), wall time, outcome, and whether it needed repair.

At setup, resumption and milestones, tell the user in a few lines: the routes
and active agents per role with confirmed settings; any discrepancy with this
profile; the compilation load; the latest quota readings or their absence;
the Claude accounts of the coordinator and of the Claude workers (each
attempt's `outcome.json` names its account, never the coordinator's; the
launcher's `doctor` marks the coordinator's when in doubt; either may
coordinate; a plan line naming one is a record, not a rule); and, when API pools served, their
spending this month. Apply the adjustments this profile allows (a Sol
upgrade, fewer workers under load) and say so; changes to its defaults are
proposals for the user.

## Local resources

Compilation is the limit on this machine. Before the campaign, give the
project its built dependencies (below) and
[measure one representative build](campaign-phases.md#measuring-local-resources);
drop to three Codex workers, then two, if memory pressure turns to warning or
swap keeps growing. With another campaign on the machine, repeat that
observation before each wave.

**One `.lake` per project and per worktree;** never link one to another's,
except a worktree's `.lake/packages` on a file system without reflinks, as in
the [worktree recipe](codex-worker.md#launch-with-the-bundled-launcher).
When another project on the disk has the same `lean-toolchain`, the same
entry for every package in `lake-manifest.json` and no local change in its
packages, clone its `.lake/packages` (never `.lake/build`) as in the
[worktree recipe](codex-worker.md#launch-with-the-bundled-launcher)
(`mkdir -p .lake && cp -c -R -p ../<other project>/.lake/packages .lake/packages`
on macOS; on Linux, `cp -R -p --reflink=auto`, a full copy on a file system
without reflinks);
then `lake build --no-build Mathlib` must exit with 0. Otherwise, or when the
pins differ, run `lake exe cache get`. `du` counts clones at full size; `df`
shows the real free space.

**A dependency's build copied from another checkout.** A dependency that the
Mathlib cache does not cover (a large library, say) may get its build from
another checkout of the same sources, its `.lake/build` copied into
`.lake/packages/<pkg>/.lake/build`. Lake then rebuilds only what the project
imports, and the copy can keep stale `.olean` files for the library's other
modules: after such a copy, three of the library's declarations were
"Unknown identifier" until the whole library was rebuilt. After
the copy, run `lake build --no-build <pkg>/<Lib>` for each of the
dependency's library targets; if one does not exit with 0, rebuild that
library (`lean-build <pkg>/<Lib>` where the gate is installed), not only the
modules the project imports.

**Shared caps.** `scripts/wave_check.py` counts the compiling workers and Lean
processes of every campaign: launch only up to what it reports free. Use the
project's compile gate if it has one; never add a scheduling service. Where
the [build gate](remote-node.md#build-gate) `lean-build` is installed, workers
compile through it, and its slots are the machine's: a project's own gate
does not replace them. On such a machine, a project gate either runs its
builds through `lean-build`, or runs its heavy commands (a full build, a
checkpoint sweep with `--jobs` above 1) only inside a `lean-build --pause`,
as a [landing](campaign-phases.md#landing-a-group) does, and with at most
`LEAN_PROCESS_CAP` Lean processes of its own.

**Worker nodes** ([guide](remote-node.md)), the user's other machines over
SSH, add capacity when compilation stays saturated and independent work remains.

## Quota reserves

At setup, before each wave and at milestones, run
`scripts/wave_check.py --pools` for local counts. Give `--pools` the configured
quota pool names to check those too, for example `--pools codex` with one Codex
worker. Use `--accounts` when the project has its own Codex accounts file.
Single readings and their fallbacks follow
[the quota procedure](codex-worker.md#read-subscription-quotas). No new work
goes against a pool below its floor:

- **Codex**, per account (Luna, Sol, Astra; `scripts/codex_quota.py --all`): 5% of a five-hour window, 10% of
  the weekly window, enforced by `codex_worker.py` when an accounts file
  exists. A pool with several Codex accounts is short when every account is
  below the floor or blocked ([accounts file](codex-worker.md#choose-the-codex-account)).
- **Claude** (the coordinator and native subagents; `claude -p /usage` with
  the account's `CLAUDE_CONFIG_DIR`, or the client's usage view): 5% of the
  five-hour window, 10% of a weekly window.
- **Open Math OS** team (Kimi through Codex and on the VM;
  `scripts/openmathos_quota.py`, which needs `OPENMATHOS_PLATFORM_KEY`): 5% of the weekly window for launches and VM
  follow-ups. Running workers finish, and are stopped below 2% (the stop). The
  launchers enforce both.
- **Claude API pools**, where authorized (`claude_worker.py state`,
  `left_usd`): each pool's monthly budget, enforced by the `claude-workers`
  launcher; the Console's spend limit is the hard stop.
- **Gemini**, where authorized (`agy usage`, or `wave_check.py`): one pool for
  every Gemini model, 10% of its weekly window and 5% of its five-hour window
  unless the user sets other floors, enforced by `gemini_worker.py`; running
  workers finish. Credit overages stay off, so the pool's end refuses runs
  rather than billing them.

Then:

- An account reporting `server_block`: launch nothing on it, whatever the
  percentages. Apply only the windows an account reports.
- Unknown reading: in-flight work finishes; launch against that pool only
  after a reading.
- Record each pool's next reset in the plan with its reading; read a pool
  that blocked work again after its reset, even when no wave is due. Before a
  long Claude launch at `xhigh`, check that the five-hour window has room.
- After an Open Math OS launcher's exit 75 (`codex_worker.py`), 7 or 4
  (`vm_worker.py`), launch nothing more on that pool until a reading is back
  above the floor. Without the Platform key, ask the user to store it in the
  Keychain, the environment or, on Linux, the mode-600 key file themselves,
  never in the chat.
- Never use a rate-limit reset credit without the user's explicit
  instruction. A quota window is not a deadline; respect explicit user
  budgets.

When one pool is short:

- **Codex:** stop Luna and Sol; routine work continues on Open Math OS where
  authorized; hard nodes go to a Claude worker (Opus) where authorized, or
  wait.
- **Claude:** move non-coordinator Claude work to Claude workers where
  authorized; otherwise stop non-audit Sonnet work and use the Sol audit
  fallback. Write a resumable handoff and stop before the floor rather than
  losing the coordinator mid-integration.

### Open Math OS unavailable

When Open Math OS is unavailable (below the floor, an unreadable quota,
refusals, an outage), the work routed there (routine Lean on Kimi, Kimi's seal
re-audits and read-backs, VM tasks) waits: it never moves to Luna, Sol, Astra,
a Claude worker or a subagent for that reason. Only the user can send it
elsewhere.

- Running workers finish unless their launcher stops them; a stopped worker
  keeps its worktree. Launch nothing new there and send no follow-up to a VM
  run.
- The rest goes on: integrate what finishes and continue the work routed
  elsewhere. [Escalation](#escalation) is unchanged: a node that failed twice
  on Kimi still goes up the ladder.
- In the plan, mark each task as waiting for Open Math OS, with the cause
  and, for the quota, the reset time.
- Resume: read the quota once just after the reset; for another cause, try
  again at each wave and resumption. Once a reading is above the floor and
  Open Math OS answers, resume the stopped sessions first, then launch the
  waiting tasks.
- If only Open Math OS work remains, write a resumable handoff (waiting
  tasks, cause, reset time), stop, and tell the user when the campaign can
  resume.

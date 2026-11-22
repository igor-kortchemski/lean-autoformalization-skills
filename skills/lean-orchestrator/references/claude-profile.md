# Claude coordinator profile

The editable configuration of the Claude Code coordinator: the checklist, roles,
models, efforts, caps, routes, escalation and quota rules. Read it at setup; at
a resumption, reread the checklist, which the project's checklist hook prints,
and the sections the next step needs. The campaign phases are in
[campaign-phases.md](campaign-phases.md), read when each phase starts. This
profile is the single source of these defaults; the evidence behind them is summarized in
the package's `TESTING.md` (not installed with the skills). Explicit
user choices and stricter project, client or machine limits take precedence.
Give workers only the settings their brief needs.

## Checklist

Five steps, each detailed in its section. The plan holds one row per task,
`node | state | worker/worktree/run | evidence or blocker | next action`;
coverage stays in the report or catalog, linked by node. Times in the plan come
from `date`, never from memory.

1. **Scope** (setup or resumption). The session runs from the Lean project's
   root (where `lakefile` and `lean-toolchain` are); otherwise its checklist
   hook and agent definitions are not loaded: say so and ask to restart it
   there. At setup, read the project's `AGENTS.md`,
   this profile and the plan; at a resumption, this list, the plan and the
   sections the next step needs. State the authorizations relied on. At setup,
   also choose the [routes](#routes) and record them in the plan, initialise the
   project on each worker node the user has ([Local resources](#local-resources)),
   do the [setup items](campaign-phases.md#at-setup), check that the
   [checklist hook](#coordinator-context) is installed and prints this list, and
   give the [settings report](#settings-report).
2. **Prepare** (before the first proof launch): settle the shared interfaces;
   have the key statements independently reviewed and read back blind; record
   the user's approval; draft the Challenge when Comparator will be used; write
   the freeze record outside the project and give the user its SHA-256
   ([phases 1 to 4](campaign-phases.md#phases)).
3. **Dispatch** (each wave and each launch). Run `scripts/wave_check.py` (with
   `--accounts` when the project has its own Codex accounts file) and follow
   its notes: nothing against a pool below its floor
   ([Quota reserves](#quota-reserves)), and only up to the free compile places,
   the overflow going to a worker node, then the VM. Dispatch only
   dependency-ready work, on the chosen routes. Before each launch, write the
   task's row. One background command per worker, with the model and effort
   explicit ([Apply the settings](#apply-the-settings)). Kimi stops at 45
   minutes, the launcher's default with `--provider openmathos`; a longer
   `--max-minutes` goes in the row with its reason. The launchers append the
   standard rules to every brief (owned files, proof-text holes, the
   two-approach stop, the final message; for the VM, isolation, interim
   `handoff/` copies, cleanup and the final print): write only the
   task-specific part.
4. **Integrate** (each return). Read the exit code (124: judge the timeout,
   [Escalation](#escalation); 75, 7 or 4: that pool is closed), compare the
   diff with `result.md`, check `settings.json` for a model or effort mismatch,
   and update the row at once. A seal needs recompilation,
   `freeze_check.py check --axioms <declarations>` with the node's declarations
   and an independent re-audit ([phase 5](campaign-phases.md#phases)). A
   decisive failed route goes into the node's note at once.
5. **Close or hand off** (each milestone, and at the end). Run
   `scripts/wave_check.py --plan <plan>` and record in the plan the work in
   flight it lists; reconcile every in-scope result and every unfinished or
   unintegrated task; record the blockers and the next action; give the
   settings report. At the end, write the
   [close note](campaign-phases.md#close-note). When publication is planned,
   install `lean-publication`'s pre-push hook, which runs the publication scan
   on every push and refuses it on a finding; before Palomar intake, run
   `scripts/publication_scan.py --ref <intake commit>`.

## Editable settings

| Role | Route | Model | Effort |
| --- | --- | --- | --- |
| Coordinator | Claude Code session | `claude-opus-5-5` | `xhigh`; `high` allowed in phase 5 (see [Coordinator effort](campaign-phases.md#coordinator-effort)) |
| Audits and read-backs of Kimi's output, of key statements and of new definitions; coverage, documentation drafts; cleanup, repair and blueprint (one editor at a time) | Native subagent | `sonnet` | agent default |
| Seal re-audits and blind read-backs of routine Claude or GPT output, where Open Math OS is authorized | `codex_worker.py --provider openmathos --sandbox read-only` | `moonshotai/kimi-k3.1-pro` | `high` |
| Long Claude task (a batch of audits, cleanup, blueprint, documentation), where the user authorized it | A background Claude worker launcher, not included (see [Claude workers](#claude-workers)) | `sonnet` | agent default |
| Routine Lean, local (default where Open Math OS is authorized) | `codex_worker.py --provider openmathos` (45-minute limit by default) | `moonshotai/kimi-k3.1-pro` | `high`; `low` for a resumed repair |
| Routine Lean, local (fallback) | `codex_worker.py` | `gpt-6-luna` | `xhigh` |
| Hard node or shared blocker; second audit of main results; audit fallback | `codex_worker.py` (read-only sandbox for audits) | `gpt-6.2-sol` | `medium` |
| Lean on the Open Math OS VM, where the user authorized that channel | `vm_worker.py` | `moonshotai/kimi-k3.1-pro` | `high`; `low` for a repair |
| Optional research before the campaign | `codex_worker.py`, then an Opus subagent audits it | `gpt-6.2-astra`, then `opus` | `high` |

| Cap (four-core machine, 32 GB) | Default |
| --- | ---: |
| Processes compiling or elaborating Lean at once on the machine, across campaigns and agents, including auditors' probes, an open editor's Lean server and each document open in Lean Beam | 4, of which 1 heavy (a full build or a build of unknown cost) |
| Workers that compile Lean on the machine, across campaigns: Codex workers outside the read-only sandbox, and Claude workers granted Bash | 5 |
| Codex workers of one campaign (Kimi through Codex, Luna, Sol, Astra) | 4, of which at most 3 Sol |
| Native Sonnet or Opus subagents of one campaign | 4, at most 1 editing project files |
| Open Math OS VM workers, across all of the user's campaigns | 4 (`vm_worker.py` refuses a fifth, exit 9) |

These are ceilings, not targets: launch only useful independent work; a small
task stays with the coordinator. Claude workers obey their launcher's own
ceilings and count toward the compilation cap when they compile. Campaigns
running side by side share the machine caps (see
[Local resources](#local-resources)). On a many-core server, start from about a
third of the cores for heavy builds and up to 8 Codex workers, then adjust
after observation. State the effective settings at setup.

## Apply the settings

Start the coordinator from the Lean project directory with
`caffeinate -is claude --model claude-opus-5-5 --effort xhigh`; in the desktop
app, use its model and effort controls and run `caffeinate -is` in a terminal
for the whole campaign. Workers are child processes of the coordinator's
session: keep it open while they run. Reading this file does not change a
running session.

Before using this profile on an existing project, read its instructions. If
they designate another coordinator or limit Claude to bounded reviews, full
coordination by Claude needs the user's explicit agreement and an aligned
project rule.

Apply the model and effort explicitly at every launch:

- **Native subagents:** the Agent tool with `model: "sonnet"` (or `"opus"`),
  or the definitions in [`../assets/agents/`](../assets/agents/) copied to the
  project's `.claude/agents/`: `lean-auditor` for audits and seal re-audits,
  `lean-readback` for blind read-backs, `lean-sonnet-worker` for cleanup and
  repair. They do not launch further agents.
- **Codex workers** (Kimi, Luna, Sol, Astra): the [Codex worker guide](codex-worker.md),
  one background launch of `scripts/codex_worker.py` per attempt, never
  detached with `&` or `nohup`.
- **VM workers:** the [VM worker guide](openmathos-vm.md).

Report an unavailable model or setting rather than substituting it silently.
Kimi accepts only `low`, `high` and `max`. Never run a second coordinator.
Two shell habits: never edit, stash or switch branches in a tree that a check
or build is reading (queue the edits); never pipe a long command into `head`,
which stops it by `SIGPIPE` (write its output to a file and read the file).

## Routes

Choose the routes once, at setup, and record them in the plan: the routine
worker, the escalation route, the independent reviewers, and where compilation
runs. Change a route only on a concrete trigger: a pool below its floor or
unreadable (the launchers enforce the floors), a refusal, the
[escalation](#escalation) ladder, an observed performance problem, or the
user's decision. A single task sent elsewhere for a reason gets that reason in
its row. The quota condition written into the routes below (Claude batches to
the worker account with more room) is part of them; beyond it, available quota
alone is no reason to switch.

**Routine nodes** (bounded proofs of dependency-ready nodes, Mathlib searches,
repairs, mechanical preparation) go to Kimi at `high` through Codex where the
user's Open Math OS authorization covers the project and the material, and to
Luna at `xhigh` otherwise. A refusal moves only that task: the next wave tries
Kimi again; only repeated refusals switch the routine route to Luna, until the
next settings report.

**Routine statements** (a match to Mathlib or a standard lemma, with no new
definition) may be drafted by Kimi through Codex. Each draft then gets a blind
read-back and an independent review by a Claude reviewer before the freeze.
The coordinator keeps new definitions, main theorems and corrected statements.

**Hard nodes** (marked at phase 2) go to Sol at `medium` from the start, within
the Sol cap. When every Sol slot is busy, a hard node waits for one, or goes to
a Claude worker (Opus) where the user authorized them; not to the VM, whose
runs on hard nodes came back partial and were finished by Sol. Never raise Kimi
to `max`, which is not an escalation. A Sol attempt takes the routine worker's
slot and returns it when done. A hard node whose predecessors are not yet
proved can still start, as a conditional theorem
([phase 5](campaign-phases.md#phases)).

**Where compilation runs:** this machine, up to its caps; then each worker node
the project is initialised on, for dependency-ready work
([Local resources](#local-resources)); then the VM, only for a short,
self-contained task (one node, a few minutes of model time): a VM run pays for
its whole context at every call, so a long task spends a large share of the
team's week. Packaging for the VM has a cost too. Audits, small repairs and
nodes whose dependencies are not yet sealed stay on this machine.

**Repair** of a routine worker's output goes first to the same worker: resume
its session once with the compiler output (`--resume`, see
[Wait and follow up](codex-worker.md#wait-and-follow-up)), at `low` for a Kimi
worker with a well-located error. If that fails and the fix is local and well
specified, a Sonnet cleans it up. A Sonnet that repaired a proof does not audit
it.

**Audits.** Every audit is done by a reviewer that authored neither the
declaration nor its proof. Where Open Math OS is authorized, the seal
re-audits and blind read-backs of routine output written by Claude or GPT go to
Kimi through Codex, in the read-only sandbox: another model family, off the
coordinator's account. Claude reviewers (a Sonnet subagent or a Claude worker)
keep the audits of Kimi's own output, of key statements and new definitions,
and the decisive audits before the user's approvals. The main results also get
one read-only Sol audit at the key-statement phase, so that another model
family checks what the Claude coordinator wrote. Audits are read-only for
maintained files; they may elaborate statements and query axioms through
temporary probes or, when the brief grants them, the Lean Beam tools.
Independence is by model family: all Claude models form one family, all GPT
models another, Kimi a third. A change of provider, account or model within a
family does not make an author's review independent, and a proof written by
several families (started by Kimi, finished by Opus) needs a reviewer from none
of them. Each seal's row records the author families and the reviewer's family,
so that a same-family seal shows at sealing time. If no Claude reviewer is
available, use the Sol audit fallback within the user's authorization; if no
independent reviewer is available, dependent work stays pending.

**The coordinator** keeps source interpretation, the dependency graph, shared
interfaces, integration decisions and the user dialogue. It does not routinely
solve a worker's task again.

Whatever the model, review every diff and compile it before integration.

### Claude workers

This package includes no launcher for background Claude Code workers. Where
one is installed (for example a `claude-workers` skill) and `~/.claude/CLAUDE.md`
or the project authorizes it, use it for long Claude tasks that would otherwise
draw on the coordinator's quota: a batch of audits, the cleanup of phase 7, a
blueprint, documentation. Run such workers only on Claude accounts you hold,
within their terms. Read-only tasks get read-only tools; editing tasks get a
worktree, their own files and only the build commands the brief pre-grants.
Short tasks stay native subagents: they are cheaper to brief and report
directly. When the coordinator's account has less weekly room than a worker
account, send batches of audits, read-backs or cleanup to that account rather
than to native subagents, which draw on the coordinator's account.
`claude -p /usage` gives the coordinator's own reading
([Quota reserves](#quota-reserves)). Record each attempt in its task's row.
Without such a launcher, these tasks go to native subagents.

`scripts/wave_check.py` and `scripts/token_ledger.py` also read a launcher
installed as `~/.claude/skills/claude-workers/scripts/claude_worker.py`
whose `state` command prints its accounts' readings as JSON, and the
`outcome.json` it writes in each attempt folder; without one, they skip
Claude workers.

**API pools.** Where the user authorized them, a launcher may fall back to an
API pool when no worker account can take the task (blocked, at its ceiling,
below its quota floor): a Claude API key billed per token, within a monthly
budget the launcher enforces. Use it only for a task that cannot wait: a batch
that an account will take after its window resets is not worth paying for. A
worker on an API pool is the same Claude model as one on an account: it adds
capacity, not an independent reviewer.

## Escalation

One ladder for a node that resists:

1. **Timeout.** Judge a timeout (exit 124) before counting it. If the attempt
   left new work that compiles toward its target, in its owned modules or its
   scratch files (its compiler output in `events.jsonl`, or a targeted check),
   resume its session once with the same cap
   ([Wait and follow up](codex-worker.md#wait-and-follow-up)); the resume
   belongs to the same attempt. An attempt that compiled nothing new, repeated
   the same edit or command, or timed out again after its resume is a failed
   attempt.
2. **A failed attempt.** After two materially different unsuccessful
   approaches to the same obligation (minor tactic variations do not count),
   the worker stops and returns a diagnosis: mathematical obstruction,
   unsuitable shared interface, or elaboration problem, with the target,
   approaches tried, reusable progress and compiler evidence. The coordinator
   decides from it. A real mathematical obstruction, or a shared lemma blocking
   several tasks, goes to Sol at `medium` after a focused coordinator analysis,
   relaunched from a handoff brief (when every Sol slot is busy, as for hard
   nodes). Any other failure gets a second Kimi attempt; after two failed
   Kimi attempts on a node, it goes to Luna at `xhigh`, or to a Sonnet for a
   local, well-specified fix. The coordinator may instead revise the strategy
   or the interface, or request a performance diagnosis.
3. **One bounded mission.** When Sol at `medium` makes no progress on a central
   lemma with a plausible strategy, one Sol mission at `high` or `xhigh`
   ([Exceptional effort](campaign-phases.md#exceptional-effort)).
4. **Ask the user** ([Human arbitration](#human-arbitration)).
5. **Sol at `max`**, only after that arbitration.

A representation or architecture problem blocking several tasks goes to the
coordinator itself. Workers never launch their own replacements.

## Human arbitration

Ask the user for a concrete decision when:

- a source ambiguity or missing assumption persists after examination, or a
  choice would change the mathematical content or declared scope;
- a key statement needs approval, or a frozen statement a versioned successor;
- an `xhigh` mission finds no usable avenue (before trying `max`), or a `max`
  attempt makes no progress (before another expensive attempt).

Keep the request short: blocker and why it matters, approaches tried, reusable
results, one question with a recommendation. Suspend only the affected branch.
Silence is not approval. If the user prohibited questions, record the blocker
and keep dependent work pending. Keep one note per blocked obligation and read
it after a resume or compaction.

## Coordinator context

Every step of the coordinator re-reads its whole context, so whatever enters
it is paid for again at every later step. Keep the context small at the source,
and let Claude Code compact it when it grows:

- **Large reads in a subagent.** Give long reads (large files, logs,
  transcripts, long diffs) to a subagent that returns what matters, instead of
  reading them into the coordinator. A subagent also runs on the coordinator's
  account, but it starts small and stops, while whatever enters the
  coordinator's context is re-read at every later step.
- **No polling.** Wait for worker notifications rather than checking on
  running workers again and again.
- **The plan as the resumption record.** Keep in the plan what a resumption
  needs: the task rows, open nodes with their notes, blockers, the next step. A
  compaction, a crash or a new session then loses nothing the plan names. After
  a compaction or a resumption, reread the [checklist](#checklist) and the plan
  before the next step, and follow the running workers its rows list with the
  launcher's `wait` or `status`.
- **The checklist hook.** So that this rereading does not depend on recall,
  the project's `.claude/settings.json` runs `scripts/checklist_hook.py` as a
  `SessionStart` hook on `startup|resume|compact|clear`, with the plan's path: Claude
  Code adds the checklist and the path to the context. The script's docstring
  gives the entry. Workers do not get it (`--restricted` ignores project
  settings). A setup without the hook is a discrepancy for the settings
  report.

## Settings report

Each task's row records its attempts: role, model and effort requested and
confirmed (from `settings.json` for a Codex worker, from the launch otherwise),
wall time, outcome, and whether it needed repair. Workers comment on their
model or effort only when it visibly hindered the task.

At setup, resumption and milestones, tell the user in a few lines: the routes
chosen and the active agents per role with confirmed settings, any discrepancy
with this profile, the compilation load, and the latest quota readings or their
absence. Also name the Claude account the coordinator runs on and the ones
serving Claude workers, as the worker launcher reports them: any of these accounts may coordinate, and a plan line naming one is a record,
not a rule. When API pools served workers, give their spending this month.
Apply adjustments this profile allows (a Sol upgrade, fewer workers
under load) and say so; changes to its defaults are proposals for the user.

## Local resources

Compilation is the limit on this machine: model inference is remote, a file
importing Mathlib uses one core and often 1.5 to 3 GB, and a routine Kimi
worker spends up to about half its time in Lean commands. Before the campaign,
give the project its built dependencies (below),
[measure one representative build](campaign-phases.md#measuring-local-resources)
and drop to three Codex workers, then two, if memory pressure turns to warning
or swap keeps growing; with another campaign on the machine, repeat that
observation before each wave. Idle workers waiting for a build slot cost quota
and add nothing.

**One `.lake` per project.** Every project and every worktree has its own
`.lake`; never link one to another's. When another project on the same disk is
pinned the same way (the same `lean-toolchain`, and the same entry for every
package in `lake-manifest.json`), clone its `.lake/packages` instead of running
`lake exe cache get`: on APFS,
`cp -c -R -p ../<other project>/.lake/packages .lake/packages` (in the new
project, after `mkdir -p .lake`) clones the files without copying their data
and keeps their dates, so it takes seconds and no extra disk. Elsewhere use the
file system's equivalent, such as `cp -a --reflink=auto` on Linux. Then
`lake build --no-build Mathlib` must exit with 0, meaning nothing needs
rebuilding. Clone only `.lake/packages`, never another project's
`.lake/build`, and from a project whose packages carry no local change. When
the pins differ, or the check fails, run `lake exe cache get`. A worktree of the
same project clones the whole `.lake` the same way
([worktree recipe](codex-worker.md#launch-with-the-bundled-launcher)).
`du` counts clones at full size; `df` shows the real free space.

The machine caps hold across campaigns, but each coordinator sees only its own
workers: before each wave, `scripts/wave_check.py` counts the compiling workers
and the Lean processes from every campaign; launch only up to what it reports
free. Use an existing compile gate when the project has one; never add a
scheduling service. A machine-wide [build gate](remote-node.md#build-gate),
`lean-build`, is a semaphore: where it is installed, workers compile through it
and it holds the compilation cap across campaigns.

**Worker nodes are standing capacity.** A [worker node](remote-node.md) is
another machine of the user's, reached over SSH, with its own caps measured
there. At setup, initialise the project on each node the user has (the guide's
`init`) and record it in the plan. Then send dependency-ready work that needs
only the project there whenever local compilation is full or queued, before
the VM. A node that cannot be reached is reported and skipped.

## Quota reserves

Four pools pay: the Claude subscription (coordinator and native subagents;
Claude workers use their own accounts), the Codex subscriptions (Luna, Sol,
Astra), the Open Math OS team quota (Kimi through Codex and on the VM), and,
where authorized, the Claude API pools of a Claude worker launcher,
billed per token (Claude workers only, when no worker account can take them).
Check readings at setup, before each wave of launches and at milestones:
`scripts/wave_check.py` takes the Codex, Open Math OS and Claude-worker readings,
and the API pools' budgets, in one command.

| Pool | Reading | Floor: stop new work against the pool below |
| --- | --- | --- |
| Codex, per account | `scripts/codex_quota.py --all` | 5% of a five-hour window, 10% of the weekly window, enforced by `codex_worker.py` when an accounts file exists |
| Claude | `claude -p /usage`, run with the account's configuration folder (`CLAUDE_CONFIG_DIR`; the default folder for the coordinator's own account): no model call. Or the client's usage view | 5% of the five-hour window, 10% of a weekly window |
| Open Math OS | `scripts/openmathos_quota.py` (needs `OPENMATHOS_PLATFORM_KEY`) | 5% of the weekly window, enforced by the launchers |
| Claude API pools | The launcher's reading, or `scripts/wave_check.py` | Each pool's monthly budget, enforced by the launcher; the Console's spend limit is the hard stop |

- **Several Codex accounts.** With the accounts file of the
  [Codex worker guide](codex-worker.md#choose-the-codex-account), the launcher
  picks the account with the most headroom at each launch and exits with 75
  when none qualifies; a resumed session stays on its account. Codex is short
  only when every account is.
- An account reporting `server_block`: launch nothing on it, whatever the
  percentages. Apply only the windows an account actually reports.
- Unknown reading: let in-flight work finish; launch a new wave against that
  pool only after a reading. For Claude, read it as above, and ask the user
  only if that fails, saying the reserve was not checked. Open Math OS workers
  never start without a reading.
- Record each pool's next reset time in the plan with its reading. A pool that
  blocked work is read again after its reset, even when no other wave is due.
  Before a long Claude launch at `xhigh`, check that the five-hour window has
  room for it.
- Open Math OS launchers exit with 75 (`codex_worker.py`) or 7 and 4
  (`vm_worker.py`) at the floor or on an unreadable quota: launch nothing more
  on that pool until a reading is back above the floor. Lower the floor only
  on the user's instruction. Without the Platform key, ask the user to store it
  in the Keychain or the environment themselves, never in the chat.
- Never use a rate-limit reset credit without the user's explicit instruction.
  A quota window is not a deadline; respect explicit user budgets.

When one pool is short:

- **Codex** (every account below a floor or blocked): stop Luna and Sol;
  routine work continues on Open Math OS where authorized; hard nodes go to
  a Claude worker (Opus) where authorized, or wait.
- **Open Math OS:** stop its workers; route routine work to Luna or leave it
  pending.
- **Claude:** move non-coordinator Claude work to Claude workers where
  authorized (the launcher sends them to the API pools, within their budgets,
  when every worker account is short too), otherwise stop non-audit Sonnet work
  and use the Sol audit fallback; write a resumable handoff and stop before the
  floor rather than losing the coordinator mid-integration.

Read quotas, and their fallbacks when a script fails, following
[the quota procedure](codex-worker.md#read-subscription-quotas). Token counts
and API spending are not subscription-window readings.

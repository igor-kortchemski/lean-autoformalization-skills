# Delegate a bounded task to a Codex worker

Read this when the coordinator assigns work to a Codex worker (Open Math OS,
Luna, Sol or Astra) or reads subscription quotas. Each role's model and effort
are in the profile's [settings table](claude-profile.md#editable-settings), the
shared limits in the same [profile](claude-profile.md). A Codex worker holds
one Codex slot until it finishes or its interruption is confirmed; do not start
one when a cap is full.

Before the first launch, check `codex exec --help` and `codex features list`.
The launcher needs a CLI that accepts `--disable` for `apps`, `plugins`,
`goals`, `multi_agent` and `multi_agent_v2` (checked with codex-cli 0.179.0).
If a flag is rejected, use a compatible CLI before retrying. Keep all five
flags on both initial and resumed attempts. Astra (`gpt-6.3-astra`) needs codex-cli 0.177.3 or later
(`codex --version`, then `codex update`): 0.176.0 refuses it on a ChatGPT
account. `SKILL_DIR` is this skill's installed
directory (`.claude/skills/lean-orchestrator`, or
`~/.claude/skills/lean-orchestrator` for a personal installation), absolute
when the command runs elsewhere. The scripts' docstrings and `--help` give
their options, internals and exit codes.

## Authorization for external work

Codex runs locally but sends its inputs to OpenAI, or, with
`--provider openmathos`, to Open Math OS and the model vendors it routes to.
Authorization for one provider does not cover the other; apply the rule of the
[main skill](../SKILL.md#coordinate-mathematical-work). A public paper does not
establish permission to send private local revisions. Supply only the material
the task needs, never credentials, unrelated private files or other projects'
material. After a denial, do not bypass it: report it and keep the work with
Claude or pending.

## Check the project once

- Codex runs only in a Git repository it trusts. Pass `--skip-git-repo-check`
  only for a non-Git project the user has explicitly approved.
- The launcher disables apps, plugins, goals, subagents and web search.
  Configured MCP servers can still expose tools outside the shell sandbox.
  Check the account's `config.toml` and `AGENTS.md` against the brief.
  `--ignore-user-config` skips the user configuration file.
- Under Claude Code's command sandbox, the nested Codex sandbox may fail. Run
  one short read-only launch first; report a failure rather than weakening
  either sandbox without the user's decision.

## Prepare one short brief

Keep one directory per task, such as `.orchestration/<task>/` at the Lean
project root, ignored by Git, holding `brief.md` (or the project's existing
task note). The launcher creates a fresh `attempt-<n>/` for each attempt.

The brief gives the exact Lean target and graph node, source passages or paths,
usable inputs, owned files, the frozen statements and their files, relevant
project rules verbatim, verified progress, failed approaches, the validation
command and the stop condition. Also:
- every project rule and frozen statement the task depends on, since Codex
  reads `AGENTS.md` but not `CLAUDE.md`;
- where the proof is written, following the project's sealing protocol, and
  which proof bodies the task owns: frozen statements are read only, byte for
  byte;
- the skill to use by name, such as `lean-workflow`, not the collection;
- only the local tools the task needs, from the setup's
  [tool list](campaign-phases.md#at-setup), with absolute paths for those off
  the worker's `PATH` (for example `rg`, or PARI/GP to test a candidate
  counterexample).

Do not ask which model and effort the worker ran with: the launcher records
them. The worker does not run `freeze_check.py`: the coordinator runs `check`
at integration. The launcher appends the standard rules (the `FOOTER` in `codex_worker.py`:
owned files only, no commit, granted checks only, the two-approach stop, the
final message, and the others; a read-only variant for the read-only sandbox)
to every first brief: do not repeat them. Pass `--no-footer` only for a brief
that already has them, such as a project's own template.

**Compilation slots.** Before the launch, reserve the compilation the task may
need, within the profile's caps and any stricter project rule, and write it in
the brief as a bounded sequence of pre-granted checks, such as one targeted
`lake build <Module>` at a time on the owned modules, at most a stated number
of times. The worker runs no other build, never a whole-project build, and
returns any further check for the coordinator to run. Never ask Codex workers
for `nice`, which their sandbox refuses. The reservation lasts until the
attempt has finished or its cancellation is confirmed. A worker can be
waiting for a compile slot. The launcher credits waits recorded in
`LEAN_GATE_WAIT_FILE` by the [build gate](remote-node.md#build-gate),
up to the original time limit. See `gate_wait_seconds` and
`time_limit_extended_by` in `settings.json`.

For a read-only audit by the Sol reviewer (second auditor of a main result, or
fallback), give the paths to current Lean-produced elaborated types and
relevant definitions, with the commands that produced them, and ask for
findings with source and Lean references. Missing or stale evidence makes the
review incomplete: the reviewer asks for it.

For an upgrade to Sol or an exceptional mission, include the effort,
deliverable, return conditions, and the prior attempts and diagnosis from the
[escalation rules](claude-profile.md#escalation). The worker never waits for a
human reply: at a return condition, it keeps useful progress and returns its
diagnosis.

## Launch with the bundled launcher

From the Lean project root, run the launcher in the foreground of one
background command, so that the coordinator is notified when it exits, with
the role's model and effort from the
[settings table](claude-profile.md#editable-settings). For Luna:

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/codex_worker.py" launch \
  --task-dir .orchestration/luna-node12 --model gpt-6-luna --effort xhigh
```

In Claude Code, that is the Bash tool with `run_in_background: true`,
`timeout: 7200000` and the launcher as the command, without `&`, `nohup` or
`setsid`. The tool stops a background command at its `timeout`, 30 minutes by
default and 2 hours at most, and the launcher then stops the worker (exit 143):
keep `--max-minutes`, with the gate waits that extend it, under 2 hours, and
give longer work to resumed attempts. Wait for a worker detached anyway with
one background `until` loop on its `exit-status` file, with the same `timeout`.

The worker runs without subagents, in the current directory or `--cd`, with
`--sandbox workspace-write` by default. The attempt directory holds
`result.md` (the final message), `exit-status`, `settings.json`, `events.jsonl`
and `stderr.log`. The launcher exits with the worker's code (128 plus the
signal number after a signal), or its own: 124 at the time limit, 75 at a quota
floor (Open Math OS, or every Codex account), 2 when a check before the start
fails, 126 or 127 when the Codex executable cannot run.

The sandbox stops writes outside the working directory and `/tmp` and keeps
the worker's commands off the network, but not reads: a worker can open any
file the account can. On Linux the launcher therefore runs both sandboxes
through a Codex permission profile that also makes the keys and logins of
`DENY_READ` in the script unreadable (SSH keys, `~/.config/lean-orchestrator`,
existing `~/.config/claude-*` directories, `~/.config/gh`, `~/.gemini`, every Codex
`auth.json` and Claude `.credentials.json`, listed at launch as the files that
exist then, since a glob would cost Codex a file-system walk at every command),
and `settings.json` records them as `deny_read`. On macOS it passes `--sandbox` unchanged: the profile is
untested there. Codex's web search is off for every worker.

For a read-only audit, add `--sandbox read-only`. Use
`--dangerously-bypass-approvals-and-sandbox`, which removes the sandbox and all
approvals, only on the user's explicit choice, on a dedicated machine or
checkout. If the sandbox blocks a needed Lean or Lake operation, report it;
never bypass it silently.

Give workers disjoint owned files. When several workers compile at once without
a compile gate, give each compiling worker its own worktree. Where the machine
has the [build gate](remote-node.md#build-gate) `lean-build`, workers compile
through it. Project rules limiting compilations, such as one at a time, still
apply. Workers that do not compile can share the main checkout.

**Worktree recipe.** Clone `.lake` keeping file dates, or Lake rebuilds
everything. On macOS with APFS:

```sh
git worktree add -b wt-node12 ../wt-node12 HEAD
cp -c -R -p .lake ../wt-node12/.lake
[ -f .worktree-sources ] && grep -v -e '^#' -e '^$' .worktree-sources |
  while IFS= read -r p; do mkdir -p "../wt-node12/$(dirname "$p")"; cp -c -R -p "$p" "../wt-node12/$p"; done
(cd ../wt-node12 && lake build --no-build Project.Module)
```

Elsewhere, use the equivalent, such as `cp -a --reflink=auto` on Linux. The
loop clones the ignored sources workers read, listed one path per line in the
project's committed `.worktree-sources` (which `node_worker.sh worktree` also
reads); the last command exits with 0 when nothing needs rebuilding. Never link
a worktree's `.lake` or `.lake/packages` to the main checkout's
([local resources](claude-profile.md#local-resources)), with one exception.

**Without reflinks**, cloning copies the full contents of `.lake`. When the
worktree has the main
checkout's `lean-toolchain` and `lake-manifest.json`, link its packages and
leave `.lake/build` empty: the worker's targeted build (through `lean-build`
where the machine has it) compiles or unpacks only what the module imports.
Never build the whole project in such a worktree.

```sh
git worktree add -b wt-node12 ../wt-node12 HEAD
mkdir -p ../wt-node12/.lake && ln -s "$PWD/.lake/packages" ../wt-node12/.lake/packages
```

**Skills in a worktree.** Codex looks for skills in `.agents/skills` (and
`.claude/skills`) from its working directory up to the top of its Git tree, and
a worktree is a tree of its own: unless the project commits its skills, a
worker there sees none. Link them in, with `SKILLS` the absolute path of the
skills Codex workers read (the project's `.agents/skills`), and keep the link
out of Git:

```sh
[ -e ../wt-node12/.agents/skills ] || { mkdir -p ../wt-node12/.agents &&
  ln -s "$SKILLS" ../wt-node12/.agents/skills; }
x=$(git rev-parse --git-common-dir)/info/exclude; mkdir -p "${x%/*}"
grep -qx '/.agents/' "$x" 2>/dev/null || echo '/.agents/' >> "$x"
```

Launch the worker with `--cd ../wt-node12`; the task directory stays in the
coordinator's checkout.

The coordinator makes the integration commits: it reviews the diff, runs
`scripts/merge_check.py` in the worktree (exit 1 on a probe command, `sorry` or
axiom the worker added, or a name already declared elsewhere in the project),
commits on the worktree's branch, merges with `git merge --no-ff`, recompiles,
and removes the worktree and its branch once the node is sealed.

Closing or losing the coordinator's session can stop its workers. Keep the
machine awake for the whole campaign with `caffeinate` on macOS; on a Linux
server, keep the session in `tmux` or Remote Control
([profile](claude-profile.md#apply-the-settings)).

## Choose the Codex account

With several Codex accounts, log each in under its own `CODEX_HOME`
(`CODEX_HOME=~/.codex-secondary codex login`), keep their folders (`config.toml`, MCP
servers, `AGENTS.md`) alike, and list them in
`~/.config/lean-orchestrator/codex-accounts.json` with their relative `weight`
and optional quota floors (format and selection rule in the docstring of
`codex_quota.py`). Without the file, the launcher uses the default
`CODEX_HOME`.

With the file, a launch without `--provider` reads every account:
`--account auto`, the default, picks the eligible account with the most
weighted headroom above its floors; `--account NAME` uses that account if
eligible. `settings.json` records it under `codex_account`.
- Exit 75: no account qualifies, nothing launched; apply the profile's
  [quota reserves](claude-profile.md#quota-reserves).
- Exit 2 with each account's error: no account could be read (Codex CLI
  missing or changed, a login lost). Fix that; it is not a quota floor.
- A `--resume` runs under the account that holds the session, and exits with
  75 if that account is below a floor.

## Use Open Math OS models

`--provider openmathos` sends the worker's model calls to Open Math OS
(`https://os.openmathmodel.org/v1`) instead of OpenAI, without changing the
user's `config.toml`; `--ignore-user-config` still applies. Everything else is
unchanged.

- **Model API key.** The user creates a Model API key (`nuc_ak_…`) and stores
  it in the macOS Keychain under the service name `OPENMATHOS_API_KEY`
  (`security add-generic-password -a "$USER" -s OPENMATHOS_API_KEY -w`, which
  prompts for it), or exports it under that name. A Linux machine has no
  Keychain: there the user stores it in the mode-600 key file
  `~/.config/lean-orchestrator/openmathos.env`, which the launchers read when
  no Keychain item exists. The launcher gives it only to
  the worker and refuses to start without it. Never ask for the key in chat,
  write it to a file or pass it on a command line, except for that key file,
  which the user writes ([worker node guide](remote-node.md#prepare-the-node-once)).
- **Models.** Identifiers have the form `vendor/model`, such as
  `moonshotai/kimi-k3.1-pro`; the list is at
  `https://os.openmathmodel.org/v1/models` with the key. Request an effort the
  model supports (Kimi: `low`, `high`, `max`), and report a mismatch in
  `settings.json`.
- **Quota.** Calls count against the user's Open Math OS team quota, which
  `codex_quota.py` does not read. The launcher reads it with the Platform key
  `OPENMATHOS_PLATFORM_KEY` (environment, Keychain or key file, never given to
  the worker); without that key no Open Math OS worker starts. It launches nothing
  (no attempt is created) and exits with 75 below the floor (5% of the team's
  weekly quota) or when the quota cannot be read. A running worker may finish
  below the floor: the launcher stops it only below the stop (2%) or after
  three unreadable readings in a row, and exits with 75 (reason under
  `openmathos_quota` in `settings.json`). Lower `--floor-percent` or
  `--stop-percent` only on the user's instruction. A stopped worker keeps its
  worktree; its task waits, and its session is resumed once the quota is back
  above the floor
  ([Open Math OS unavailable](claude-profile.md#open-math-os-unavailable)).
- **First launch.** Claude Code's auto mode may refuse it. Do not work around
  a refusal: ask the user to allow it, for instance with a rule in
  `.claude/settings.local.json` such as
  `Bash(python3 -I .claude/skills/lean-orchestrator/scripts/codex_worker.py launch * --provider openmathos *)`.

```sh
python3 -I "$SKILL_DIR/scripts/codex_worker.py" launch \
  --task-dir .orchestration/omm-node12 --provider openmathos \
  --model moonshotai/kimi-k3.1-pro --effort high
```

With this provider the launcher stops the worker and its builds at 45 minutes
by default (`--max-minutes` sets another limit for any worker, `0` none), then
exits with 124 and records `time_limit_reached`; the profile says when a
timeout that left compiled work is resumed rather than counted as a failed
attempt. An editing worker that ended by itself, changed no file and left a
final message under 300 bytes most likely never received its brief: the
launcher reports a void result (`void_result`), with its own exit code.

A 401 naming `nuc_ak_` means the key is missing, invalid or not a Model API
key; a 429 or other refusal means the quota or service is unavailable. Report
it and keep the task waiting for Open Math OS
([Open Math OS unavailable](claude-profile.md#open-math-os-unavailable)); do
not route it to Luna.

## Wait and follow up

The launcher's exit is the completion signal. After a resume or compaction,
inspect an attempt instead of trusting memory:

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/codex_worker.py" status --task-dir .orchestration/luna-node12
```

It reports `finished` with the exit code, `running`, `interrupted` (no
`exit-status`, process gone: unfinished, so continue from a handoff brief in a
new attempt) or `unverified` (check by hand). `tail` on `events.jsonl` shows
live progress.

For a follow-up, such as a coordinator-run check's output or a revised brief,
write it to a file and launch a new attempt with
`--resume <SESSION_ID> --brief <file>`, the same model, and the follow-up
effort of the [settings table](claude-profile.md#editable-settings) (the
original effort otherwise). The session id is the `thread_id` of the first
event in `events.jsonl`. `codex queue --thread <SESSION_ID> --message '...'`
may reach a running session; verify it with the installed client first.

## Collect and hand off

Check the exit code, `result.md`, and whether the requested result was
actually produced. Whatever they say, review every diff and run the target
checks before integration.

`settings.json` gives the confirmed model, effort and token usage (missing
values stay unknown) and flags a mismatch with the request. The usage is the
Codex session's total, also after a cancellation: a resumed attempt's own usage
is the difference with the attempt it resumed. Add these settings and any
mismatch to the attempt's line in its task row
([settings report](claude-profile.md#settings-report)), then release the
task's slots and file ownership.

To cancel, always use the launcher, never a signal to a remembered PID:

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/codex_worker.py" cancel --task-dir .orchestration/luna-node12
```

It stops the worker and every descendant, builds included. It exits with 0
when none remain, 2 with the survivors otherwise, and 3, signalling nothing,
when the attempt is `unverified`. Release compilation slots and files only
after exit 0; after 2 or 3, inspect the reported processes and ask the user
before stopping anything not provably part of the attempt. If the launcher and
the worker were both killed abruptly, check for remaining `lake` or `lean`
processes in the project before reusing the slot. Stopping the background
command also stops the worker; use `cancel` when the launcher may be gone.
Preserve outputs and edits; never terminate unrelated processes.

## Read subscription quotas

Use this at the quota checkpoints of the
[Claude profile](claude-profile.md#quota-reserves). Neither reading calls a
model or consumes quota.

**Codex**, with an absolute `SKILL_DIR` outside the project:

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/codex_quota.py" --json
```

With an accounts file, `--all` reads every account; `--choose` also prints the
one a launch would use. The script prints each window (five-hour, weekly) with
used and remaining percentages, reset and observation times. When it reports
`server_block` true, launch no Codex work, even if the reached limit seems
unrelated to the task. It needs a Codex CLI logged in with ChatGPT, not an API
key. If it fails, read the latest `rate_limits` event in the newest file under
`~/.codex/sessions/` (observed at its timestamp), or ask the user for
`/status`.

**Claude.** `claude -p /usage`, with the account's `CLAUDE_CONFIG_DIR` (the
default folder for the coordinator's own account), runs no model and gives the
five-hour window, the weekly window for all models and any model-specific
weekly windows, with percent used and reset times; so does the desktop app's
usage view. Only if both fail, ask the user for `/usage` and report that the
Claude reserves were not checked.

Per-session cost, duration and token counters are not window readings. When a
scheduling decision needs it, record in the campaign notes the observation
time, window labels, percentages used, reset times and timezone, converting
used to remaining. Resolve relative reset labels against the observation time.
An ambiguous reset, or a missing or stale reading, stays unknown: apply the
profile's fallback rules. A reading establishes observability, not automatic
enforcement of the reserves.

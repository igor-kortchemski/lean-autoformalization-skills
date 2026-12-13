# Delegate a bounded task to a Gemini worker

Read this when the coordinator assigns work to Gemini (`agy`, the Antigravity
CLI): a routine node or a hard node while Codex is short, or a review by a
fourth model family. Each role's model and effort are in the profile's
[settings table](claude-profile.md#editable-settings), the shared limits in
the same [profile](claude-profile.md). The brief, the worktree, the owned
files and the integration are those of a
[Codex worker](codex-worker.md#prepare-one-short-brief): this guide gives only
what differs. `SKILL_DIR` is as in that guide.

## Authorization

`agy` runs locally and sends its inputs to Google. Gemini needs its own
authorization, for this kind of project and material: Codex's or Open Math
OS's does not cover it. The user may set a quota floor and a number of runs at
once: the launcher's `--floor-weekly`, `--floor-five-hour` and
`--max-parallel` default to 10%, 5% and 4; never raise them without the
user. Antigravity's terms do not support `agy` driven by another agent on
consumer plans: rely on an authorization that accepts it.

## When to use it

- **Routine node while Codex is short** (every Codex account near its floor,
  [wave check](claude-profile.md#quota-reserves)), or while Kimi's Open Math OS
  quota is short: Gemini Neon `high`.
- **Hard node while Codex is short:** Gemini Carbon `high`, otherwise the node
  waits for Sol or goes to an Opus Claude worker
  ([Routes](claude-profile.md#routes)).
- **Review:** a read-only Gemini attempt is a reviewer from a fourth model
  family, for work by Claude, GPT or Kimi agents, when Sol is unavailable.
- Not for work whose material Gemini's authorization excludes, and not to
  replace Kimi's routine route while Open Math OS has room.

## Launch

From the project root, in the foreground of one background command with
`timeout: 7200000`, as for Codex (the default, 30 minutes, stops the worker):

```sh
python3 -I "$SKILL_DIR/scripts/gemini_worker.py" launch \
  --task-dir .orchestration/gemini-node12 --cd ../wt-node12 \
  --model gemini-4-neon-high --allow-command 'lean-build Project.Node12'
```

- `--allow-command` grants each check the brief grants, matched by token
  prefix (repeatable); an editing attempt needs at least one. Compile through
  [`lean-build`](remote-node.md#build-gate) where the machine has it: its waits
  do not count against the time limit (45 minutes by default).
- `--mode read-only` runs `agy` in plan mode, with the read-only rules and no
  edit; give it the probes it may run, or none. It can read files but not list
  folders: the brief names every file it may read by its exact path.
- `--add-dir DIR` lets the worker read a further folder, such as a reference
  shelf the user's instructions name. `agy` then starts its shell in the
  alphabetically first of its folders, `../source` before `../work` say: the
  launcher's rules tell the worker to run each command as
  `cd <its folder> && COMMAND`, which `agy` accepts when COMMAND is granted.
- `--wait-slot MINUTES` waits that long for a free slot, checking every 10
  seconds, instead of exiting at once with 9; it reads the pool again after a
  wait. Use it rather than a wait loop of your own.
- `agy` runs without its sandbox, which would hide Lake and the Mathlib cache:
  the permission rules are the limit. An action outside them is refused by
  `agy`, which goes on; `settings.json` lists those notices under
  `soft_denied`. A needed check that was refused is the brief's omission: add
  it to `--allow-command` for the next attempt.

The launcher appends the standard rules of every attempt, a rule against
ending on a plan, and the commands allowed, to a first brief. It launches nothing below the Gemini pool's floors
or with the pool unreadable (exit 75), or while the most Gemini attempts
allowed already run on the machine (exit 9). The attempt directory holds
`result.md`, `settings.json` (model, `agy`'s status, turns, tokens, the pool
before and after, gate waits, `soft_denied`, `void_result`), `response.json`,
`stderr.log` and `agy.log`. `status` and `cancel` work as for Codex. Exit
codes: `agy`'s own, 124 at the time limit, 75, 9, 2 when a check before the
start fails, 126 or 127 when `agy` cannot run.

`agy models` lists the models, the effort in each id (`gemini-4-neon-high`,
`gemini-4-carbon-high`). `agy usage` reads the pool without a model call: all
Gemini models share one weekly and one five-hour window.

## Collect

As for a [Codex worker](codex-worker.md#collect-and-hand-off): compare the
diff with `result.md`, run `merge_check.py`, seal by phase 5. Read
`soft_denied` and the exit status first: a run that reached its time limit or
had its check refused has not shown its proof compiles. A `result.md` that
announces next steps ("Next, I will write and compile…") with no build
reported is a void result even when files changed: relaunch once, with the
draft and its compiler errors in the brief. `num_turns` is 1 for every
attempt in `agy`'s print mode and tells nothing. Gemini's family is
distinct from Claude, GPT and Kimi for [independence](claude-profile.md#routes).

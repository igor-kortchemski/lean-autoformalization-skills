# Worker node over SSH

A worker node is a second machine of the user's that runs Codex or Claude
workers, reached over SSH. The coordinator stays on its machine and decides
every launch; integration builds stay there, apart from a
[landing on the node](#land-a-group-on-the-node). Use a node when local
compilation stays saturated (builds waiting 15 to 30 minutes for a `lean-build`
slot) or the local [caps](claude-profile.md#local-resources) are reached while
useful independent work remains. Initialise a project on the node at its first use (`init`) and record
it in the plan; send the node dependency-ready work that needs only the
project; report and skip an unreachable node. The bundled
[`node_worker.sh`](../scripts/node_worker.sh) does each step below over SSH;
its header lists the commands and environment variables.

## Authorization

A worker on the user's own machine sends nothing to a new provider: the
worker's provider authorization and the project's restrictions apply as on the
coordinator's machine. Copying the project's ignored sources to the node keeps
them on the user's machines; never copy them anywhere else.

## A coordinator on Linux

The coordinator itself may run on a Linux server of the user's. Its accounts
are prepared as for a node, below: Codex and Claude credentials in files, and
the Open Math OS keys in the user's mode-600 key file, which `codex_worker.py`,
`vm_worker.py` and `openmathos_quota.py` read when the environment and the
Keychain have none. The server reaches the node by its Tailscale address, with
a key of its own authorized on the node.

## Prepare the node once

- **Access.** Key-based SSH, for example through Tailscale. A VPN client that
  runs only inside a desktop session, such as the Tailscale app on macOS,
  leaves the node unreachable after a restart until someone logs in: report it
  unreachable rather than retrying in a loop. Run commands on the node in a
  login shell, as the script does.
- **Same paths.** The same user and project folder under the home directory on
  both machines, so that absolute source paths in briefs hold.
- **Tools.** Lean through `elan`, `tmux`, `flock` or GNU parallel's `sem`
  (see [Build gate](#build-gate)), the coordinator's
  Python version for the launchers and the landing tools, and the skills,
  synchronized or installed. A non-interactive SSH shell may find the system's
  older `python3` first: call the right one by absolute path.
- **Accounts, with credentials in files**, since SSH cannot open the macOS
  Keychain. The checks below call no model.
  - Codex: log in each account under its own `CODEX_HOME`, with
    `cli_auth_credentials_store = "file"` in its `config.toml`, and copy the
    [accounts file](codex-worker.md#choose-the-codex-account). Check with
    `codex_quota.py --all` over SSH.
  - Claude: log in each worker account from an SSH session, not at the node's
    desk, so that the login goes to `<CLAUDE_CONFIG_DIR>/.credentials.json`.
    Check with the `claude-workers` `doctor` over SSH. Install its launcher and
    registry, and split each account's ceiling between the machines: each
    counts only its own workers. The script forwards
    `CLAUDE_CODE_ORGANIZATION_UUID`, so the launcher still refuses the
    coordinator's own organization.
  - Open Math OS: a Kimi worker needs the Model API key (`OPENMATHOS_API_KEY`)
    and, for quota readings, the Platform key (`OPENMATHOS_PLATFORM_KEY`). The
    user stores both in `~/.config/lean-orchestrator/openmathos.env` on the
    node, mode 600, one `NAME=value` line each, typed at prompts that do not
    echo them; the agent never asks for, reads or writes the keys:

    ```zsh
    ( umask 077; mkdir -p ~/.config/lean-orchestrator
      read -rs 'a?Model API key (nuc_ak_...): '; print
      read -rs 'p?Platform key (nuc_oc_...): '; print
      print -r -- "OPENMATHOS_API_KEY=$a"$'\n'"OPENMATHOS_PLATFORM_KEY=$p" \
        > ~/.config/lean-orchestrator/openmathos.env )
    ```

    `node_worker.sh launch` loads the file only into a run with an argument
    containing `openmathos`, and fails that run if the file is missing or
    readable by others. Prefer a Model API key created for the node, and a
    Platform key limited to usage readings if Open Math OS offers one. Check
    with a launch of `openmathos_quota.py`. Without the file, the node runs no
    Kimi worker: route Kimi to the coordinator's machine or the VM.
- **Build gate.** Install [`lean_build.sh`](../scripts/lean_build.sh) as
  `lean-build` on the node's `PATH`, its defaults set to the measured values
  (below). Update this separate copy when a release changes the script.
- **Project.** `node_worker.sh init <project>` creates the node's repository
  (every branch, the hooks, the Mathlib cache, a first build) and the local
  remote, whose one push URL, after Git's `insteadOf` rewriting, must be
  exactly `user@host:<path>` for this project. Then copy the ignored sources
  workers read with `node_worker.sh sync <project> <path>...`, leaving out
  virtual environments and caches.

## Build gate

On the node, workers compile only through `lean-build <target>`, never
`lake build`: at most a fixed number of builds run at once, each with
`LEAN_NUM_THREADS` threads, and the others wait for a slot. Grant it to Claude
workers with `--allow-command 'lean-build <target>'`. The header of
`lean_build.sh` gives the mechanics.

Use `flock` on a shared local filesystem for workers in separate PID
namespaces, including Linux sandboxes. A lock lasts until the last process
holding the slot exits. Without `flock`, the script falls back to GNU
parallel's `sem`, suitable when workers share a PID namespace. Otherwise
two builds can have the same PID and block each other. Use the same backend,
slot directory and slot count for all workers on a machine. Let running
and queued builds finish before switching backends, since each sees only
its own slots.

For a [landing](campaign-phases.md#landing-a-group) on the same machine,
`lean-build --pause` makes new builds wait and returns once no admitted build
runs; `lean-build --resume` lets them go on. A pause older than three hours is
ignored. Renew it during longer landings.

The Codex and Gemini launchers credit observed waits up to the original
time budget. The `flock` gate appends `{"pid": P, "asked": T0, "waiting": T}`
to `LEAN_GATE_WAIT_FILE` on each poll and
`{"pid": P, "asked": T0, "admitted": T1}` on admission, in epoch seconds.
An unfinished wait counts through its last recorded poll. Gates that omit
`waiting`, including the `sem` fallback, need the same PID namespace as the
launcher to track open waits. The Claude launcher ignores these notes.

Measure before choosing the slots and threads: rebuild one representative
module a dozen times, one, two, three and four at a time, compare the total
time and `memory_pressure`, and keep the setting past which throughput stops
growing. Measure again for a project whose modules take minutes or several GB.
Count up to about one agent per slot, plus one.

## Run a task on the node

Below, `N` is `zsh <path>/node_worker.sh`, with `LEAN_NODE` (`user@host`),
`LEAN_NODE_ROOT` (the projects' folder under the home directory) and
`LEAN_NODE_REMOTE` (the local remote's name) set. Every command exits with 2
and "unreachable over SSH" when the connection fails.

1. **Before a batch:** commit on the coordinator's machine, then `N status`
   (launch nothing when free memory is under 30%; remove merged worktrees when
   disk space runs short), then `N sync <project> [changed ignored paths]`,
   which pushes the current branch and rebuilds the node's checkout. When
   `sync` or `init` exits with 2, start no worker from that checkout. Keep the
   node's checkout clean and never edit it.
2. **Per task:** `N worktree <project> <task> [base]` creates branch
   `wt-<task>` in `<project>-wt/<task>`, with `.lake` cloned as in the
   [worktree recipe](codex-worker.md#launch-with-the-bundled-launcher) and the
   sources `.worktree-sources` lists (sync them first). For a task that imports
   uncommitted files (sealed suppliers not yet integrated), first run
   `N snapshot <project> <task> <module>...`: it commits HEAD plus the
   uncommitted files of the modules' import closure (found by
   `scripts/import_closure.py`), without touching the checkout, pushes it as
   `snap-<task>` (kept locally as `refs/node-snapshots/<task>`) and prints its
   hash for the plan. Then `N worktree <project> <task> snap-<task>`.
3. **Brief:** as for a local worker, plus the worktree path, the `lean-build`
   command, the sources by absolute path, and no commit by the worker.
4. **Launch** as one background command, with a `timeout` as for
   [Codex](codex-worker.md#launch-with-the-bundled-launcher):
   `N launch <project> <task> <local brief> -- <launcher command>`. The brief
   goes to the node's `.orchestration/<task>/brief.md`; the launcher command
   runs from the node's project root, with `--task-dir .orchestration/<task>`
   and `--cd` the worktree. It waits, prints the launcher's summary and exits
   with its code; the worker runs in `tmux` (socket `workers`, session `w`) and
   survives a dropped connection. After 30 minutes without the node
   (`LEAN_NODE_WAIT_RETRY_MINUTES`) the wait exits with 69 while the worker
   goes on: report it to the user, and run `N wait <project> <task>` once the
   node is back. A task name serves once: follow a run with `wait`, and give a
   resumed attempt a new name.
5. **Check:** the attempt's files are in the node's `.orchestration/<task>/`.
   Review the worktree's diff over SSH, and run `scripts/merge_check.py` in the
   worktree and the targeted checks through `lean-build`; the worker's report
   is not evidence. Copy the attempt folder back into the local
   `.orchestration/` for the token ledger.
6. **Bring back:** commit in the node's worktree, with the identity the
   project's public history should carry, run `N fetch <project> <task>`, then
   merge and recompile on the coordinator's machine. From a snapshot, take back
   only the worker's change, `git diff <snapshot> wt-<task>` applied or
   cherry-picked; never merge the snapshot itself.
7. **Clean up:** `N remove <project> <task>` once merged (it also deletes
   `snap-<task>` on the node, not the local ref), then delete the local branch.

To stop a worker, run its launcher's `cancel` on the node, from the project's
root, in a login shell.

Habits for long jobs on another machine:
- detach with `ssh -n` and `nohup … < /dev/null`;
- write a `pkill` pattern that cannot match the `ssh` command carrying it;
- claim shared work atomically, with Bash's noclobber (`set -C; : > claim`) or
  `mkdir`;
- collect a machine's logs and results before deleting it.

**A checkpoint sweep on two machines**
([Checkpoint sweep](campaign-phases.md#checkpoint-sweep)):
- **Setup.** Each machine needs a clean, built, linked worktree at the
  checkpoint's commit, the same `freeze_check.py`, and a copy of the whole
  sweep folder (the manifest and its copy of the records).
- **Runs.** Each machine runs `checkpoint_sweep.py run` on its part, then on the
  other's with `--reverse`. The library check runs in part 0 only.
- **Results.** Copy each machine's `results-<host>.jsonl` to the other, both
  ways, while they run: a run skips what the other has passed. `status` on
  either reads the union.
- **Memory.** On a node with less memory, lower `--batch` and `--chunk` and
  raise `--min-free-gb`; `--jobs` stays at 1 unless the node has room for two
  Lean sessions.

## Land a group on the node

A [landing](campaign-phases.md#landing-a-group) run on the node leaves the
coordinator's machine available to its workers. Use a project wrapper to
supply the candidate's inputs and run the steps below. The coordinator
checks the evidence for each step.

1. **One landing at a time** across both machines. A reservation taken at
   launch on both machines is released after the local acceptance, or once a
   failed attempt is abandoned. While it stands, a second launch refuses, the
   local fallback included.
2. **Preview** before each launch: copy and verify the inputs on the node and
   compare the candidate's files, without building. It takes minutes and
   catches tool errors before an hour of node time.
3. **What the node needs:**
   - the base, pushed and built with `N sync`;
   - the uncommitted inputs of the candidate's commits (sealed files,
     contracts, prepared files), copied into a folder for this attempt with a
     SHA-256 manifest checked on arrival;
   - its own copy of the active records for this attempt, never a node-wide
     copy that may be stale;
   - the coordinator's toolchain, packages, checker and Python version.
4. **On the node,** detached and writing a final result file: the candidate
   in a worktree of its own, the seed from the node's kept worktree (otherwise
   from the node checkout's build), the per-member checks, and the sweep with
   the library check. The node's gate serves the landing: hold the node's other Lean jobs
   until the sweep ends.
5. **Bring back** before anything lands. Fetch the candidate branch under a
   ref of its own, copy back the run folder, the sweep and the new records, and
   check their checksums. Check that the candidate's commits start at the base
   the launch recorded, that the local branch has not moved since (or only in
   `--may-change` paths, which the landing's step 5 merges), and that `status`
   passes on the fetched sweep. Then land and commit the index on the
   coordinator's machine, never on the node.
6. **Keep** the node's landing worktree, with its `.lake`, as the next seed,
   outside every worker's write scope.
7. **On failure,** keep the evidence and confirm that no landing process
   remains on the node. Save a failed candidate under another ref and delete
   its branch on the node. Abandon the attempt and release the reservation
   before committing a fix, then preview and launch again. A run whose state is
   unknown, the node being unreachable, keeps its reservation until the node is
   back or known to be off. When the node cannot be used, land locally with a
   pause.

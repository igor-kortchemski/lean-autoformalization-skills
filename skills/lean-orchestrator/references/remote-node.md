# Worker node over SSH

A worker node is a second machine of the user's that runs Codex or Claude
workers, reached over SSH from the coordinator's machine. The coordinator stays
where it is and decides every launch; integration builds stay on its machine.
Use a node when local compilation is saturated or the workers wanted exceed the
local [caps](claude-profile.md#local-resources). The bundled
[`node_worker.sh`](../scripts/node_worker.sh) does each step below over SSH.

## Authorization

A worker on the user's own machine sends nothing to a new provider: the
worker's provider authorization and the project's restrictions apply as on the
coordinator's machine. Copying the project's ignored sources to the node keeps
them on the user's machines; never copy them anywhere else.

## Prepare the node once

- **Access.** Key-based SSH from the coordinator's machine, for example through
  Tailscale. A VPN client that runs only inside a desktop session, such as the
  Tailscale app on macOS, makes the node unreachable until someone logs in
  after a restart: report it unreachable rather than retrying in a loop.
  Non-interactive SSH commands get a minimal `PATH`: run any command on the
  node by hand in a login shell, as the script does.
- **Same paths.** The same user and the same project folder under the home
  directory on both machines, so that absolute source paths in briefs hold.
- **Tools.** Lean through `elan`, `tmux`, GNU parallel (for the build gate), a
  `python3` that runs the launchers, and the launchers themselves (the skills,
  synchronized or installed).
- **Accounts, with their credentials in files.** SSH sessions cannot open the
  macOS Keychain, even while the user's desktop session is open.
  - Codex: log in each account under its own `CODEX_HOME`, with
    `cli_auth_credentials_store = "file"` in that folder's `config.toml`, and
    copy the [accounts file](codex-worker.md#choose-the-codex-account).
    Check over SSH with `codex_quota.py --all`, which calls no model.
  - Claude: log in each worker account from an SSH session, where Claude Code
    stores the login in `<CLAUDE_CONFIG_DIR>/.credentials.json`; a login made
    at the node's desk goes to the Keychain and is invisible over SSH. Where
    a Claude worker launcher is installed (none is included), install it on
    the node too, check it over SSH without calling a model, and split each
    account's ceiling between the machines: each machine counts only its own
    workers. The script forwards `CLAUDE_CODE_ORGANIZATION_UUID`, so a
    launcher that refuses the coordinator's own organization still can.
  - Open Math OS: a Kimi worker needs the Model API key
    (`OPENMATHOS_API_KEY`) and, for the launcher's quota readings, the
    Platform key (`OPENMATHOS_PLATFORM_KEY`). The user stores both on the node
    in `~/.config/lean-orchestrator/openmathos.env`, mode 600, one
    `NAME=value` line each, typing them at prompts that do not echo them; the
    agent never asks for, reads or writes the keys:

    ```zsh
    ( umask 077; mkdir -p ~/.config/lean-orchestrator
      read -rs 'a?Model API key (nuc_ak_...): '; print
      read -rs 'p?Platform key (nuc_oc_...): '; print
      print -r -- "OPENMATHOS_API_KEY=$a"$'\n'"OPENMATHOS_PLATFORM_KEY=$p" \
        > ~/.config/lean-orchestrator/openmathos.env )
    ```

    `node_worker.sh launch` loads the file only into a run with an argument
    containing `openmathos`, so other workers on the node do not see the keys,
    and fails that run if the file is missing or readable by others. Prefer a
    Model API key created for the node, which can be revoked on its own. The
    Platform key also controls the user's VM and projects: use a key limited
    to usage readings if Open Math OS offers one. Check with a launch of
    `openmathos_quota.py`, which calls no model. Without the file, the node
    runs no Kimi worker: route Kimi to the coordinator's machine or the VM.
- **Build gate.** Install [`lean_build.sh`](../scripts/lean_build.sh) as
  `lean-build` on the node's `PATH`, with its defaults set to the measured
  values (below).
- **Project.** `node_worker.sh init <project>` creates the node's repository
  (every branch, the hooks, the Mathlib cache, a first build) and the local
  remote, so that later pushes update its checkout. `init` and `sync` push
  only through a remote whose one push URL, after Git's rewriting
  (`insteadOf`), is exactly `user@host:<path>` for this project, and refuse a
  remote of that name that would reach anywhere else. Then copy the ignored sources that workers read with
  `node_worker.sh sync <project> <path>...`, leaving out virtual environments
  and caches.

## Build gate

On the node, workers compile only through `lean-build <target>`, never
`lake build`: at most a fixed number of builds run at once on the machine,
each with `LEAN_NUM_THREADS` threads, and the others wait for a slot, whether
their worker is sandboxed or not (mechanics in the header of `lean_build.sh`).
Grant it to Claude workers with `--allow-command 'lean-build <target>'`.

Measure before choosing the slots and threads: rebuild one representative
module a dozen times, one, two, three and four at a time, and compare the total
time and `memory_pressure`; keep the setting past which throughput stops
growing. Measure again for a project whose modules take minutes or several GB.
Count up to about one agent per slot, plus one: an agent spends most of its
time waiting for its model.

## Run a task on the node

Below, `N` is `zsh <path>/node_worker.sh`, with `LEAN_NODE` (`user@host`),
`LEAN_NODE_ROOT` (the projects' folder under the home directory) and
`LEAN_NODE_REMOTE` (the local remote's name) set.

1. **Before a batch:** commit on the coordinator's machine, then
   `N status` (launch nothing when free memory is under 30%; remove merged
   worktrees when disk space runs short), then
   `N sync <project> [changed ignored paths]`. It pushes the current branch,
   which the node's checkout follows, and rebuilds that checkout. Keep the
   node's checkout clean and never edit it.
2. **Per task:** `N worktree <project> <task> [base]` creates branch
   `wt-<task>` in `<project>-wt/<task>` with its `.lake` cloned, on APFS by
   `cp -c`, elsewhere by `cp --reflink=auto`, as in the
   [worktree recipe](codex-worker.md#launch-with-the-bundled-launcher), and with
   the ignored sources that the project's committed `.worktree-sources` lists
   (sync them first): a Claude worker's file tools stay inside its worktree.
3. **Brief:** as for a local worker, plus the worktree path, the `lean-build`
   command, the sources by absolute path, and no commit by the worker.
4. **Launch** as one background command:
   `N launch <project> <task> <local brief> -- <launcher command>`. The brief
   goes to the node's `.orchestration/<task>/brief.md`; the launcher command
   runs from the node's project root, with `--task-dir .orchestration/<task>`
   and `--cd` the worktree. The command waits, prints the launcher's summary
   and exits with its code. The worker runs in a `tmux` window (socket
   `workers`, session `w`), so a dropped connection does not stop it. The
   wait reconnects by itself every minute; after 30 minutes without the node
   (`LEAN_NODE_WAIT_RETRY_MINUTES`) it exits with 69 while the worker goes
   on, and `N wait <project> <task>` waits again once the node is back.
   Report a node unreachable that long to the user. A task name serves once:
   `launch` reserves it on the node and refuses it while it holds a run,
   running or finished, so follow a run with `wait` and give a resumed attempt
   a new task name. Every command exits with 2 and "unreachable over SSH" when
   the connection fails, and `sync` and `init` exit with 2 when the node's
   checkout or build fails: start no worker from that checkout.
5. **Check:** the attempt's files are in the node's `.orchestration/<task>/`.
   Review the worktree's diff over SSH, run `scripts/merge_check.py` in the
   worktree and the targeted checks through `lean-build`; the worker's report
   is not evidence. Copy the attempt folder back into the local
   `.orchestration/` so that the token ledger counts it.
6. **Bring back:** commit in the node's worktree (with the identity the
   project's public history should carry), `N fetch <project> <task>`, then
   merge and recompile on the coordinator's machine as for any worker.
7. **Clean up:** `N remove <project> <task>` once merged, and delete the local
   branch.

To stop a worker, run its launcher's `cancel` on the node, from the project's
root, in a login shell.

Habits for long jobs on another machine, node or server:

- detach with `ssh -n` and `nohup … < /dev/null`, so that nothing waits on the
  terminal;
- write a `pkill` pattern that cannot match the `ssh` command carrying it;
- claim shared work atomically, with Bash's noclobber (`set -C; : > claim`) or
  `mkdir`;
- collect a machine's logs and results before deleting it.

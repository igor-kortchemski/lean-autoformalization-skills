# Open Math OS VM worker

> **Unofficial and unsupported.** `vm_worker.py` drives the VM through the
> Open Math OS web app's own protocol, which is not documented, and reads
> quotas through the Platform API, which is not publicly documented either.
> Open Math OS does not endorse or support this route; it may break or be
> refused at any time. Use it only where the user accepts that risk, within
> Open Math OS's terms, and fall back to the browser or to local workers when
> it fails.

An Open Math OS team has a cloud VM (in November 2026: 4 CPUs, 16 GB of
memory, Lean 4 and Mathlib preinstalled) and a hosted agent that works on it with a shell. A VM
worker is one chat of that agent in an Open Math OS project: it writes and
compiles Lean on the VM, so it uses no Codex quota, no Claude slot and no local
compilation. The coordinator prepares a package, follows the run and
re-verifies the result locally before integration. This differs from the
[Codex worker on Open Math OS](codex-worker.md#use-open-math-os-models), which
only routes a local worker's model calls to Open Math OS and compiles locally.

## When to use it

- A short task (one dependency-ready node, a few minutes of model time) whose
  frozen statements and dependencies can be shipped as a self-contained subset
  of the project, when local compilation and the worker nodes are full.
- Not for hard or long tasks: a VM run re-sends its whole context at every
  model call, so a long run spends a large share of the team's week and hits
  its caps; such runs came back partial and were finished by Sol. Hard nodes
  follow the profile's [routes](claude-profile.md#routes).
- Before a launch, read the Open Math OS quota and compare the run's token cap
  with what one percent of the team's week represents; after it, note the
  share it used in the plan.

The model and effort are those of the VM row of the profile's
[settings table](claude-profile.md#editable-settings). Not for audits: they
stay on the local machine, as the profile assigns them.

## Authorization

Sending project material to the VM, as an uploaded archive, is a separate
channel from Codex workers. An authorization for "Open Math OS through Codex
workers" does not cover it. The VM channel is authorized by a section of the
project's `CLAUDE.md` or `AGENTS.md`, next to the authorization for Codex
workers, with the same material and exclusions, or by a standing authorization
of the user that names this channel. Without either, ask the user before the
first VM run of the project and record the answer in such a section. Never
send unpublished coauthor material without explicit permission. Create each VM
project with **Model training off**; the setting is per project, and
`vm_worker.py` sets and checks it before sending anything.

A section such as the following works; name the project's actual material, and
add any source to ask about first:

```markdown
## Authorization for the Open Math OS VM

At the user's explicit request on <date>, the Claude coordinator is authorized
to run VM workers on the user's Open Math OS team VM, launched with
`vm_worker.py` through the Platform API or, as a fallback, in the browser. It
may upload to that VM, in projects created with model training off, a package
of the material a node needs (<Lean source, compiler and axiom output, project
notes, and the relevant passages of the paper's sources>) and send the worker's
brief; the hosted agent writes and compiles Lean there, and Open Math OS routes
its model calls to the model vendors it uses. Unpublished coauthor material is
excluded unless the user says otherwise. This excludes credentials, unrelated
private files and other projects' material, and does not authorize publication
or unrelated external actions. A run may download, inside its own work
directory on the VM, the Lean toolchain and Mathlib cache the project pins when
the VM's preinstalled ones differ. Each run deletes its work directory on the VM
after its handoff. Reuse this authorization within its scope without asking
again; later user instructions remain binding.
```

Claude Code's auto mode may refuse the first launch of `vm_worker.py` in a
project, since it sends project material to a new provider. Do not work around
a refusal: ask the user to allow the launcher, for instance with a project rule
in `.claude/settings.local.json` such as
`Bash(python3 -I .claude/skills/lean-orchestrator/scripts/vm_worker.py *)`,
written with the path the coordinator actually uses.

## Prepare the package

Build the package from the state a worker would find, never from a later one.
Steps 2 and 3 matter for a replay of a node already solved, where a later
state holds the solution; for a node never solved, the current sealed state is
that state, and they reduce to shipping the frozen statements with their holes
and the owned files as their current stubs:

1. Take the import closure of everything the worker may use (the sealed
   modules, the frozen `Defs` and statements file, finished providers), plus
   the Lake files (`lakefile.toml`, `lean-toolchain`, `lake-manifest.json`) of
   the project and of every local path dependency, without `.lake` or `.git`.
   Include all sealed modules the worker could use, not only those the known
   solution imports.
2. Restore the frozen statements file with its registered holes from the freeze
   record, and the owned provider files as the stubs they were. Every module
   that imports an owned file and was proved later becomes a stub too.
3. Remove every trace of the solution. Check that no shipped file contains a
   proof of the targets, and that no shipped source changed after the
   reference attempt started. Ship guidance without status paragraphs added
   after the fact.
4. Ship the rules file with paths relative to the project root, the
   `lean-workflow` skill, `freeze_check.py` and the freeze record.
5. Precheck locally on a copy, with clones of the local `.lake` caches
   (`cp -cR` on APFS). The stub state must build with exactly the registered
   holes, and `freeze_check` must pass. On the VM, `check` stops before
   running Lake if the dependencies there are not the recorded ones, for
   instance when the preinstalled Mathlib is not a Git checkout at the
   manifest's commit; tell the agent to report that and rely on its build, since
   the coordinator's local check decides.

## Brief

Keep the project's provider brief, and name in it the one fresh directory under
the home directory that is the run's workspace, and the owned files.
`vm_worker.py launch` appends to the brief the standard rules every VM run
needs (the `FOOTER` in the script), so the brief need not repeat them:

- **Isolation:** the VM is shared by every project of the team and keeps
  earlier runs' files, including solutions; the workspace is the only place the
  agent works and reads, apart from the preinstalled toolchain and
  `/opt/mathlib` (read only) and the project's own `handoff/` folder.
- **Setup:** reuse the preinstalled toolchain and Mathlib only when their
  commit is identical to the project's pins, by copying the versioned
  directory; otherwise an isolated `elan` and `lake exe cache get`. The route
  taken goes in the log.
- **A timing log**, **interim handoff copies** into `handoff/` after each
  proved target (so a run cut by a cap keeps what it proved), **cleanup** of the
  workspace, one directory per tool call (the disk is shared), and a **final
  print** of each handoff file with its SHA-256, after which the turn ends: the
  coordinator rebuilds the files from `session_history` and checks them, so the
  user downloads nothing.

Pass `--no-footer` only for a brief that already contains these rules, such as
a project's own template.

## Launch and follow

Run at most the profile's number of VM workers at once, across all campaigns:
`vm_worker.py launch` refuses a run beyond `--max-vm-workers` (4) while the
runs it launched, from any campaign, are still going (exit code 9, nothing
launched). A run holds its slot until `wait` sees it end or `stop` interrupts
it. Runs started in the browser hold no slot: count them by hand.
Concurrent runs share the VM's CPUs, so each build slows down roughly in
proportion to the runs compiling at once. Launch with the bundled
[`vm_worker.py`](../scripts/vm_worker.py) and the Platform key
`OPENMATHOS_PLATFORM_KEY` (a personal `nuc_oc_` key, read from the environment
or the Keychain, never printed); its docstring describes the internals. Keep
the browser procedure below as the fallback. The commands below assume
`SKILL_DIR=.claude/skills/lean-orchestrator`, or the path of a personal
installation.

1. **Archive.** Pass the package with `--upload`: the launcher uploads it to
   the new project's folder and verifies it before sending anything. In the
   brief, write the folder as
   `{PROJECT_REPO}` (for example `{PROJECT_REPO}/node12.tar.gz`), which the
   launcher replaces with the path the agent sees, and name that archive as the
   only file the agent may read outside its directory, besides the exceptions
   of the isolation rule above (the preinstalled toolchain and `/opt/mathlib`,
   and its own `handoff/` folder).
2. **Launch.** One command wakes the VM if it sleeps, creates a new project
   with model training off, uploads the archive, then sends the brief and
   starts the chat; nothing is sent if the VM does not wake, training is not
   off or the upload does not verify. Pass the model and effort of the
   [settings table](claude-profile.md#editable-settings); after a stop,
   escalate as [Exceptional effort](campaign-phases.md#exceptional-effort)
   says, not by switching to `max`. Set the run's own caps at launch,
   `--max-input-tokens` (default 20 million) and `--max-minutes` (default 45;
   see step 3): `wait` takes them from the run record. The launch is refused, with nothing sent, when less than 5%
   of the team's weekly quota remains (the floor, exit code 7), when the quota
   cannot be read (exit code 4), or at the cap on running VM workers (exit
   code 9). If the launch fails after the brief was sent, it says so: the agent
   may be running, so follow it with `wait` or interrupt it with `stop`. After
   sending, the launch reads the chat back (the launch check, see
   [Runtime version](#runtime-version)); it prints `launch_check` as `ok`, or
   `pending` when `wait` is to finish it. Use a
   new run directory, project name and chat name per run:

   ```sh
   python3 -I "$SKILL_DIR/scripts/vm_worker.py" launch --run-dir .orchestration/vm-node12 \
     --display-name vm-node12 --session node12-high --brief .orchestration/vm-node12/brief.md \
     --upload .orchestration/vm-node12/node12.tar.gz \
     --model moonshotai/kimi-k3.1-pro --effort high
   ```
3. **Follow.** `launch` starts a guard, a detached `wait --guard` (log in
   `RUN_DIR/wait.log`), so the run's caps hold even if nothing else follows it.
   Run `vm_worker.py wait --run-dir …` as one background command to be told
   when it ends: it attaches to the guard and exits with the guard's code.
   It interrupts the run itself on a cap: the run's time limit and its own
   input tokens (both the launch's; `wait --max-minutes` and
   `wait --max-input-tokens` override them), which other work on the team
   quota, such as local Kimi workers, does not affect. The defaults suit a
   routine node; for a hard node launch with `--max-input-tokens 60000000
   --max-minutes 60`, or higher when the node warrants it. The interim
   handoff copies keep a run cut by its cap from losing work. A run
   interrupted before any copy left `handoff/` empty: `fetch` says so, and a
   follow-up asking for the copy recovers the files (step 5). Exit codes: 0 done; 2 time limit; 3 token or
   loop cap (15 identical tool calls in a row; Kimi can loop on a no-op after a
   trivial follow-up); 4 the quota or the session
   history unreadable three times in a row; 7 less than 5% of the team's
   weekly quota left (launch nothing more on Open Math OS, on the VM or
   through Codex, until it is back above the floor; lower the floor with
   `--floor-percent`, at launch, only on the user's instruction); 5 the launch
   check failed (see [Runtime version](#runtime-version)); 8 any
   unexpected error. In each case the run is interrupted, except that a run
   whose latest turn has already finished is left as it is. Exit code 6 means a
   cap was reached but the interruption failed: stop the run with `stop` or in
   the web app at once. `vm_worker.py stop`
   interrupts by hand; `status` prints one line.
   `wait` and `status` keep the run's own token counts, by effort, in
   `usage.json` in the run directory for the
   [token ledger](campaign-phases.md#token-ledger).
4. **Retrieve.** `vm_worker.py fetch --run-dir … --out …` downloads the
   project's `handoff/` folder and compares each file with the SHA-256 the
   agent printed, when it printed one; it exits with 1 on a mismatch, an
   empty folder, or no folder at all, which it explains (recover with a
   follow-up asking for the copy). The brief's final print stays useful as that check and as a
   record in the transcript.
5. **Follow-up.** When the first turn stops with a mathematical obstruction,
   send the follow-up in the same chat, which keeps the agent's context; this
   is the analogue of `--resume`. The launcher does not send follow-ups yet: use
   the browser for them. `wait` ends with the first turn, so for each
   follow-up start `vm_worker.py wait --follow-up --run-dir …` first, in the
   background, with the same caps as step 3. It takes a VM slot again and
   exits with 9 when none is free: then send nothing. Then send the
   follow-up; the `wait` waits for the new message, follows its turn, and
   counts the token cap from its start. If that `wait` is itself stopped,
   run `wait` again without `--follow-up`: it resumes, still waiting
   for the follow-up message if it had not arrived, with the same starting
   point.

**Browser fallback.** In the built-in browser, create the project, check that
Model training is off, choose the model and effort, and fill the brief into the
message box. A value set programmatically needs one keystroke, such as a space
then Backspace, before the app registers it; check the length of the text before
sending. The chat's session id is the last segment of its URL. Follow and
retrieve with `session_history` as above; the chat's Stop control ends a run.
The built-in browser cannot attach a local file, so the user drags the archive
into the project's Files panel; the Files panel's Download button opens a macOS
save dialog it cannot answer.

Read the Open Math OS quota before and after each run with the bundled
[`openmathos_quota.py`](../scripts/openmathos_quota.py). The difference between
the two readings bounds the run's cost; other activity in the same window also
counts, so compare the run's own model tokens when the team is busy.

### Runtime version

`vm_worker.py` drives the web app's undocumented runtime protocol (IPC 6). When
the platform runs another release with the same IPC version, the launcher uses
it, says so and records it in `run.json` (`runtime`). A new IPC version or a
refused subprotocol stops it with exit code 5 before anything is sent. An
asleep VM answers with no IPC version: `launch` and `fetch` wake it, `stop`
reports it asleep (exit 1).

The launch check is what makes an untested release safe to use. After
sending the brief, `launch` reads the chat back: its first message must carry
the brief and the model and effort sent, and the first model call must run
that model at that effort. The check waits up to `--verify-seconds` (default
120), and `wait` finishes it if no model call has appeared by then. On a
difference the run is interrupted and the launcher exits with 5.

`vm_worker.py runtime` prints the version the platform runs and whether the
launcher can drive it, and launches nothing; `--wake` wakes a sleeping VM and
waits until it is ready.

On exit code 5, do not retry with the same launcher. If the project's
installed skills are older than the current release of this package (the
project records the installed tag), propose updating them to the user rather
than editing the installed copy. Otherwise launch through the browser
fallback above, and report the change so that the launcher is updated.

**When the platform changes during a run.** A run already going is the one
case the launch check does not cover. When `wait`, `status` or `stop` on a
running run exits with 5, or `wait` exits with 6, or any of them fails to open
the VM:
- stop the run at once in the web app, from the project's chat;
- launch no further VM run, and send its work to Kimi through Codex
  (`--provider openmathos`), whose model API does not depend on the VM's
  protocol;
- read the platform's release with `vm_worker.py runtime`;
- report it to the user, and the launcher's failure for the package.

## Re-verify before integration

The agent's report is not evidence. On a local copy of the package with the
returned files:

- no `sorry`, `admit`, `native_decide`, `unsafe` or custom axiom;
- the owned targets build, together with the statements file;
- each target's type is `Expr`-equal to its frozen declaration;
- `#print axioms` (or `collectAxioms`) gives only `propext`,
  `Classical.choice`, `Quot.sound`;
- `freeze_check` passes locally, against the record kept outside the project,
  with the record SHA-256 given to the user.

Then integrate as for any worker output: review the diff, have it re-audited
against the source by a Sonnet that did not author the proof, and only then
seal (phase 5 of the [campaign phases](campaign-phases.md#phases)). Compare the
returned proof with the package sources to see what it copied.

## Comparator on the VM

The sandboxed `lake comparator` runs NanoDa inside a sandbox that binds only
some directories. On the VM, `nanoda_bin` resolves through `/opt/lean`, a
symbolic link to a place outside those binds, so the check fails. Copy the
binary into the project (for example `.tools/nanoda_bin`, ignored by Git),
check that its SHA-256 equals the original's, and put `.tools` first on
`PATH`. Never use `--inadvisably-no-sandbox`, and never offer it as a fallback
in a brief.

## Platform API

The Platform API is not publicly documented; `vm_worker.py` uses only the
operations the web app uses for one chat, listed in its code. Do not script
other operations, exceed the profile's VM worker count, or work around a
refusal or a protocol change (another IPC version, a refused subprotocol, a
failed launch check): report it and use the browser. A new runtime release with
the same IPC version is used as [Runtime version](#runtime-version) says.

# Open Math OS VM worker

An Open Math OS team has a cloud VM (4 CPUs, 16 GB of memory, Lean 4 and
Mathlib preinstalled) and a hosted agent with a shell on it. A VM worker is one
chat of that agent in an Open Math OS project: it writes and compiles Lean on
the VM, using no Codex quota, no Claude slot and no local compilation. The
coordinator prepares a package, follows the run and re-verifies the result
locally. A
[Codex worker on Open Math OS](codex-worker.md#use-open-math-os-models)
instead compiles locally.

## When to use it

- A short task (one dependency-ready node, a few minutes of model time) whose
  frozen statements and dependencies can be shipped as a self-contained subset
  of the project, when the Open Math OS quota has room, and either:
  - the coordinator's machine has reached its caps (up to 2 VM workers per
    campaign as standing capacity; the platform allows 4 across the user's
    campaigns); or
  - the Codex and Claude pools are short (near their floors) or a route is
    blocked.

  A VM worker uses no local compilation and no Codex or Claude quota, but the
  same Open Math OS quota as the Kimi workers: count it with them when judging
  the quota's pace. VM runs share resources, so prefer local capacity when
  it is available.
- Not for hard or long tasks, which follow the profile's
  [routes](claude-profile.md#routes), nor for audits, which stay local.
- Before a launch, read the Open Math OS quota with
  [`openmathos_quota.py`](../scripts/openmathos_quota.py) and compare the run's
  token cap with one percent of the team's week. After it, read it again and
  note the share the run used in the plan; other activity also counts, so
  compare the run's own model tokens when the team is busy.

The model and effort are those of the VM row of the profile's
[settings table](claude-profile.md#editable-settings).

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
For a node never solved, that is the current sealed state, and steps 2 and 3
reduce to shipping the frozen statements with their holes and the owned files
as their current stubs.

1. Take the import closure of everything the worker may use (every sealed
   module it could use, not only those the known solution imports, the frozen
   `Defs` and statements file, finished providers), plus the Lake files
   (`lakefile.toml`, `lean-toolchain`, `lake-manifest.json`) of the project and
   of every local path dependency, without `.lake` or `.git`.
2. Restore the frozen statements file with its registered holes from the freeze
   record, and the owned provider files as the stubs they were, as well as
   every module importing an owned file that was proved later.
3. Remove every trace of the solution: no shipped file proves the targets or
   changed after the reference attempt started, and no guidance carries status
   paragraphs added after the fact.
4. Ship the rules file with paths relative to the project root, the
   `lean-workflow` skill, `freeze_check.py` and the freeze record.
5. Precheck locally on a copy, with clones of the local `.lake` caches
   (`cp -cR` on APFS): the stub state builds with exactly the registered
   holes, and `freeze_check` passes. On the VM, `check` stops before running
   Lake when the dependencies there are not the recorded ones: tell the agent
   to report that and rely on its build, since the coordinator's local check
   decides.

## Brief

Keep the project's provider brief, and name in it the run's workspace (one
fresh directory under the home directory) and the owned files.
`vm_worker.py launch` appends the standard rules of every VM run (the `FOOTER`
in the script: isolation in the workspace, toolchain setup, timing log,
interim handoff copies into `handoff/`, cleanup, final print with SHA-256):
do not repeat them. Pass `--no-footer` only for a brief that already contains
them, such as a project's own template.

## Launch and follow

Launch with the bundled [`vm_worker.py`](../scripts/vm_worker.py), whose
docstring gives the mechanics and exit codes, and the Platform key
`OPENMATHOS_PLATFORM_KEY` (a personal `nuc_oc_` key, from the environment, the
Keychain or, on Linux, the mode-600 key file
`~/.config/lean-orchestrator/openmathos.env`). The commands assume `SKILL_DIR=.claude/skills/lean-orchestrator`,
or the path of a personal installation. The browser procedure below is the
fallback.

Run at most the profile's number of VM workers at once, across all campaigns:
`launch` refuses a run beyond `--max-vm-workers` (4) still going (exit code 9,
nothing launched). A run holds its slot until `wait` sees it end or `stop`
interrupts it; runs started in the browser hold none, so count them by hand.

1. **Archive.** Pass the package with `--upload`. In the brief, write the
   project's folder as `{PROJECT_REPO}` (for example
   `{PROJECT_REPO}/node12.tar.gz`), which the launcher replaces with the
   agent's path, and name the archive as the only file the agent may read
   outside its workspace, besides the preinstalled toolchain, `/opt/mathlib`
   (read only) and its own `handoff/` folder.
2. **Launch.** `launch` creates a new project with model training off, uploads
   the archive and sends the brief in a new chat titled `--session`, through
   the [Platform API](#platform-api), or sends nothing if a check fails. Pass
   the model and effort of the
   [settings table](claude-profile.md#editable-settings); after a stop,
   escalate as [Exceptional effort](campaign-phases.md#exceptional-effort)
   says, not by switching to `max`. Set the run's caps here:
   `--max-input-tokens` (default 20 million) and `--max-minutes` (default 45),
   or for a hard node `--max-input-tokens 60000000 --max-minutes 60`, or higher
   when the node warrants it. Nothing is sent when less than 5% of the team's
   weekly quota remains (the floor, exit code 7), when the quota cannot be read
   (exit code 4), or at the VM worker cap (exit code 9). If the launch fails
   after the brief was sent, it says so: the agent may be running, so follow it
   with `wait` or interrupt it with `stop`. It prints `launch_check` (`ok`, or
   `pending` for `wait` to finish [the launch check](#the-launch-check)) and
   `session`, the chat's name. Use a new run directory, project name and chat
   title per run:

   ```sh
   python3 -I "$SKILL_DIR/scripts/vm_worker.py" launch --run-dir .orchestration/vm-node12 \
     --display-name vm-node12 --session node12-high --brief .orchestration/vm-node12/brief.md \
     --upload .orchestration/vm-node12/node12.tar.gz \
     --model moonshotai/kimi-k3.1-pro --effort high
   ```
3. **Follow.** Run `vm_worker.py wait --run-dir …` as one background command
   (with a `timeout` above the time limit, as for
   [Codex](codex-worker.md#launch-with-the-bundled-launcher)):
   it attaches to the guard `launch` started (a detached `wait --guard`, log in
   `RUN_DIR/wait.log`), which enforces the caps, and exits with its code.
   `wait --max-minutes` and `wait --max-input-tokens` override the launch's
   caps. Below the floor a run finishes its turn; it is interrupted only below
   the stop (2%). Exit codes, the run being interrupted unless its latest turn
   has already finished:
   - 0 done; 2 time limit; 3 token or loop cap (15 identical tool calls in a
     row); 4 the quota or the session history unreadable three times in a row;
     5 [the launch check](#the-launch-check) or the follow-up check failed;
     8 any unexpected error.
   - 7: the stop, less than 2% of the team's weekly quota left. Launch nothing
     more on Open Math OS, on the VM or through Codex, until it is back above
     the 5% floor. Lower the floor (`--floor-percent`) or the stop
     (`--stop-percent`), at launch, only on the user's instruction.
   - 6: a cap was reached but the interruption failed: stop the run at once
     with `stop` or in the web app.

   `vm_worker.py stop` interrupts by hand; `status` prints one line. `wait`
   and `status` keep the run's token counts in `RUN_DIR/usage.json` for the
   [token ledger](campaign-phases.md#token-ledger).
4. **Retrieve.** `vm_worker.py fetch --run-dir … --out …` downloads the
   project's `handoff/` folder and checks each file against the SHA-256 the
   agent printed, when it printed one. It exits with 1 on a mismatch, an empty
   folder or no folder (as after a run interrupted before any copy): recover
   the files with a follow-up asking for the copy.
5. **Follow-up.** When the first turn stops with a mathematical obstruction,
   continue in the same chat, the analogue of `--resume`: write the follow-up
   to a file and run `vm_worker.py wait --follow-up --send FILE --run-dir …` as
   one background command, with the caps of step 3 (`--effort low` for a
   repair). It sends nothing below the floor (exit 7, or 4 when the quota
   cannot be read: the task waits for Open Math OS) or with no free VM slot
   (exit 9). It sends with the launch's model, checks that the chat recorded
   the model and effort (exit 5 if not), and counts the caps from its start.
   For a follow-up sent in the browser, start `wait --follow-up` without
   `--send` first. If that `wait` stops, run `wait` again without
   `--follow-up`: it resumes from the same starting point.
6. **Clean up.** Once the result is integrated or the task abandoned, with no
   follow-up planned, run `vm_worker.py delete --run-dir …`: it saves the
   transcript to `RUN_DIR/history.json` and the project to
   `RUN_DIR/project.zip`, then moves the project to the team's trash. It
   refuses while the chat runs or awaits a follow-up, and before a `fetch` that
   verified every handoff file; `--unfetched` allows it for a run abandoned
   without a handoff. It then needs the line `CLEANUP DONE <workspace path>` in
   the chat's latest turn, since the trash leaves the workspace on the VM's
   shared disk; without it, it sends a cleanup follow-up (effort `low`, up to
   10 minutes and 2 million input tokens, so run `delete` as one background
   command) and, still unconfirmed, deletes nothing (exit 10). `--skip-cleanup`
   skips this for a run launched before the check, one that failed before
   creating its workspace, or an unreachable VM.
   `vm_worker.py restore --run-dir …` takes the project
   back. Deleting for good (`project_purge`, 14 days at the earliest after the
   trash) is the team owner's decision, in the web app.

**Browser fallback.** In the built-in browser, create the project, check that
Model training is off, choose the model and effort, and fill the brief into the
message box. A value set programmatically needs one keystroke, such as a space
then Backspace, before the app registers it; check the text's length before
sending. The chat's session id is the last segment of its URL. Follow and
retrieve with `session_history`; the chat's Stop control ends a run. The user
drags the archive into the project's Files panel: the built-in browser cannot
attach a local file, nor answer the save dialog of the panel's Download button.

### The launch check

The chat's record fields are not documented. So after sending the brief,
`launch` reads the chat back: its first message must carry the brief with the
model and effort sent, and the first model call must run that model at that
effort; otherwise the run is interrupted and the launcher exits with 5. The
check waits up to `--verify-seconds` (default 120), then `wait` finishes it.
A follow-up sent with `--send` is checked the same way.

On exit code 5, do not retry with the same launcher. If the project's installed
skills are older than this package's current release (the project records the
installed tag), propose updating them to the user rather than editing the
installed copy. Otherwise launch through the browser fallback, and report the
change so that the launcher is updated.

**When the platform changes during a run**, which the launch check does not
cover (`wait`, `status` or `stop` on a running run exits with 5, `wait` exits
with 6, or any of them keeps failing):
- stop the run at once in the web app, from the project's chat;
- launch no further VM run until the cause is known: its task waits for Open
  Math OS
  ([Open Math OS unavailable](claude-profile.md#open-math-os-unavailable));
- report it to the user, and the launcher's failure for the package.

### Runtime version

If the documented route fails, `launch --route runtime` uses the web app's own
runtime protocol (IPC 6), which is not documented; `stop` and `fetch` then use
it for that run. It records the platform's release in `run.json` (`runtime`),
and stops with exit code 5, before anything is sent, on a new IPC version or a
refused subprotocol. `vm_worker.py runtime` prints the platform's version and
whether that route can drive it, launching nothing; `--wake` wakes a sleeping
VM and waits until it is ready.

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
against the source by a Sonnet that did not author the proof when phase 5 of
the [campaign phases](campaign-phases.md#phases) requires a re-audit, and only
then seal. Compare the
returned proof with the package sources to see what it copied.

## Comparator on the VM

The sandboxed `lake comparator` binds only some directories, and on the VM
`nanoda_bin` resolves through `/opt/lean`, a symbolic link outside them, so the
check fails. Copy the binary into the project (for example `.tools/nanoda_bin`,
ignored by Git), check that its SHA-256 equals the original's, and put `.tools`
first on `PATH`. Never use `--inadvisably-no-sandbox`, and never offer it as a
fallback in a brief.

## Platform API

The Platform API is documented at <https://os.openmathmodel.org/v1/doc>
(OpenAPI: <https://os.openmathmodel.org/v1/openapi.json>); the platform key
acts as its owner in every team they belong to. `vm_worker.py`
uses only documented operations: `orgs`, `org_model_usage`, `model_catalog`,
`wake`, `org_projects`, `project_create`, `project_training`, `files_upload`,
`files_download`, `files_list`, `chat_create`, `chat_say`, `chat_stop`,
`session_history`, `project_download`, `project_delete` and `project_restore`
(and, on the `--route runtime` fallback, the web app's runtime protocol; see
[Runtime version](#runtime-version)). Do not script other operations, exceed
the profile's VM worker count, delete a project for good, use Ultramath or a
reset card, or work around a refusal or a failed launch check: report it and
use the browser.

The launcher relies on two facts:

- every `chat_say` names the model and the effort: a message that names no
  model runs the platform's default model;
- the agent can read other projects' folders on the VM: projects are
  separated by the brief's isolation rule, not by permissions, so a brief
  never relies on a project being private.

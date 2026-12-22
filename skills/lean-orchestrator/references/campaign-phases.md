# Campaign phases

Read a phase's section when the phase starts: the profile's
[checklist](claude-profile.md#checklist) names the moment.

## At setup

- For a paper formalization, ask the publication status as `lean-workflow`'s
  [corrections procedure](../../lean-workflow/references/corrections.md#publication-status)
  says, and record it in the plan too. For a published paper, also ask for
  the reference, DOI and PDF of the published version. If the user asked for
  no questions, record the status as unknown and use
  `MANUSCRIPT_CORRECTIONS.md` at phase 8.
- Run `python3 -I <SKILL_DIR>/scripts/tool_probe.py --markdown` once, from the
  project directory, and record the table in the plan. Call tools that are not
  on `PATH` by absolute path, in commands and briefs. A quick numerical check
  (PARI/GP, Mathematica, Python, nauty's `geng`) of a suspected counterexample
  is triage, not evidence. Never install a tool or change the user's shell
  configuration; suggest an install with the reason.
- If the tool list shows `lean-beam` and this session has its MCP tools, the
  coordinator may use them and grant them to native subagents; background
  workers do not use Beam. Record this in the plan and add `.beam/` to the
  project's `.gitignore`. Before a heavy build or `freeze_check.py` on that
  checkout, call `lean_drop_workspace` (it also ends the subagents' probes)
  and confirm that its Lean processes have exited.
- When the formalization will be published, settle with the user, before any
  code is generated or frozen: public module and namespace names (no `Draft`
  or other provisional name), how the paper's results are cited (by their
  labels and numbers, never by line number, title, version or date), and the
  public-text rules (no exact dates or clock times, the byline). Publication
  metadata come before the candidate (`lean-publication`).
- Register the session in the [token ledger](#token-ledger), whatever the
  campaign.
- Record in the plan the library check's command (with `--jobs` for its
  examples, sized to the machine), the options it passes on Lean's command line
  (for `merge_check.py --lean-option` and the sweep's `--library-check`), and
  the test folders where `import all` is allowed (`merge_check.py
  --allow-import-all`).
- When the proof needs a computational certificate, check
  `lean-publication`'s requirements for generated Lean before choosing its
  encoding, and replay one pilot certificate module in NanoDa and in Lean's
  kernel.

## Phases

1. **Research and blueprint.** When a first reading suggests a hard node,
   research the proof route before freezing. Use the profile's research
   worker if configured, or have the coordinator develop the blueprint and
   have a separate reviewer check it. Resolve source questions before starting.
2. **Dependency graph.** The coordinator builds it: statements are nodes,
   implications are edges. Mark each node routine or hard (a long or delicate
   argument, missing Mathlib API, or a route known to fail). Hard nodes follow
   the profile's [routes](claude-profile.md#routes). Also mark the nodes whose
   seal needs an independent re-audit: the main theorems, changed shared
   interfaces, and nodes whose proof must follow the source's.
3. **Key statements.** Write the main theorems and important propositions and
   lemmas as exact final declarations. Sonnet reviewers who did not write them
   audit them. Arrange the independent cross-family audit for the main
   results using a configured worker or a user-designated reviewer. For each
   main result,
   a fresh [`lean-readback`](../assets/agents/lean-readback.md) subagent gives
   a blind read-back from only the `#check @Name` and the `#print` of each
   project definition it rests on, transitively (from a temporary probe, or
   Beam's `lean_run_at` at the end of a module that only imports; an `open`
   shortens names). Enable `pp.numericTypes` and `pp.funBinderTypes` in the
   probe and resolve hidden binder types using the
   [statement audit](../../lean-statement-audit/SKILL.md#compare-the-mathematics).
   Supply the printout without
   comments or docstrings, and with the name replaced by a neutral label.
   Present the declarations with their read-backs, which are not audits, for
   approval. Record each approval in the project's manifest or plan, and
   check that record before assigning dependent proofs. This is the explicit
   exception to the skills' "no additional user approval" default.

   **Sleep mode** (the user's instructions: from their saying they are going
   to sleep until they write again): the profile's
   [sleep-mode reviewers](claude-profile.md#editable-settings) give a
   provisional approval in the user's place. Each gets, blind and separately,
   the source passage, the elaborated statement and the `#print` of the
   definitions it rests on, without the other's answer or the coordinator's
   conclusion, and approves or rejects it with its evidence (a
   counterexample or the exact discrepancy). If both approve, record the
   statement as provisionally approved, with both reports: the freeze and the
   dependent proofs may go ahead. Otherwise park it and continue with what
   does not depend on it. At the user's return, present the provisional
   approvals first, each with both reports and the read-back; the user
   ratifies or rejects each, and the record says who approved what.
   Publication needs every one ratified. The report then states, for each
   statement, who approved it and when relative to the proof work on it: a
   provisional approval and its ratification are named as such, never as the
   user's approval before the proofs.
4. **Freeze.** When the results will be compared with Comparator (the default
   for publication), first draft the comparison interface, before the freeze
   record and any proof launch; a project that already has a Challenge reruns
   it instead:
   - add the Challenge and Solution targets to the Lake configuration;
   - write the Challenge (the approved statements with `sorry` proofs, the
     definitions and lemmas they reach, only the permitted imports) and a
     Solution exporting the development's declarations. Keep the Challenge
     within the limits of `lean-publication`'s
     [requirements](../../lean-publication/references/requirements.md) (at most
     1,000 lines and 100 KiB): check its line count and size, and when a full
     restatement exceeds them, decide with the user which statements are
     compared before the freeze. Run the statement
     comparison with the project's Comparator setup, declaration by
     declaration, so that every mismatch is listed. Until phase 5 ends, only
     a mismatched statement, definition or reached lemma matters: the axiom
     check and the Solution's replay fail on the holes. Give every name that
     `comparator.json` selects a declaration line of its own in the
     Challenge, which Palomar's intake requires and Comparator does not check
     (`lean-publication`'s `scripts/challenge_anchors.py`);
   - resolve each mismatch with `lean-publication`'s
     [Comparator pitfalls](../../lean-publication/references/palomar.md#comparator-pitfalls).
     A change to an approved statement (beyond binder names and linter attributes, [phase 5](#phases)) or to a definition it
     rests on needs the user's approval again;
   - a Sonnet that did not write them reviews the Challenge's docstrings and
     comments against the source.

   Rerun the comparison for each versioned successor, after a change to a
   definition or lemma the Challenge restates, and on the final candidate.
   Then follow the project's freezing protocol if it has one. Otherwise:
   - Freeze only approved declarations that are still unproved, with a
     registered `sorry` body; never replace an existing proof by `sorry`. Any
     other `sorry`, axiom or placeholder stays forbidden. Frozen text is read
     only, byte for byte.
   - Right after approval (and the draft Challenge, if any) and before any
     launch, on a project built at least once, run
     `freeze_check.py record --out <record.json>` with `--holes <file>` for a
     file whose only permitted changes are its holes, `--file <file>` for a
     file frozen whole, `--decl <name>` for every statement of a frozen file,
     and `--module <module>` for the modules declaring them. Keep the record
     outside every worktree and the project, and give the user the SHA-256 it
     prints.
   - A format 4 record must be replaced, before it is relied on again, with
     `freeze_check.py rerecord` (see its docstring); give the user both
     SHA-256 and keep the old records. A refused record is converted at its
     own commit, or recorded again after a new approval; a failed one is
     repaired as after a failed sweep.
   - A hole is filled with proof text only (`freeze_check.py`'s docstring
     lists what is refused). Helpers go in an owned helper module, with
     `local` instances and notations. At the first freeze, every file with
     holes already imports one owned helper module per node, empty until the
     proof.
   - Frozen files cite the paper's results by their labels and numbers only.
   - A Mathlib bump or any edit under `.lake/packages` needs the user's
     approval and a new record.
   - Every Lean file of the project uses the module system, the root import file
     (`<Project>.lean`) included: `module`, then `public import` lines.
   - Put shared definitions in their own module; scaffold with targeted
     Mathlib imports, not `import Mathlib`.
5. **Prove node by node.** A node is dependency-ready when all its
   predecessors are `PROVED`. It is sealed and marked `PROVED` only when:
   existing proofs are preserved; the export is recompiled;
   `freeze_check.py check <record> --root <tree> --axioms <declaration>`, with
   each declaration of the node, passes and prints the recorded SHA-256 (one
   build; add `--module` for a module the record does not freeze; `--axioms`
   allows only `propext`, `Classical.choice` and `Quot.sound`); and, for a
   node marked at phase 2, an independent re-audit against the source passes.
   A routine node gets that re-audit too when its proof shows vacuity, a hidden
   assumption or a changed semantic dependency. Nodes that share a freeze
   record may be sealed together, with one `check` naming all their
   declarations and each node's result recorded in its row. A dependent is
   never unlocked before its own checks pass. A result resting on a frozen
   hole or an undischarged hypothesis is never `PROVED`. A re-audit, when the
   seal has one, reads the proof in full, even when statement-fidelity
   findings are reused. A node whose approved statements include exports for
   its dependents records them at its seal (`freeze_check.py record`, then
   `check --axioms`, outside the project), gives the user the SHA-256 as at
   phase 4, and keeps the record pending until it joins the active records
   before its group's sweep.

   Before merging a worker's worktree, run `scripts/merge_check.py` there
   (`--allow-import-all` for the test folders recorded at setup and for each
   file holding a recorded proof-only allowance). At the seal,
   add `--strict`, `--lean-option` for each option the library check passes
   on Lean's command line (recorded in the plan at setup,
   `linter.style.header=true` for instance), and `--consumer` for the modules
   that import the changed ones. While the frozen statements file still has
   holes, its `sorry` warnings fail every strict check: add `--exclude` for
   it, and give it its own strict check (`--consumer`) once every hole is
   filled.

   Conditional theorems: a node whose predecessors are not yet proved can be
   worked on in parallel. Its worker proves `foo_of`, taking the
   predecessors' frozen statements verbatim as hypotheses (checked by
   elaborating both). The coordinator then writes an assembly module that
   applies `foo_of` to the sealed predecessors, and seals the node after it by
   the usual checks. In the assembly's lambdas, write a binder for every
   argument, instance and implicit ones included
   (`fun ν _ _ hL _ hI _ hk hkL`).

   Unused hypotheses: when the re-audit or the strict build finds a hypothesis of a frozen
   statement that the proof does not use, leave the statement unchanged and
   report the hypothesis with its likely cause (`lean-workflow` lists them).
   Three causes are settled without a ruling: a hypothesis that only Lean's
   junk values make unnecessary ($y \neq 0$ when $x/0 = 0$), a normalization
   (a probability measure), and a hypothesis fixing the domain where a
   definition means what it should. The hypothesis then stays, with a leading
   `_` and `@[nolint unusedArguments]` on an explicit binder or the `nolint`
   alone on an instance binder, and the reason in its docstring. The
   coordinator records the successor, whose type is the approved one up to
   binder names, and gives the user its SHA-256; no new fidelity audit.
   Removing a hypothesis strengthens the statement and needs the user's
   approval. Any other cause goes to the statement audit.

   Failed routes: when a route fails decisively, record at once in the node's
   note in the plan the route, the exact target, the reason, the path of
   retained evidence, and what would justify trying it again. Keep it after
   the node is proved another way, and give it to any later worker on that
   node. A failed tactic does not show that a mathematical route is
   impossible.
6. **Check-ins.** The user answers questions, re-approves a rewritten
   statement, or assigns a stronger model to a blocking lemma.
7. **Cleanup**, by one Sonnet or Claude worker, then an independent audit.
   Frozen and advertised statements stay unchanged.
   - Dead code: before removing a declaration, check the result inventory,
     its public uses and the identities Comparator needs. Remove automatically
     only private fragments whose abandonment is established, report unused
     public declarations, and recompile consumers after each removal.
   - Elaboration, only for a slowness measured during the campaign or a
     benchmark the user asked for (`lean-elaboration`): measure, apply its
     supported improvements, measure again, each time after deleting the
     measured modules' outputs under `.lake/build`.
8. **Corrections to the paper**, for a paper formalization. Once coverage is
   reconciled, a Sonnet that did not record it audits each difference
   classified as an error in the paper (`lean-statement-audit`'s correction
   audit). Draft the confirmed ones, and close `CITED_WORKS_ERRATA.md`, by
   `lean-workflow`'s [corrections procedure](../../lean-workflow/references/corrections.md):
   an erratum from [`ERRATUM.tex`](../../lean-workflow/assets/ERRATUM.tex)
   with locations in the arXiv version that was formalized (`latexmk -pdf`);
   [`MANUSCRIPT_CORRECTIONS.md`](../../lean-workflow/assets/MANUSCRIPT_CORRECTIONS.md)
   for a paper on arXiv only or submitted; nothing beyond
   `MANUSCRIPT_RECOMMENDATIONS.md` for a paper not distributed. With no error
   found, say so and create no file. These are drafts for the user: never
   send them to anyone else.
9. **Publication**, when the project intends it. Before the candidate:
   - if the paper changed after the formalization, follow
     `lean-statement-audit`'s `scripts/source_diff.py` procedure and remap the
     report's line numbers with its line map;
   - check docstring or comment rewrites of Lean files with `lean-workflow`'s
     `scripts/code_only_diff.py` before publishing them;
   - a final fidelity review of the main results is recommended: reviewers by
     group of results, each comparing the paper with the Lean clause by clause
     without earlier verdicts, plus a blind read-back of the main statements
     compared with the paper.

   Then hand the final tree and evidence to `lean-publication`.

If a frozen declaration turns out to be wrong, stop the affected branch, obtain
the user's ruling, create a versioned successor, re-anchor the graph and
invalidate dependent proof and audit status. Never repair a frozen statement in
place. When the source itself is wrong, record it as an error in the paper for
phase 8.

## Landing a group

1. **Candidate.** `git worktree add --detach <wt> <base>`, where `<base>` is
   the main checkout's HEAD. Commit the group's sealed files there (the sealed
   bytes, not working copies) on a branch `landing/<group>`. The main checkout
   is not touched.
2. **Pause the workers' builds** on the same machine with
   `lean-build --pause`; after three hours, run it again to renew the pause.
   A pause starves the local workers, so prefer landing on a
   [worker node](remote-node.md#land-a-group-on-the-node) when there is one,
   which needs no pause here; otherwise launch no new local proving attempt
   in the half hour before a landing, since an admitted build must drain
   first. `claude_worker.py` does not read the gate's notes yet: give its
   workers room or pause between their attempts.
3. **Sweep the candidate.** First replace each record the group is allowed to
   change by its successor, keeping its predecessor's check as evidence, and
   convert format 4 records ([phase 4](#phases)). Then run
   `checkpoint_sweep.py init` at the candidate's commit;
   `checkpoint_sweep.py seed --out <sweep> --worktree <wt> --from <kept worktree> --from-sweep <its sweep>`
   (if it refuses, the build starts cold; never seed from the main checkout;
   commits after the checkpoint that change no build input, such as a
   documentation commit, do not prevent it);
   `merge_check.py --base <base>` and the consumers in the worktree; then `run`
   and `status`. This one sweep is both the check before landing and the
   group's checkpoint: no sweep per member. Where a member must land before
   another (a supplier), run at that intermediate tree only the checks a
   project rule requires.
4. **Resume the builds:** `lean-build --resume`, whatever the outcome, a
   failed or interrupted landing included.
5. **Land** once the sweep is accepted. In the main checkout, move aside each
   untracked file that the candidate adds, after checking that it is
   byte-identical to the candidate's copy (stop and report otherwise), then
   `git merge --ff-only landing/<group>`. If the main branch moved meanwhile,
   first check that it changed only `--may-change` paths since `<base>`
   (`git diff --name-only <base> HEAD`; the plan, say), then
   `git merge --no-edit landing/<group>` and confirm with
   `checkpoint_sweep.py valid --out <sweep> --root <project>`. The landing
   worktree stays at the candidate's commit. If the sweep fails, nothing
   lands; repair as for a failed sweep.
6. **Keep the build.** The landing worktree, at the swept commit with its
   `.lake`, becomes the kept worktree that seeds the next landing; remove the
   previous one. Keep one at a time, outside every worker's write scope.
7. **The backlog.** When the group relocates or forwards declarations, search
   the sealed but not yet integrated sources (seal snapshots, the worktrees
   the plan lists) for the old module and declaration names. Patch each hit
   and check its seal again before it lands.

While a landing runs, nobody edits a script it executes in place: a shell
reads its script as it goes. Write the new version to another file and rename
it over the old one; workers' briefs say the same.

## Checkpoint sweep

Each group is [landed](#landing-a-group) with a sweep:
`scripts/checkpoint_sweep.py` checks every active freeze record and the
library check at one commit, with a fixed manifest. Its docstring says what
each subcommand records, refuses and checks.

1. **Manifest.** `checkpoint_sweep.py init --out <new folder> --root <project>
   --commit <group's commit> --records <folder of the active records>
   --library-check "<the library check's command, relative to the worktree>"`
   (one command, run without a shell: put several steps in a committed script).
   `--may-change` globs name the paths that may change later without
   invalidating the evidence (default `.agents/*` and `.claude/*`).
2. **Run** in a clean linked worktree at that commit (`git worktree add
   --detach <wt> <commit>`, its `.lake/packages` cloned as the
   [one-`.lake` rule](claude-profile.md#local-resources) says):
   `checkpoint_sweep.py run --out <dir> --worktree <wt>`. `--jobs` and
   `--chunk` size it to the machine's memory. `--wrap` takes a command
   prefix that runs the whole command after it, such as a project gate's
   semaphore wrapper. `lean-build` is not one: it takes Lake targets only
   (`lean-build X` runs `lake build X`), so `--wrap lean-build` fails both
   checks at once with argument errors ("unknown target `lake`", "unknown
   short option '-I'"). A sweep is heavy: on a machine with `lean-build`, run
   it without `--wrap`, either inside a `lean-build --pause`, with `--jobs` at
   most the machine's `LEAN_PROCESS_CAP`
   ([shared caps](claude-profile.md#local-resources)), or, while workers keep
   compiling, with `--jobs 1` under `nice -n 10`.
   A run resumes where it stopped.
3. **Several machines.** With a [worker node](remote-node.md), each machine
   runs its part (`--part 0/2`, `--part 1/2`), then the other's with
   `--reverse`; copy each machine's `results-<host>.jsonl` to the other while
   they run. The library check runs in part 0.
4. **Acceptance.** `checkpoint_sweep.py status --out <dir>` exits 0 only when
   every record passed in the manifest's mode (a per-record pass satisfies a
   batch manifest, not the reverse) and the library check passed. Record the
   acceptance in the plan and commit the project's index of active records,
   if it keeps one, naming the checkpoint. A failure stops later acceptances:
   the failing record's node is repaired and the group swept again with a new
   manifest.
5. **Later commits.** Gate integration on what changed, not on HEAD.
   `checkpoint_sweep.py valid --out <dir> --root <project>` accepts the
   checkpoint at a later commit only when every path changed since matches a
   `--may-change` glob and the other conditions in its docstring hold;
   otherwise it names the changes. A skills update committed during a sweep
   throws nothing away; any other commit needs a new sweep.

Before publication, after a toolchain change, and whenever a sweep decides a
release, write the manifest with `--per-record` (`check` on each record).

Overlapping groups are opt-in. By default the next group is accepted only
after the previous checkpoint. With the user's approval, recorded in the plan
for the campaign, the next group may integrate provisionally while a
checkpoint runs. Nothing
provisional is sealed or unblocks a dependent. If the checkpoint fails, every
later acceptance is suspended and the work that depended on the failing record
is redone. Provisional work is released only by a checkpoint at a commit that
contains it.

## Coordinator effort

The coordinator runs at `xhigh` for phases 1 to 4. Once the key statements are
frozen, phase 5 may run at `high`. Return to `xhigh` to arbitrate a blocker,
diagnose a node at the second step of the
[escalation ladder](claude-profile.md#escalation), write or revise a statement
(a new key statement or a versioned successor), and for phase 8.

The coordinator cannot change its own effort: it proposes the switch in its
settings report, and the user applies it with the client's effort control or
by resuming the session with `--effort high` or `--effort xhigh`. Record the
effort of each stretch in the plan.

## Exceptional effort

Diagnose before raising effort: missing dependencies, unfamiliar APIs, suspect
statements and saturated compilation need investigation, not effort.

| Situation | Next step |
| --- | --- |
| Difficult code with an identifiable strategy | Sol, `medium` |
| Kimi at `high` stops on a mathematical obstruction | A focused coordinator analysis as a follow-up in the same session, then Sol |
| Sol `medium` makes no progress on a central lemma with a plausible strategy | Sol `high` or `xhigh`, one bounded mission |
| Representation or architecture blocking several tasks | The coordinator itself |
| Identified reasoning limitation with a plausible gain | Sol `max`, after [human arbitration](claude-profile.md#human-arbitration) |

At most one exceptional mission runs at a time. Its brief defines the
obligation, the deliverable and the return conditions (deliverable ready,
prerequisite missing, avenues exhausted). Renew expensive work only for a
materially new approach. Useful progress is a validated lemma, a reproduced
obstruction, a usable representation or a route ruled out for a precise
reason.

## Token ledger

Register at every campaign's setup, then each Claude Code session of the
campaign: the ledger counts a session only from its registration.
Registering calls no model.

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/token_ledger.py" register --project .
```

The session id comes from `CLAUDE_CODE_SESSION_ID`, or else `--session <id>`.
Add `--end` when a session leaves the campaign.
`token_ledger.py report --project .` prints one row per agent, model and
effort, in tokens (its docstring lists its sources). Tokens of different
models are not comparable in cost.

A repair rate, if reported, counts each initial candidate with a known first
review once. A repair is a correction needed to meet the original brief, not
optional cleanup or a changed brief. Repair rounds, attempts that produced no
candidate, and candidates awaiting review are reported apart.

## Close note

At the close, or when handing over at a resource limit, note in the plan what
the skills should change, each with the observation, the path of its retained
evidence, and the installed skill tag with any local override. These notes
feed the next release of the skills and never edit the profile by themselves.
One reproducible correctness defect can justify a fix; routing or performance
advice needs observations from comparable work. Keep missing values unknown,
and launch nothing just to write the note.

## Measuring local resources

Start with the [profile's local settings](claude-profile.md#editable-settings).
Observe a representative build before increasing concurrency. Reduce the
worker count if memory pressure rises or swap usage keeps growing.

- macOS: `top -l 1 -s 0 | head -12`, `memory_pressure`, `sysctl vm.swapusage`.
- Linux: `uptime`, `free -h` (the `available` column),
  `cat /proc/pressure/memory` (`some avg60` above a few percent is pressure),
  `vmstat 5 3` (`si` and `so` above 0 is swapping).

To set a machine's build gate, follow the [node guide's
measurement](remote-node.md#build-gate) on a copy of a built project, with its
own `LEAN_BUILD_SEMAPHORE_DIR`, while no other campaign compiles: count the
Lean processes outside the copy during each run, and discard a run that had
some.

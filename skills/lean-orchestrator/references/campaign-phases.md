# Campaign phases

What each phase of a campaign does, for the coordinator. Read a phase's section
when the phase starts: the profile's [checklist](claude-profile.md#checklist)
names the moment. Reuse the project's existing equivalent records instead of
creating parallel ones.

## At setup

- For a paper formalization, ask the author once whether the paper is
  published in a journal, on arXiv only or submitted, or not distributed, and
  record it in the plan and the formalization report; for a published paper,
  also ask for the reference, DOI and PDF of the published version. If the user
  asked for no questions, record the status as unknown and use
  `MANUSCRIPT_CORRECTIONS.md` at phase 8.
- List the local tools once with
  `python3 -I <SKILL_DIR>/scripts/tool_probe.py --markdown`, from the project
  directory, and record the table in the plan. Call tools that are installed
  but not on `PATH` by absolute path, in commands and briefs. A quick
  numerical check (PARI/GP, Mathematica, Python, nauty's `geng`) before a Lean
  attempt at a suspected counterexample is triage, not evidence. Never install
  a tool or change the user's shell configuration; suggest an install with the
  reason.
- If the tool list shows `lean-beam` and this session has its MCP tools
  (`mcp__lean-beam__…`), the coordinator may use them and grant them in the
  briefs of native subagents, which share its Beam server; background workers
  do not use Beam. Record this in the plan and add `.beam/` to the project's
  `.gitignore`. Before a heavy build or `freeze_check.py` on that checkout,
  call `lean_drop_workspace`, which also ends the subagents' probes, and
  confirm that its Lean processes have exited.
- When the formalization will be published, settle with the user, before any
  code is generated or frozen: public module and namespace names (no `Draft`
  or other provisional name), how the paper's results are cited (by their
  labels and numbers, never by line number, title, version or date), and the
  public-text rules (no exact dates or clock times, the byline). The
  publication metadata follow before the candidate (`lean-publication`). Also
  register the session in the [token ledger](#token-ledger): the published
  AI statement reports its counts.
- When the proof needs a computational certificate, check before choosing its
  encoding that the publication targets can take it (`lean-publication`'s
  requirements: repository and file size limits, an offline build with no
  external generator) and replay one pilot certificate module in NanoDa and in
  Lean's kernel. Generated Lean that a registry refuses, or that NanoDa cannot
  check, costs the whole run.

## Phases

1. **Research and blueprint**, by default when a first reading suggests a
   hard node: an Astra worker looks for the most formalization-friendly proof,
   an Opus subagent at `high` audits the findings, and a Sonnet writes a
   blueprint. Raise questions about the sources before starting.
2. **Dependency graph.** The coordinator builds the source dependency graph:
   statements are nodes, implications are edges. Mark each node routine or
   hard (a long or delicate argument, missing Mathlib API, or a route known to
   fail). Hard nodes follow the profile's [routes](claude-profile.md#routes).
3. **Key statements.** Write the main theorems and important propositions and
   lemmas as exact final declarations. Have them audited by Sonnet reviewers
   who did not write them, plus one Sol audit for the main results. For each
   main result, obtain a **blind read-back**: a fresh
   [`lean-readback`](../assets/agents/lean-readback.md) subagent states in
   mathematical English what the Lean literally asserts, from the
   `#check @Name` and `#print` of each project definition it rests on, taken
   from a temporary probe or from Beam's `lean_run_at` at the end of a module
   that only imports (an `open` shortens names),
   transitively, without comments or docstrings and with the declaration's name
   replaced by a neutral label; never the source, blueprint or audit. It helps
   the user compare; it is not an audit. Present the declarations with their
   read-backs for approval, record each approval in the project's manifest or
   plan, and check that record before assigning dependent proofs. This is the
   explicit exception to the skills' "no additional user approval" default.
4. **Freeze.** When the results will be compared with Comparator (the default
   for publication, see `lean-publication`), first draft the comparison
   interface, before the freeze record and before any proof launch; a project
   that already has a Challenge reruns it instead:
   - Add the Challenge and Solution targets to the Lake configuration now: the
     freeze record fingerprints it, and adding them later forces new records.
   - Write the Challenge (the approved statements with `sorry` proofs and the
     definitions and lemmas they reach, with only the permitted imports) and a
     Solution exporting the development's declarations, and run the statement
     comparison with the project's Comparator setup. Until phase 5 ends, the
     axiom check and the Solution's replay fail on the registered holes; only a
     mismatched statement, definition or reached lemma matters now. A
     diagnostic that stops at the first mismatch hides the others: comparing
     the two exports declaration by declaration lists them all.
   - Resolve each mismatch with `lean-publication`'s
     [Comparator pitfalls](../../lean-publication/references/palomar.md#comparator-pitfalls).
     A change to an approved statement or to a definition it rests on needs
     the user's approval again (phase 3).
   - A Sonnet that did not write them reviews the Challenge's docstrings and
     comments against the source: they are what a reader of the published
     result sees.

   Rerun the comparison for each versioned successor, after a change to a
   definition or lemma the Challenge restates, and on the final candidate.
   Then follow the project's existing freezing protocol if it has one.
   Otherwise:
   - Freeze only approved declarations that are still unproved, with a
     registered `sorry` body; never replace an existing proof by `sorry`. Every
     other `sorry`, axiom or placeholder stays forbidden. Frozen text is read
     only, byte for byte.
   - Right after approval (and the draft Challenge, if any) and before any
     launch, run `freeze_check.py record
     --out <record.json>` with `--holes <file>` for a file whose only permitted
     changes are its registered holes, `--file <file>` for a file frozen whole,
     `--decl <name>` for **every** statement of a frozen file, and
     `--module <module>` for the modules declaring them. It records the
     declarations' types and the definitions they rely on by value (`pp.all`),
     the compiled dependency modules they reach, the Lake configuration and the
     dependencies' sources. It refuses a record inside the project and a
     project not yet built once.
   - Keep the record outside every worktree and the project. Give the user the
     SHA-256 that `record` prints.
   - A hole is filled with proof text only: no command (`local instance`,
     `notation`, `attribute`, `open` or `set_option` without `in`), and no
     comment, string, raw string or `«…»` name left open. Helpers go in an
     owned helper module, with `local` instances and notations. At the first
     freeze, every file with holes already imports one owned helper module per
     node (empty until the proof), so that filling a hole never changes a
     frozen file's imports.
   - Frozen files name the paper's results by their labels and numbers, never
     by the paper's title, version or date: a later retitling would otherwise
     need a successor record for a comment line.
   - A Mathlib bump or any edit under `.lake/packages` makes `check` stop
     before running Lake: it needs the user's approval and a new record.
   - Put shared definitions in their own module; scaffold with targeted
     Mathlib imports, not `import Mathlib`.
5. **Prove node by node.** A node is dependency-ready when all its
   predecessors are `PROVED`. A proved node is **sealed** and marked `PROVED`
   only when: existing proofs are preserved; the export is recompiled;
   `freeze_check.py check <record> --root <tree> --axioms <declaration>`, with
   each declaration of the node, passes and prints the recorded SHA-256 (it
   rebuilds the frozen modules first, so count it as one build; `--axioms`
   fails on any axiom outside `propext`, `Classical.choice` and `Quot.sound`,
   `sorryAx` included; add `--module` for a module the record does not
   freeze); and an independent re-audit against the source passes. Nodes that
   share a freeze record may be sealed together, with one `check` naming all
   their declarations and each node's result recorded in its row; a dependent
   is never unlocked before its own checks pass. Statement-fidelity findings
   are not repeated while the source, the elaborated statement and its
   semantic dependencies are unchanged (`lean-statement-audit`'s evidence
   reuse); the seal's re-audit of the proof against the source is always run,
   since it checks what the proof did. Before merging a worker's worktree, run
   `scripts/merge_check.py` there: it refuses what the worker added among
   `#print`, `#eval`, `#check`, `#exit`, `sorry`, `axiom`, `native_decide` and
   `maxHeartbeats` without `in`, and names declared twice in the project (read
   from the compiled modules), then can build the library root. A result
   resting on a frozen hole or an undischarged hypothesis is never `PROVED` and
   unblocks nothing.

   **Conditional theorems.** A node whose predecessors are not yet proved can
   still be worked on in parallel: its worker proves `foo_of`, taking as
   hypotheses the predecessors' frozen statements verbatim (checked by
   elaborating both). The coordinator then writes an assembly module that
   applies `foo_of` to the sealed predecessors, and the node is sealed after
   that assembly by the usual checks. In the assembly's lambdas, name every
   binder against binders with instance or implicit arguments
   (`fun ν _ _ hL _ hI _ hk hkL`): `fun` binds positionally, so `fun ν _ hL`
   would take `L` for `hL`. When the re-audit finds a hypothesis of a frozen statement that
   the proof does not use, leave the statement unchanged and report it with its
   likely cause (the statement assumes what the source derives; the source
   states a hypothesis Lean does not need; or the result holds without it).
   Record a decisive failed route in the node's note in the plan when it
   happens, not at the next milestone: the route, the exact target, the reason,
   the path of retained evidence, and what would justify trying it again. Keep
   it after the node is proved by another route, and give it to any later
   worker on that node. A failed tactic does not show that a mathematical route
   is impossible.
6. **Check-ins.** The user answers questions, re-approves a rewritten
   statement, or assigns a stronger model to a blocking lemma.
7. **Cleanup**, by one Sonnet or Claude worker, then an independent audit:
   - dead code: before removing a declaration, check the result inventory, its
     public uses and the identities Comparator needs; remove automatically only
     private fragments whose abandonment is established; report unused public
     declarations; recompile consumers after each removal;
   - elaboration, only for a slowness measured during the campaign or a
     benchmark the user asked for (`lean-elaboration`): measure, apply its
     supported improvements, measure again (delete the measured modules'
     outputs under `.lake/build` first: Lake compares hashes, so `touch` does
     not force a rebuild);
   - frozen and advertised statements stay unchanged.
8. **Corrections to the paper**, for a paper formalization. Once coverage is
   reconciled, have each difference classified as an error in the paper
   audited by a Sonnet that did not record it (`lean-statement-audit`'s
   correction audit), keep the confirmed ones, and draft them following
   `lean-workflow`'s [corrections procedure](../../lean-workflow/references/corrections.md):
   an erratum from [`ERRATUM.tex`](../../lean-workflow/assets/ERRATUM.tex) for a
   journal paper (locations in the published version, `latexmk -pdf`);
   [`MANUSCRIPT_CORRECTIONS.md`](../../lean-workflow/assets/MANUSCRIPT_CORRECTIONS.md)
   for a paper on arXiv only or submitted; nothing beyond
   `MANUSCRIPT_RECOMMENDATIONS.md` for a paper not distributed. Close
   `CITED_WORKS_ERRATA.md` the same way under the stricter checks for cited
   works. With no error found, say so and create no file. These are drafts for
   the user: never send them to a journal, an archive, a coauthor or a cited
   work's authors.
9. **Publication**, when the project intends it. Before the candidate:
   - when the paper changed after the formalization (a final version, a
     retitling, a version said to be unchanged), compare the two sources with
     `lean-statement-audit`'s `scripts/source_diff.py`, resolve each
     substantive change in the paper or in Lean, and remap the report's line
     numbers with its line map;
   - before publishing docstring or comment rewrites of Lean files, check with
     `lean-workflow`'s `scripts/code_only_diff.py` that the code is unchanged;
   - for the main results, a final fidelity review is recommended:
     reviewers by group of results, each comparing the paper with the Lean
     clause by clause without earlier verdicts, plus a blind read-back of the
     main statements compared with the paper.

   Then hand the final tree and evidence to `lean-publication`.

If a frozen declaration turns out to be wrong, stop the affected branch, obtain
the user's ruling, create a versioned successor, re-anchor the graph and
invalidate dependent proof and audit status. Never repair a frozen statement in
place. When the source itself is wrong, record it as an error in the paper for
phase 8.

## Coordinator effort

The coordinator runs at `xhigh` for phases 1 to 4 (blueprint, dependency
graph, key statements, freeze): it interprets the source and writes the
statements and interfaces, where a mistake costs a versioned successor and the
work built on it. Once the key statements are frozen, phase 5 may run at
`high`: dispatching dependency-ready nodes, reviewing diffs and sealing are
short turns, and every seal is still checked by recompilation, axioms,
`freeze_check.py` and an independent re-audit. Return to `xhigh` to arbitrate a
blocker, diagnose a node at the second step of the
[escalation ladder](claude-profile.md#escalation), write or revise a statement
(a new key statement or a versioned successor), and for phase 8.

The coordinator cannot change its own effort: it proposes the switch in its
settings report, and the user applies it with the client's effort control or by
resuming the session with `--effort high` or `--effort xhigh`. Record the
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
materially new approach; useful progress is a validated lemma, a reproduced
obstruction, a usable representation or a route ruled out for a precise
reason.

## Token ledger

Register at setup when the formalization will be published (its AI statement
reports the counts), or when the user asks for token accounting or a comparison
of models or efforts. Registering calls no model. Register each Claude Code session of the campaign:

```sh
SKILL_DIR=.claude/skills/lean-orchestrator
python3 -I "$SKILL_DIR/scripts/token_ledger.py" register --project .
```

It reads the session id from `CLAUDE_CODE_SESSION_ID`; elsewhere pass
`--session <id>`. Add `--end` when a session leaves the campaign.
`token_ledger.py report --project .` prints one row per agent, model and
effort, in tokens (it reads the registered transcripts, the Codex workers'
`settings.json`, the Claude workers' `outcome.json` and the VM runs'
`usage.json`; it calls no model). Tokens of different models are not comparable
in cost. Attempts run on a worker node count once their folders are copied back
into `.orchestration`.
A repair rate, if reported, counts each initial candidate with a known first
review once: a repair is a correction needed to meet the original brief, not
optional cleanup or a changed brief; repair rounds, attempts that produced no
candidate, and candidates awaiting review are reported apart.

## Close note

At the close, or when handing over at a resource limit, write a few lines in
the plan: what the skills should change, each with the observation, the path of
its retained evidence, and the installed skill tag with any local override.
They are read when the next release of the skills is prepared, and never edit
the profile by themselves. One reproducible correctness defect can justify a
fix; routing or performance advice needs observations from comparable work.
Keep missing values unknown, and launch nothing just to write the note.

## Measuring local resources

The local defaults target a four-core Mac with 32 GB of memory. Observe one representative build
(`top -l 1 -s 0 | head -12`, `memory_pressure`, `sysctl vm.swapusage`) and
adjust: drop to three Codex workers, then two, if pressure turns to warning or
swap keeps growing.

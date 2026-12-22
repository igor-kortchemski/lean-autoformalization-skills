# Palomar preparation and publication

Use the preparation guidance for GitHub publication artifacts as well as Palomar.
Read [requirements.md](requirements.md) and refresh its official policy, metadata,
and allowlists when making compatibility-sensitive design choices and preparing
the final candidate; do not repeat this for every proof edit. Record the policy
revisions used with the candidate's existing evidence. Resolve material conflicts
before claiming compliance. Pipeline revisions matter when full verification is
requested; artifact preparation alone does not run it.

## Prepare the mathematical interface

Identify the exact exports, repository snapshot, project/configuration paths,
and substantive development behind any wrapper. Use the official starter as a
reference, preserving the existing project. Required toolchain changes or new
Challenge holes remain subject to the project's rules and existing authorization.

Keep Challenge small, readable, and independent of proof modules. Its statement
imports must satisfy the current allowlist. Challenge and Solution declarations
must have the same fully qualified names and types, with matching mathematical
dependencies. Comparator must validate this correspondence; similar-looking
source text is insufficient. Inspect the actual Solution and its axiom closure.
Every name `comparator.json` selects needs a declaration line of its own in the
Challenge, or intake refuses it ([anchors](#comparator-pitfalls)).
Draft the Challenge as soon as the public statements are settled, and run the
statement comparison then, before proof work: the
[pitfalls below](#comparator-pitfalls) are cheap to fix at that point and cost
proof rewrites and a new candidate at the end.

Compare every advertised declaration and its semantic definition closure with
the paper. Keep conditional results visibly conditional, explain encoding
differences, and check any specialization from a more general Lean theorem.
Reconcile the selected exports with the shared correspondence record; Palomar
may cover a narrower, accurately described selection than the whole repository.
Do not claim the written proof was formalized when the Lean proof bypasses it.
Preserve established requirements concerning the paper's main strategy and novel
arguments; routine implementation differences need no note or approval.

Write factual `formalization.yaml` metadata using the current schema. Explain
sources, scope, authorship, license, automation, proof correspondence, review,
and known limitations. Include a readable mathematical account of every selected
result. Do not infer human review, endorsement, novelty, or the submitter's
relationship from code ownership alone. Preserve third-party notices and
distinguish paper authors from formalization contributors.

For a formalization of one paper, the project name (`project.name` in
`formalization.yaml`), which the registry shows as the entry's title, is the
paper's exact title: that of the version formalized, as cited in the sources,
with its capitalization and punctuation, its mathematics in plain text or
Unicode, and no prefix or suffix such as "Lean formalization". This holds when
the entry covers only some of the paper's results and when several entries
come from one paper; the project description, the entry's abstract, says
which results are formalized. The README's title is the same
([github.md](github.md#help-readers-find-check-and-use-the-result)). An entry
drawn from several papers, a book or a library has a title chosen by the
maintainer.

Review the entire submitted tree, including unused files and local dependencies,
against current policy. On a Palomar-only request for an existing public commit,
modify only what submission requires; identify any necessary new candidate.
GitHub presentation improvements and a GitHub Release are not prerequisites.

## Check the public claims

Read each final abstract (`project.description`) on its own. For each
mathematical claim, find the supporting Lean declaration, unfold the
definitions that fix its meaning and look for a case where the sentence
promises more. Include necessary qualifications in the abstract itself.

- **Selection.** Compare `theorem_names` and `definition_names` in this
  entry's Comparator configuration with `status.main_results` and the
  correspondence record. Identify results proved elsewhere and declarations
  shared across entries. Count paper results separately from helper lemmas.
- **Hypotheses and conclusions.** Check every assumption affecting a conclusion
  or a constant, including index ranges, endpoints, centering and normalization.
  Distinguish marginal from joint convergence and finite bounds from asymptotic
  ones. If a proof leaves a hypothesis unused, claim a stronger theorem only
  when a compared declaration states it.
- **Proof dependencies.** Trace the Solution's substantive inputs to their
  proofs. Name any dependency supplying a result credited to the project.
  Explain what a local specialization adds to an imported general theorem.
- **Boundary cases.** Apply the [statement audit](../../lean-statement-audit/SKILL.md#compare-the-mathematics).
  For instance, two conditional laws can agree on a zero-probability event
  because both return a default. Explain the default separately from the
  conditioning result for positive probabilities.

Check the metadata, README, correspondence record and docstrings for the
same claims, including those shared with other entries. For each mismatch,
record the sentence, declaration and proposed correction. Recheck affected
claims after edits, including cuts to fit the abstract or changes to the
selection.

## Comparator pitfalls

Met with Lean 4.35.0 by a one-file Challenge restating 20 statements and the
100 definitions and lemmas they reach, from several modules (November 2026).
Each resolution leaves statements and definitions unchanged; record the
mismatches and their resolution with the candidate's evidence.

- **Reached lemmas carry their proofs.** A lemma that a statement's
  definitions reach (through a subtype or a proof inside a definition's body)
  is restated in the Challenge with its proof, and its proof term must match
  the development's. A proof that uses module-private auxiliaries, such as
  those `simp` creates, cannot be restated in one file, and a proof whose term
  depends on instances found through the imports may differ. Rewrite such
  proofs in the development (explicit induction or term, a narrower
  `simp only`), then list the Challenge's constants to confirm that no
  `_private` name remains.
- **Shared matchers.** Within one module, Lean reuses an auxiliary matcher for
  structurally identical `match` expressions. Two definitions from different
  modules of the development, restated in one file, then share a matcher,
  and the later one's auxiliary name differs from the development's.
  `set_option bootstrap.genMatcherCode false in` on the later definition gave
  it its own matcher, as in the development, without changing a kernel term.
  It is an internal option: check it again after a toolchain change, and say
  in a comment that it only aligns auxiliary names.
- **Shared proof auxiliaries** (December 2026). Within one file, Lean reuses
  an auto-generated `X._proof_N` whenever its type matches one already
  created (every proof of `(1+1).AtLeastTwo`, say), so a one-file Challenge
  refers to another auxiliary name than the development. Declare such
  auxiliaries explicitly in the development, under its own names, and
  reference them.
- **Instance paths.** With the Challenge's imports, instance search can find
  a different, propositionally equal instance, so an elaborated statement or
  definition differs from the development's. Spell the development's instance
  explicitly (for example `NormedSpace ℝ ℝ` in an integral, or the
  `SemilatticeSup` path of `Finset.sup`), with a comment saying it is only a
  spelling.
- **Configuration fingerprints.** Adding the Challenge and Solution targets
  changes the Lake configuration, which freeze records may fingerprint: add
  them before recording a freeze, or re-record under the project's protocol
  and show that every declaration hash is unchanged.
- **One mismatch per run.** A local diagnostic that stops at the first
  mismatch turns each fix into a new run (about three minutes each);
  comparing the two exports declaration by declaration finds all of them at
  once.
- **Anchors for intake** (December 2026). Palomar's intake renders the
  Challenge and refuses every theorem, definition or instance selected in
  `comparator.json` that has no compiler-backed source anchor there: "Each
  theorem, definition, or instance selected by comparator.json must have a
  compiler-backed declaration anchor in the rendered Challenge. Anonymous
  instances currently have no such Verso anchor." Lean's auxiliary lemmas
  have none either, such as the `X._proof_N` of a structure instance
  (`where`) or of a `def` built with structure syntax. Neither a local
  Comparator run nor the official full preflight detects this: a Challenge
  that passed both was refused for 23 such names. Give every selected name a
  declaration line of its own. Avoid selecting auto-generated names, or
  declare each one explicitly before `X` (`theorem X._proof_N : T := by sorry`,
  a construction hole) and write `X`'s fields explicitly so that they refer to
  it. Unselecting a reached auto-generated lemma instead makes Comparator
  compare it in full, proof included, which fails when the Challenge,
  importing all of Mathlib, elaborates that proof differently (for
  `SimpleGraph.Connected.metricSpace._proof_1`, one side used
  `CharP.cast_eq_zero` where the other used `Nat.cast_zero`).
  [`scripts/challenge_anchors.py`](../scripts/challenge_anchors.py)
  `Challenge.lean comparator.json` lists the selected names without a
  declaration line (exit 1); run it with each statement comparison and
  before intake.

  To find what to declare, print the development's value with
  `set_option pp.structureInstances false` (a plain `#print` hides default
  fields such as `edist`, whose proof is itself a `_proof_N`), then write every
  field of `X`, defaults included (`edist`, `toUniformSpace`, `toBornology`),
  with the same terms. When a lemma's type mentions a private declaration (the
  `edist_dist` field of a pseudometric built with `where` mentions Mathlib's
  `dist_nonneg'`), name it with
  `open private dist_nonneg' from Mathlib.Topology.MetricSpace.Pseudo.Defs in`
  before that one statement, preceded by
  `set_option backward.privateInPublic.warn false in`, which silences only the
  private-in-public warning and changes no value. After adding anchors, rerun
  the statement comparison, Comparator, `leanchecker` and any other kernels
  required by the pinned pipeline.

## Verify and submit

Run focused project checks and local comparison as useful. Before intake, run
[`scripts/challenge_anchors.py`](../scripts/challenge_anchors.py) on the
candidate's Challenge and `comparator.json`; it must exit with 0. It also lists
every tracked Lean file that does not begin with `module`, the root import file
included (`lakefile.lean` is exempt): the official preflight refuses such a file
at its source check, after every local build and comparison has passed. Follow
[submission.md](submission.md) when full verification or submission is requested,
reusing existing authorization. Artifact preparation alone does not run the full
preflight or contact registry intake. Report unrun checks; never claim they passed.

Share applicable builds and reviews with GitHub preparation. A successful full
preflight can satisfy the isolated mechanical checks it covers for the same
candidate; it does not replace source review or uncovered project checks.
Treat incomplete runs, resource failures, and missing reports as unverified.
Correct the cause before retrying; never weaken the theorem or bypass a
mandatory checker to obtain a green result.

Public release, preflight, intake, and registration can have different effects
and authorization scopes. Follow the live protocol, reuse permission that
covers the concrete action, and present any missing required decision with its
source. Registration requires the user's decision about the returned review,
as detailed in [submission.md](submission.md). Report actual returned status:
passing preflight does not register a result or guarantee the editorial outcome.

---
name: lean-workflow
description: Write, repair, or refactor Lean 4 proofs in Mathlib projects. Use for ordinary formalization work, including paper-result coverage, lemma search, and focused validation, and for drafting the corrections that formalization finds (an erratum or list of corrections to the paper, errata to cited works); use specialized skills only for design, source audits, measured performance, coordination, or publication.
license: CC-BY-4.0
---

# Lean proof development

The output is useful Lean mathematics with evidence for the claim being made.
Reviews and records apply to main results and milestones, never per helper.
Read the project's instructions, pinned environment, nearby code, and declared
source scope first. Existing author approvals, frozen interfaces, freeze
records, quarantine rules, and build limits remain binding; this skill does not
authorize changing them.

Work autonomously within existing authorization; ask only for an essential
missing input, decision or permission, naming the blocker and continuing
independent work; if questions are not allowed, record the blocker and leave
dependent work pending, never guessing mathematics or permission.

When assigned by a coordinator, follow the brief's file ownership and resource
limits. Request reviews, reinforcement, or a heavy build from that coordinator;
do not launch other agents yourself. Return the changed files, useful findings,
remaining obstruction, and actual validation output so work can be continued.

## Work at the smallest useful scale

1. Identify the exact goal and its mathematical source, if any. Inspect the
   definitions that determine its meaning and distinguish source assumptions
   from facts that the proof must establish.
2. Search the installed Mathlib revision and the project before inventing an
   object or lemma, by mathematical concept, namespace, conclusion shape, and
   nearby APIs. Inspect the actual declaration, hypotheses, and imports. Use
   [proof-tools.md](references/proof-tools.md) when search or tactics stall.
3. Before substantial proof work on a main source result, or on work depending
   on a source-facing interface, obtain a passing independent statement review:
   [`lean-statement-audit`, Early statement checkpoint](../lean-statement-audit/SKILL.md#early-statement-checkpoint).
4. Write a proof or a genuinely reusable helper. Conditional helpers are useful;
   their hypotheses must be discharged when proving the advertised result.
   A helper assuming an unfinished estimate is not a proof of that estimate.
5. During iteration, compile the narrowest useful target with the project's
   build wrapper if provided. Once edits to exported types, definitions,
   imports, instances, attributes, or visibility stabilize, validate affected
   consumers before integration or completion, with the smallest existing
   target covering the advertised result and those consumers (broaden if
   coverage is uncertain; keep repository-mandated checks). Probe in the
   approved scratch area and remove temporary files after recording evidence.
6. Inspect the diff, resolve relevant warnings, and report the proved export,
   validation, and remaining mathematical obligations. In a paper-companion
   project, update coverage at a coherent milestone.

When the brief or the project rules grant the `lean-beam` tools, use them in
the inner loop instead of temporary probes that reload imports: goals at a
tactic, `#check`, `#print` and tactic trials at the real source position.
Follow the installed `lean-beam` skill for the commands; these rules and the
project's prevail over it, so never run `lake clean` or create Beam
checkpoints (`save`, `close-save`). A probe edits nothing: to keep a result,
edit and save the file, then synchronize it. Beam results are development
feedback; the compilation of step 5 and the axiom check below remain the
evidence. Close the documents you opened, always before a `lake build`, and do
not open or synchronize one while a build runs on the same checkout.

Reuse search results and diagnostics. If attempts reach the same obstruction
without new evidence, change route or isolate the missing lemma. After two
materially different unsuccessful approaches to the same obligation (minor
tactic variations do not count), stop and return a diagnosis: the exact goal,
the approaches tried, and the missing input or mathematics, without weakening
the target. End work when the scope is verified, the user requests a stop, or
no useful authorized work remains. If a resource limit prevents further work on
your task, suspend it with a useful handoff; the coordinator can continue other
authorized tasks within their own limits.

Prefer nearby Mathlib naming and proof style. Use explicit intermediate facts
where they clarify the argument; keep successful concise automation when it is
readable and affordable. Replace exploratory search tactics with their found
proofs before landing. Do not mechanically rewrite every `simp` or `nlinarith`.

## Cover the paper while allowing better proofs

Prioritize every main result and the dependencies needed to establish it,
while retaining all other in-scope claims as completion obligations: every
theorem, proposition, lemma, corollary, and substantive claim of the declared
scope needs a proved Lean statement with the same mathematical content, or a
checked specialization of a proved, more general one. Track this at coherent
milestones in the project's coverage record or `FORMALIZATION_REPORT.md`
(template [assets/FORMALIZATION_REPORT.md](assets/FORMALIZATION_REPORT.md),
copied to the project's root). An isolated lemma task updates an existing
applicable record without a new paper-wide inventory.

Proof details may differ: suitable library results, equivalent representations,
extra helpers, local arguments, and routine reordering are allowed. Prefer the
paper's main strategy and novel ideas. Record only substantive departures,
corrections, or changed coverage in the report; put useful exposition advice in
`MANUSCRIPT_RECOMMENDATIONS.md` (template
[assets/MANUSCRIPT_RECOMMENDATIONS.md](assets/MANUSCRIPT_RECOMMENDATIONS.md)),
which may remain empty. A different proof does not silently validate or repair
a manuscript argument that it bypasses.

## Record the corrections formalization finds

Classify each recorded difference when you record it: an **error in the paper**
(a false or overstated claim, a missing hypothesis without which a claim fails,
a proof step that does not follow, a wrong constant, exponent or case), an
**imprecision** (right mathematics, unclear convention, quantifier, domain or
boundary case), or a **formalization choice**. Give each error a reason a
reader can check: a counterexample, or the step that fails and why. An error,
in the paper or in a work it cites (with the version read and its exact
location), stays suspected until an independent audit confirms it. Never send a
correction or an erratum to anyone. The publication-status question, the
erratum or `MANUSCRIPT_CORRECTIONS.md`, their `.gitignore`, and the register of
errors in cited works follow [references/corrections.md](references/corrections.md).

## Preserve the mathematical target

Keep the source carriers, boundary cases, normalization, and quantifier order.
In particular, a uniform constant must not acquire dependence on a parameter
through reordered binders. Audit bundled assumptions as carefully as explicit
hypotheses. Proving a convenient specialization is progress toward a target,
not completion of the original target.

Treat an unused-hypothesis warning on a source-facing statement as a finding.
If the statement assumes what the source derives, restate it to conclude what
the source concludes, and have the restated statement reviewed again. If the
source states a hypothesis Lean does not need, such as $y \neq 0$ when
$x/0 = 0$ in Lean, keep it, named with a leading `_`, and give the reason in a
comment. If the result holds without it, keep the source's statement and prove
the general one as a separate lemma. Never change a frozen statement this way:
report the finding to the coordinator or the user instead.

Definitions must have their claimed meaning on the domain actually used. An
existing totalized Mathlib definition or a classical choice can be legitimate;
check its side conditions and characterization instead of banning its syntax.
Do not invent a default value or opaque assumption bundle to bypass missing
mathematics. Keep experimental encodings visibly provisional until justified.

Never introduce a custom axiom or an unapproved proof hole. A Comparator
Challenge hole is a separate, explicitly governed statement artifact, not a
development shortcut. Do not import a Challenge or quarantined draft into proof
code.

## Build and kernel discipline

Work intended for publication, GitHub-only included, targets Palomar-compatible
artifacts by default ([requirements](../lean-publication/references/requirements.md),
consulted before publication-sensitive interface or dependency choices); an
ordinary local proof task needs no publication checks, and full Palomar
preflight needs a request. Preserve established versions and proof policy;
report conflicts before changing them. Design work uses `lean-project-architecture`.

- Preserve the pinned Lean/Mathlib versions. Do not run `lake clean`, remove
  dependency artifacts, or update pins as a debugging shortcut.
- Respect shared build limits; do not kill another session's processes or
  overwrite its work. A focused target may rebuild upstream project modules;
  preserve installed dependency artifacts according to repository policy.
- Keep a running build's source files and dependencies stable. Continue edits
  only on independent files or an isolated copy; coordinate before changing
  inputs being checked, and refresh affected evidence after changes.
- Use `module` and the pinned toolchain's visibility conventions for publication
  source files. Keep proof implementations out of the Challenge import closure.
- **Axioms.** Follow the project's trust policy for computational proof methods
  and inspect actual transitive axiom closures in the pinned toolchain, for
  relevant definitions as well as headline theorems. For publication targets,
  only `propext`, `Classical.choice`, and `Quot.sound` may appear, subject to
  any stricter project policy: no `sorryAx`, custom axiom, or native-evaluation
  axiom (including any introduced by `native_decide` or `bv_decide`; the names
  depend on the toolchain). Report an incompatibility with established policy
  before changing it; never widen the policy to pass a check. Keep generated
  kernel terms reasonably small.
- After a coherent group of edits, compile the relevant module and batch related
  `#print axioms Namespace.theorem` queries in one temporary probe, with
  imports made current through the project wrapper or a dependency-aware Lake
  command; a text search cannot establish the closure. An earlier verification
  claim still requires current evidence. Reuse check outputs only under
  [`lean-statement-audit`, Reuse earlier evidence](../lean-statement-audit/SKILL.md#reuse-earlier-evidence);
  if unsure, rerun the focused incremental check.
- When an edit is meant to change only comments and docstrings (a
  documentation pass before publication), check it with
  [`scripts/code_only_diff.py`](scripts/code_only_diff.py): identical code
  cannot change any declaration, so no rebuild is needed; anything else,
  including an added or moved docstring, is rebuilt.

An axiom report checks dependencies, not source fidelity or independent kernel
replay: at a main theorem, a changed mathematical interface, or a coverage
milestone, have the changed results reviewed with
[`lean-statement-audit`'s coverage audit](../lean-statement-audit/SKILL.md#audit-coverage-and-proof-correspondence).
For routine helpers, a focused check is enough unless the repository requires more.

---
name: lean-statement-audit
description: Check that Lean declarations faithfully cover claimed paper results and that their proof evidence supports the claim. Use for early statement checks, source coverage, interface approval, semantic changes, main-result completion, publication review, or auditing claimed errors in the paper or in cited works before an erratum; not for every helper lemma.
license: CC-BY-4.0
---

# Review statements, coverage, and evidence

Reviews and their records apply to main results, source-facing interfaces and
milestones, never per helper; record them in the project's existing record or
handoff, without a new manifest, ledger or form. Identify the exact exports, source version and locations, declared scope,
relevant author rulings, and code revision. If a frozen manifest exists, verify
its identity using the project's checker before reviewing. Keep the review
read-only unless fixes were requested. Review main results and their required
dependencies first, while retaining all other in-scope claims in the audit.

Work autonomously within existing authorization; ask only for an essential
missing input, decision or permission, naming the blocker and continuing
independent work; if questions are not allowed, record the blocker and leave
dependent work pending, never guessing mathematics or permission.

## Early statement checkpoint

Before substantial proof work on a main source result, or substantial work
depending on a source-facing interface (by one worker or delegated), the
statement needs a passing fidelity review by one reviewer who did not author
it; [self-review](#give-a-proportionate-verdict) does not pass. Exploration,
searches and independent work go on meanwhile; sustained implementation of the
chosen route waits. The reviewer receives the source version and exact
locations, the declaration, its relevant definitions and any earlier review,
reconstructs the source meaning first, then applies
[Compare the mathematics](#compare-the-mathematics) to the elaborated statement
(current elaboration evidence or a focused check, within the proof-hole rules).
Batch related statements; review shared definitions once. A pass establishes
fidelity, not the proof: proof, coverage, full-build and Comparator checks stay
at their milestones, and work proceeds without further user approval or
installation unless the project requires one. An unresolved mismatch,
ambiguity or missing characterization bridge blocks a pass for the claims
relying on it: the bridge, even a main result, is reviewed against its explicit
source obligation without assuming its conclusion, then proved. Record the
source and declaration, reviewer, verdict and findings briefly; resolve
findings within existing authorization and resubmit only the affected parts;
reuse a pass under [Reuse earlier evidence](#reuse-earlier-evidence). Without
an independent reviewer, report it once and keep the work exploratory. In a
book project (`lean-book`), the user's freeze of a statement is its review; an
agent review is needed only when the user delegates it.

## Compare the mathematics

Read the source statement independently of the implementation. Reconstruct its
premises, quantifiers, conclusion, and definitions. Then inspect the Lean
declaration and the project definitions that determine its meaning, including
notation, coercions, structures, and instance arguments.

Check especially:

- **Premises:** every logical assumption comes from the source, genuine standing
  assumptions, necessary typing, or an explicit author ruling. Expand bundles
  far enough to expose hidden estimates or existence assumptions.
- **Scope:** quantifier order preserves uniform constants and shared witnesses;
  a theorem split does not silently replace one witness with independent ones.
- **Binder types.** In a temporary probe, print the statement and relevant
  definitions with `set_option pp.numericTypes true` and
  `set_option pp.funBinderTypes true`. State the inferred type of every
  bounded variable. For example, Lean can read `∃ ε > 0, ε < 1` as a claim
  about natural numbers. Check the elaborated type even when notation such
  as `∀ x ∈ s` still hides it. Resolve any ambiguity before approval.
- **Meaning:** carriers, finite/infinite cases, normalization, signs, scaling,
  endpoint conditions, and coercions match the claim.
- **Definitions:** the exported object has the required characterization where
  the theorem uses it. A totalized library convention or non-unique choice is
  acceptable only when its side conditions and required invariance are justified.
- **Strength:** a specialization, conditional helper, or changed conclusion is
  described honestly and is not counted as the original source result.
- **Hidden content:** the conclusion is not carried by a hypothesis, a structure
  or class field, or a class with no genuine instance. Project definitions are
  not hollow: none ignores a parameter, replaces a condition by `True`, or is a
  `def` returning `Prop` that stands in for a theorem. An abstract proxy for a
  source quantity is connected to it by a proved theorem. A comment that
  justifies a deviation is not evidence that the deviation is acceptable.
- **Degenerate cases:** the statement still says what the source says at its
  degenerate points: zero denominators ($x/0 = 0$ in ℝ; in ℝ≥0∞, $0/0 = 0$
  and $x/0 = \top$ for $x \neq 0$), empty supports and index sets, point
  masses and deterministic laws, the zero measure and $\mu\,\emptyset = 0$,
  and boundary parameters. For a statement with a division, a conditioning, a
  measure, or an index set that may be empty, instantiate one such case in
  Lean (a small probe, granted by the brief) and say whether the conclusion
  is still the source's.
- **Restricted limits.** For a limit as an admissible size tends to infinity,
  check whether the hypotheses ensure arbitrarily large admissible sizes for
  each allowed choice of parameters. Inspect the actual source filter.
  On ℕ, restricting `atTop` to a finite set `S` gives `atTop ⊓ 𝓟 S = ⊥`,
  so every limit holds. On the subtype `S = {1, 2}`, its own `atTop`
  concentrates on 2 and satisfies `NeBot`. To justify growth to infinity
  in this formulation, check that the inclusion tends to `atTop` on ℕ
  and that the source filter is nontrivial. Flag missing conditions before
  freezing and explain any intentionally vacuous cases.

When there is a concrete reason to suspect a mistranslation, check whether the
premises have become jointly contradictory. A witness must satisfy all premises;
a counterexample must also refute the exact conclusion. A short proof or proof
by contradiction alone is not evidence of vacuity. Compare any finding with the
source and report source contradictions without arbitrarily changing the target.
Failure to find a counterexample does not certify fidelity.

A theorem proved from an extra estimate is useful as a helper. To certify the
source result, find the proof that supplies that estimate and exports the exact
source type. If an encoding differs from the source, inspect its equivalence or
characterization theorem. Record unresolved ambiguities instead of certifying
them.

## Audit coverage and proof correspondence

Keep an isolated theorem review scoped to that theorem and its relevant
dependencies. For a broader paper review, initially inventory every theorem,
proposition, lemma, corollary, and substantive claim in the declared scope,
including claims in remarks, independently of the implementation; reuse an
already checked inventory when its source and scope are unchanged. Check the
entries of the coverage record or `FORMALIZATION_REPORT.md` against exact
proved declarations or verified specializations of more general ones; never
count conditional helpers, unproved bridges, or similar-looking theorems as
complete. At intermediate milestones, review changed results and affected
dependencies, preserving individually valid entries. Repeat the whole-scope
omission scan when the source or declared scope changes and before claiming
whole-paper completion.

Check that substantive differences are recorded but routine Lean details are
not. An alternative proof may verify the result without checking the paper's
argument; a bypassed novel method, central construction, or manuscript gap must
be stated. Check that adopted routes preserve the requested mathematics,
complete declared coverage, and established project requirements; a different
route alone requires no approval. `MANUSCRIPT_RECOMMENDATIONS.md` is advisory,
but correctness issues that affect coverage also belong in the report.

## Audit corrections to the paper and errata to cited works

Before an error in the paper enters an erratum or `MANUSCRIPT_CORRECTIONS.md`,
or an error in a cited work is confirmed in `CITED_WORKS_ERRATA.md`, a reviewer
who did not record it tries to refute it with the checklists of
[references/correction-audit.md](references/correction-audit.md), and gives a
verdict per entry: confirmed, reclassified, or withdrawn.

## Check the proof evidence

Compile the exact targets and inspect `#print axioms` through a temporary probe
with current imports, batching related queries after coherent edits. An earlier
verification claim still needs current evidence. The permitted axioms are those
of [`lean-workflow`'s build and kernel discipline](../lean-workflow/SKILL.md#build-and-kernel-discipline).
A successful Lean Beam probe, an empty goal list (a probe running `sorry`
leaves none either) or a "save ready" status (which tolerates `sorry`) is
development feedback, not proof evidence: base the verdict on the compiled
targets and the axiom check. An independently reconstructed exact-type
`example` can catch binder or elaboration surprises; use it when useful or
required, without a proof hole.

Trace the advertised proof through its project-local dependencies. A
substantial-looking lemma it does not use proves nothing for it; a `sorry`,
`admit` or axiom moved or renamed into a helper still counts; `exfalso`,
`False.elim` or `Subsingleton.elim` producing the main result calls for the
vacuity check above.

Respect frozen-file and Challenge exceptions precisely. An allowed draft hole
can coexist with a faithful statement, but its export is still unproved. Never
use a draft to certify a dependency or weaken a frozen statement to close it.

For publication, check the Challenge/Solution pair, the Comparator evidence and,
for a requested full verification, the Palomar mechanical report as
`lean-publication`'s
[complete mechanical preflight](../lean-publication/references/submission.md#complete-mechanical-preflight)
describes (repository, commit, paths and compared declarations; the mandatory
kernel results; and, when only the artifact was prepared, the report that this
check was not run). Review the Challenge against the mathematical source independently
of the proof: two matching interfaces can share the same source error.
Check the [public claims of each entry](../lean-publication/references/palomar.md#check-the-public-claims)
against the declarations and their proof dependencies as well.

## Reuse earlier evidence

Reuse mechanical outputs only when the checked source, proof bodies,
dependencies, toolchain, configuration, and targets are clearly unchanged; a
matching commit, unchanged signature, or worker summary is insufficient, a
summary is never a source audit, and no separate evidence cache is kept. Reuse
statement-fidelity findings when the source, elaborated statement, and semantic
dependencies are unchanged, and recheck the affected parts after a change to
them. Proof-correspondence
findings also depend on the proof route and relevant implementation
dependencies: after proof changes, refresh the affected findings and preserve
the rest; a tactic-only refactoring need not cause a full source audit.
Preserve findings, including unresolved issues, and review status; honor any
required fresh review. Rerun focused checks or review when uncertain.

When the source paper changes (a new or final version, or one said to be only
renamed), compare the two LaTeX sources with
[`scripts/source_diff.py`](scripts/source_diff.py) before reusing anything: it
lists each numbered statement and labelled display as unchanged, changed (with
a word diff), moved (its number may change), added or removed, and maps old
line ranges to new ones. A reviewer classifies each change as notation only or
substantive; every substantive change is resolved in the paper or in Lean, and
references to the source are remapped.

## Give a proportionate verdict

Separate statement fidelity, scope coverage, proof-route correspondence, proof
completion, Lean checks, Comparator evidence, and Palomar verification. Never let one compensate
another: a sorry-free proof of an unfaithful statement fails. Give
concrete findings with source/code locations and missing evidence. Do not
manufacture a passing verdict from a completed table.

For main-result completion and final deposit, prefer a reviewer who did not
write the declaration; qualifying reused independent review satisfies the
corresponding obligations. Label a self-review as such. It never replaces an
available or required independent review, never passes the early statement
checkpoint, and does not become independent through reuse.

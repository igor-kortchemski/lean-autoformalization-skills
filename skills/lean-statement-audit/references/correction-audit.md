# Audit corrections to the paper and errata to cited works

Read by the reviewer of an entry before it enters an erratum,
`MANUSCRIPT_CORRECTIONS.md` or `CITED_WORKS_ERRATA.md`
([`lean-workflow`'s corrections procedure](../../lean-workflow/references/corrections.md)).

## Errors in the paper

Before an error in the paper enters an erratum or `MANUSCRIPT_CORRECTIONS.md`,
have a reviewer who did not record it try to refute it. Claiming an error that
is not one does more harm than missing one. Read the source location in the
version the deliverable cites, and check:

- the notation, conventions and standing assumptions of the paper, including
  those stated in another section, a footnote or an earlier paper it relies on;
- whether the claimed counterexample satisfies every hypothesis of the paper's
  statement, as the paper means it, and violates its conclusion;
- whether the failing step is really used, or another argument in the paper
  covers it;
- that the Lean evidence formalizes the paper's statement and not a
  mistranslation, and is proved without `sorry` or unexpected axioms;
- that the correction is the smallest one that makes the claim true, and that
  its stated effect on the main results is right;
- that an imprecision or a formalization choice has not been recorded as an
  error.

Give a verdict per entry: confirmed, reclassified, or withdrawn, with the
reason. Only confirmed entries go into the deliverable.

## Errors in cited works

For an entry of `CITED_WORKS_ERRATA.md`, an error in a work the paper cites, the
bar is higher: it says that other authors are wrong. Apply the checks above to
that work, read in the version the entry names, and also check:

- the cited work's own conventions, normalizations and standing assumptions,
  which may differ from the paper's (a sign, an orientation, a parametrization);
- that the work states the claim in the form recorded, and that a misreading or
  a wrong citation by the paper is not being attributed to the work;
- whether a published erratum, a later version or the later literature already
  corrects it, and that the entry says what was searched;
- that the evidence is a counterexample or a corrected version proved in Lean,
  or a refutation that you checked yourself against the version read.

Without such evidence the entry stays suspected; give the same verdicts
otherwise, and check the entry's stated effect on the paper formalized. A
book's errata register (`lean-book`) is audited at this bar.

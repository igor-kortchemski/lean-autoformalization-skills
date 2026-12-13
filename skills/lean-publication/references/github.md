# GitHub publication and reader experience

Use for GitHub or both destinations. Reuse the existing repository, working CI,
documentation, and citation files. The community
[LeanProject template](https://github.com/leanprover-community/LeanProject) is a
reference for substantial projects, not a required migration for a small one.

For published mathematical results, prepare the artifact under the current
[Palomar requirements](requirements.md), including the interface and metadata in
[palomar.md](palomar.md). A GitHub-only request still uses this artifact default;
it does not request full Palomar preflight, submission, or registration. Report
incompatibilities with existing project constraints before changing them.

## Help readers find, check, and use the result

Write the README for a mathematician who has never seen the project. It
answers four questions near the top: what is proved, where to start, how to
verify it, and how to cite or help. A paper formalization follows this
outline; a library follows `lean-library`.

```text
# <paper title>       exact, as the Palomar entry's title (palomar.md)
[CI] [Comparator]     live workflow badges, or one dated status line
Lean 4 and Mathlib formalization of <title> (arXiv:<id>v<N>) by <authors>,
<journal reference if published>. **One bold status sentence**: what is
proved, the permitted axioms, no sorry outside the Challenge, the registry
entry if registered. Links: statements · correspondence record · verification.

## Main results       paper result → linked Lean declaration → one-line statement
## Where to start     the Challenge or main-results file and a few entry points
## Verify             pins, clone, cache, build, axiom and Comparator checks;
                      each check's status with the commit it covered
## How it was made    models and tools, reviews, what is not claimed
## License and citation
```

- **Main results.** Link the paper version formalized and give a brief
  mathematical summary. Index the table by the paper's results, not by
  modules, with one line of mathematics per result; about ten rows at most,
  the others in the shared correspondence record. A short paragraph follows:
  material assumptions, corrections (their number and a link to the report's
  "Corrections to the paper" section, never to the private drafts), conditional
  statements, and what is not formalized. Link the record for full scope,
  proof-route differences and verification.
- **Where to start.** Give the Challenge or main-results file and three to six
  entry points; a longer module map goes in a linked file or the API
  documentation. Use meaningful names, module explanations, and docstrings for
  the public mathematical interface. A reader should find the main statements
  without installing Lean.
- **Verify.** Provide a copyable quick start with the actual clone URL, the
  cited release checkout when applicable, prerequisites, cache retrieval, and
  build/check commands, without local wrapper scripts. Link the
  [Lean setup guide](https://leanprover-community.github.io/install/project.html)
  and explain opening the project folder in VS Code. Normally use
  `lake exe cache get` for Mathlib projects; reproduce committed pins without
  `lake update`. Say in one paragraph what CI and Comparator check, and link
  the record for the cited commit. Give the status of each check completed
  (fresh-clone build and Comparator run, CI, official preflight) with the
  commit it covered, and update it with each check, in the README,
  `formalization.yaml` and the correspondence record alike
  ([submission.md](submission.md#intake-and-registration)). Test the commands
  on the candidate.
- **How it was made.** Name the models, tools and methods, the reviews, and
  what is not claimed, such as a human line-by-line review of the proofs.
- **License and citation.** Credit authors and contributors, state the license
  (it does not cover the manuscript) and maintenance status, and give citation
  and issue/pull-request guidance. A short paragraph can suffice; reuse an
  existing `CONTRIBUTING.md`.

Keep the README to about 60–120 lines: proof sketches, module tables, check
counts and verification histories go in the correspondence record or `docs/`.
Describe the current state only, and date each count or check result; the
history of attempts belongs in the verification records. Address readers, not
the maintainer: no "the user", "as requested", "approved", "now proved" or
milestones, and no handoffs, agent instructions, installed skills or other
internal process logs in the reading path. Rewrite a development README for the
export rather than copying it, and search the public README for these traces
during the public-content review.

After each change of state (first push, release, registration), reread the
rendered README: remove pre-publication statements such as "not yet public",
replace a status line by live badges, and add the registry entry. Take the
registration state from the live registry, not from the repository's own
records, which may predate it: the `palomar/<id>-v<n>/<commit>` tags of the
repository's `PalomarArchive` fork list its registered versions, and the
registry gives each entry's version and registered commit.

For new citation metadata, prefer `CITATION.cff`; retain an adequate existing
file such as `CITATION.bib`. Distinguish the paper citation from the formalization
artifact and verify the metadata. GitHub's
[citation feature](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-citation-files)
formats CFF citations and also links other recognized citation files. A code
license does not automatically cover manuscript text, figures, or reused data.

Place both **CI** and **Comparator** badges near the README title, linked to the
actual checks for the intended branch. Follow GitHub's
[workflow badge guidance](https://docs.github.com/en/actions/how-tos/monitor-workflows/add-a-status-badge),
including explicit branch selection. Prefer separate existing statuses when
available. If one workflow backs both, keep both labelled badges and disclose
that they show the same aggregate workflow status; do not imply separate job
signals or successful comparison when that job was skipped. Reuse the workflow
without duplicate runs, a custom badge server, or infrastructure solely for
display. Do not silently substitute one combined badge for the requested pair.
State missing, pending, or incompatible checks honestly; never fabricate a pass.
A static image, such as a fixed "passed" badge, is not a workflow badge: state
a local result in the dated status line with its record instead. A branch
badge does not certify a release commit: link its actual verification
evidence separately. During local preparation, prepare the badge links and mark
checks unrun until their real destinations and results are available.

Give the repository a one-line description of the mathematics, without
process or status, and topics (`lean4`, `mathlib`, `formalization` and the
field). Verify rendered maths
and links. Preserve the user's Markdown conventions; use inline `$...$` and
display `$$` on separate lines, with blank lines around display blocks and no
undefined macros.

## Keep tooling proportionate

Start with one ordinary build workflow, preferably maintained
[lean-action](https://github.com/leanprover/lean-action), on pushes and pull
requests with dependency caching. Reuse working CI. Comparator verification is
the default for published named mathematical results, including a single theorem
or a small GitHub-only project; project size alone is no exemption.

Keep its verification surface small:

- A source-reviewed Challenge states the advertised results and their semantic
  definitions independently of proof implementation. Govern any deliberate
  Challenge holes under project policy; never import them into proof code.
- A proved Solution exposes the matching declarations. Reconcile the comparison
  list with every advertised result and inspect relevant definition dependencies.
- A reviewed configuration identifies Challenge, Solution, theorem names, and
  permitted axioms, those of [requirements.md](requirements.md) and
  [`lean-workflow`'s build and kernel discipline](../../lean-workflow/SKILL.md#build-and-kernel-discipline).
- A reproducible check uses pinned, compatible tooling and records the candidate,
  configuration, compared declarations, and actual outcome. Prefer supported
  modern tooling; do not upgrade an existing toolchain without authorization.

Use the pinned toolchain's supported interface; current Lake integrates
`lake comparator` and uses a Linux sandbox by default. Consult
[Challenges and External Checkers](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Lake/)
for configuration and platform requirements. Prefer a compatible Linux check
over disabling isolation. Run comparison at meaningful integration/publication
checkpoints. Reuse an equivalent full
Palomar preflight for the same candidate and comparison scope.

Explain concrete exceptions, such as an incompatible frozen toolchain or an
application with no advertised mathematical results. Record the missing or
inapplicable check and next step; do not manufacture a passing badge. Keep ordinary
builds and applicable axiom checks. When CI builds from source a dependency that
the Mathlib cache does not cover and that has more than a few hundred modules (a
large library, say), a step freeing the runner's disk, with a pinned action such
as `jlumbroso/free-disk-space`, is the expected case, and a review keeps it: a
workflow whose review had removed it failed at its next run with "No space left
on device" (December 2026). Without such a need, avoid runner cleanup steps;
avoid platform matrices and release automation without a concrete need.

For larger developments, use
[Lean Blueprint](https://github.com/PatrickMassot/leanblueprint) when mathematical
exposition and dependency navigation help, and
[doc-gen4](https://github.com/leanprover/doc-gen4) for searchable API documentation
on GitHub Pages. Reuse an existing site or community template, keep documentation
tooling separate from ordinary proof builds, and check the rendered navigation
and theorem links. A README and linked Lean sources can suffice for a small
project. Do not add a site merely to decorate the release.

## Prepare or publish the requested artifact

For a new public export, include all advertised proofs and required modules,
declared public dependencies, toolchain/configuration/manifest, documentation,
and licenses. Exclude generated `.lake` output and private working material.
Inspect the tree and any history being published, preserving provenance.
Commits meant for a public repository carry the maintainer's public identity,
such as a GitHub noreply address, never a local host address; check the author
and committer of every commit before the first push. Keep
the development checkout intact when an isolated export is appropriate.

A GitHub Release is optional for a repository publication request. When
requested, prepare its tag, exact commit, and concise notes identifying the
paper version, scope, verification, and limitations. Preserve cited releases;
subsequent changes receive a new version rather than moving the old tag.

If Zenodo archival is requested, follow the
[GitHub integration](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content),
enable it before the release intended for automatic archival, and verify the
returned record and version DOI. Do not claim archival merely because the
GitHub release exists. Reuse an existing archival setup.

Complete authorized repository, CI, Pages, or release actions, then verify their
actual URLs and status. Preparation alone does not authorize pushing, changing
visibility, deploying a site, or uploading an archive. Report those actions as
pending when outside scope; do not add new permission requests when the user's
existing instruction already authorizes them.

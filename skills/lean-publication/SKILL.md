---
name: lean-publication
description: Prepare, verify, and publish Lean formalizations on GitHub, in Palomar, or both. Use for public repositories, releases, GitHub deposits, Palomar submissions and revisions after Palomar review.
license: CC-BY-4.0
---

# Publish a Lean formalization

Reviews, checks and records apply to the advertised results at integration and
publication checkpoints, never per helper. Read the project instructions and
inspect the existing artifact. Infer the destination and action from the
request and prior decisions; do not require a questionnaire. A preparation
request ends with a reviewable local candidate. Carry out publication or
submission only within the user's authorization.

Work autonomously within existing authorization; ask only for an essential
missing fact, decision or permission, naming the blocker and its source and
continuing independent work; if questions are not allowed, record the blocker
and leave dependent actions pending, never guessing facts or authorization.

Prepare GitHub publication artifacts for mathematical results to meet current
Palomar requirements by default. Apply relevant constraints during design, reuse
validation evidence, and report unresolved or unverified compatibility issues.
Preserve established toolchains, dependencies, and proof policy; report
incompatibilities before changing them. Full Palomar preflight, intake, and
registration are separate requested actions; GitHub publication alone does not
request them. A request to submit includes its required verification, while
registration still requires the decision described in the submission protocol.

| Work | Read when applicable |
| --- | --- |
| Artifact preparation | [requirements.md](references/requirements.md) and [palomar.md](references/palomar.md): current constraints, statement interface, and metadata |
| GitHub publication | [github.md](references/github.md): README, public repository, Comparator, CI and badges, and requested GitHub Release |
| Requested Palomar verification or submission | [submission.md](references/submission.md): full preflight, intake, and registration protocol |
| Palomar review feedback or a revised entry | [Review and revision](references/submission.md#review-and-revision) |
| Deposit of the paper on Hexagon | [hexagon.md](references/hexagon.md): dated notes on its rules |
| Mathematical review of the candidate | `lean-statement-audit`: fidelity, coverage, proof evidence, and [reuse of earlier evidence](../lean-statement-audit/SKILL.md#reuse-earlier-evidence) |

Palomar needs a public GitHub commit, not necessarily a GitHub Release. For an
existing public commit, reuse its presentation and CI; do not redesign the
repository just to submit it. If private work must become public, prepare the
candidate and establish any missing publication authorization. Never infer
permission to expose private material from a Palomar-only request.

## Prepare the shared candidate

Identify the source paper/version, declared scope, target repository and
revision, chosen license, and actual proof status from available evidence.
Settle with the user, before building the candidate, what it publishes: the
title, the paper version (with its hash), the venue and its identifier policy,
the authors and maintainers, the MSC codes and the Git identity of the public
commits. Leave optional `formalization.yaml` fields out until known rather than
publishing placeholders. Create the candidate repository locally, install the
pre-push hook (below), then push: never `gh repo create --push`, which pushes
before any hook exists.
Preserve useful layout and history. For a curated export, record the source
revision and whether it becomes the maintained repository or is synchronized
from another development. Use an isolated export when useful; do not rewrite
history or change repository visibility to prepare it.

Reuse the project's correspondence record or `FORMALIZATION_REPORT.md` when
present; otherwise write a proportionate source-to-Lean map in the README or a
linked report, in no particular template. Reconcile advertised results with
proved declarations or checked specializations; a whole-paper claim needs the
whole-scope coverage audit of `lean-statement-audit`. Distinguish proving a
result from checking the paper's argument; explain substantive departures,
extra assumptions, and remaining gaps. The candidate's contents follow
[github.md](references/github.md#prepare-or-publish-the-requested-artifact).

Review all content that would become public for credentials,
unpublished material, and unwanted generated artifacts. Before the first push,
each push of a public repository, and Palomar intake (`--ref` the intake
commit), run [`scripts/publication_scan.py`](scripts/publication_scan.py). It
scans the published history (the ancestry of the ref: added lines, file names,
commit messages and addresses) and, apart, the working tree when the ref is
checked out, for the private drafts, home paths, the private terms of
`~/.config/lean-orchestrator/publication-terms.txt` and commit addresses
neither noreply nor allowed there. Exit 1 blocks: a history finding needs a
fresh history, since Palomar registration preserves that history permanently
([submission.md](references/submission.md#intake-and-registration)); exit 2
means the scan is incomplete (a shallow clone, no terms file, a Git command
that failed). So that no push
skips it, install [`scripts/pre_push.py`](scripts/pre_push.py) as the
repository's pre-push hook as soon as publication is planned
(`ln -s "$PWD/.claude/skills/lean-publication/scripts/pre_push.py" .git/hooks/pre-push`):
it runs the scan on every pushed commit and refuses the push when a scan does
not pass. The user alone may exempt a private remote
(`git config remote.<name>.leanPublicationScan false`) or bypass the hook;
agents never do.
The private drafts of `lean-workflow` and `lean-book` (`MANUSCRIPT_CORRECTIONS.md`,
the erratum draft and its PDF, `CITED_WORKS_ERRATA.md`, a book's errata
register) stay out of the tree and its history unless `AGENTS.md` records a
decision to publish them; only then pass one with `--allow`.
Also exclude private operational details unless the
maintainer chooses to publish them: account, workspace, organization or machine
names, quotas, plans and costs. Name models, tools and methods instead, and
keep the worker account labels and the machine name in the terms file.
The public README follows
[github.md](references/github.md#help-readers-find-check-and-use-the-result).
Preserve authorship, provenance, and third-party notices. Never invent a
license choice, endorsement, DOI, review, or missing proof count.

Publication cleanup must preserve theorem statements and their defining
dependencies. Respect frozen declarations and the project's proof policy.
Prepare documentation, Challenge/Solution, Comparator configuration, and
formalization metadata before final checks, so they describe one candidate.

## Verify once where the evidence applies

Verify the candidate using the documented commands in a clean checkout with
public dependencies. Ensure every advertised result is built; a default Lake
target may omit modules. Inspect the axiom closure against the permitted axioms of
[`lean-workflow`, Build and kernel discipline](../lean-workflow/SKILL.md#build-and-kernel-discipline)
and the existing project checks. Label unfinished work and deliberate Challenge
holes separately; report other axioms honestly. Check Palomar artifact
requirements for the published mathematical exports and the entire candidate
tree, including unused files; a compatible statement interface alone is
insufficient.

Compare the advertised results with Comparator as
[github.md](references/github.md#keep-tooling-proportionate) and
[palomar.md](references/palomar.md#prepare-the-mathematical-interface) describe,
checking that the exact candidate, configuration and compared declarations
cover the advertised exports and their semantic definitions. Have the Challenge
and the source correspondence reviewed with `lean-statement-audit`, preferring
an independent reviewer for the final mathematical interface. Check each
entry's [public claims](references/palomar.md#check-the-public-claims) once
the abstract and documentation are in their final form. Before Palomar intake,
run [`scripts/challenge_anchors.py`](scripts/challenge_anchors.py) on the
Challenge and `comparator.json`: intake refuses any selected name without a
declaration line of its own in the Challenge, which neither Comparator nor the
full preflight checks
([palomar.md](references/palomar.md#comparator-pitfalls)). Check links,
citation metadata, and generated documentation as applicable.

A clean CI build or full official preflight can satisfy checks it demonstrably
covers for this candidate: inspect its report and identity, not a green label.
Do not repeat an equivalent build because two destinations were selected, or
substitute ordinary CI for mandatory Palomar verification; build or Comparator
success alone is not full Palomar verification. Do not add a full-preflight CI
job to prepare a GitHub artifact. Changes to sources, dependencies, toolchain,
targets, or configuration require reassessing affected evidence. Report the
checks actually completed and any remaining gaps.

## Finish within the requested scope

Follow the selected reference for authorized external actions. For both, bind
the GitHub artifact and Palomar submission to the same final commit. If later
review requires changes, identify a new candidate and release version as needed;
never silently move a published release. Palomar's review-dependent registration
decision remains distinct from authorization to submit.

Return usable paths or URLs, the candidate/release commit when available, the
checks actually completed, and any unresolved limitations. State separately
what is prepared, verified, published, submitted, and registered. A failed or
pending destination must not obscure a completed one.

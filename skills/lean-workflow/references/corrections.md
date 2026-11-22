# Corrections to the paper and errata to cited works

Read by the coordinator of a paper formalization, or by the single agent when
there is no coordinator. Workers classify and report differences as
[`SKILL.md`](../SKILL.md#record-the-corrections-formalization-finds) says; the
procedure below decides what becomes of them. A book project follows
`lean-book` instead: its errors go to the book's errata register.

## Publication status

For a paper formalization, the coordinator (or the single agent) asks the
author once at the start whether the paper is published in a journal, on arXiv
only or submitted, or not distributed, and records the answer in the report. A
worker never asks, and reports the status as missing if its brief does not
give it.

## Corrections to the paper

At the end, errors in a published paper go into an erratum drafted from
[`assets/ERRATUM.tex`](../assets/ERRATUM.tex) and compiled to PDF, and errors in
a paper on arXiv only or submitted into `MANUSCRIPT_CORRECTIONS.md` at the
project root, from
[`assets/MANUSCRIPT_CORRECTIONS.md`](../assets/MANUSCRIPT_CORRECTIONS.md). Each
entry first passes an independent audit
([`lean-statement-audit`'s correction audit](../../lean-statement-audit/references/correction-audit.md)).
These are drafts for the authors: never send them to a journal, an archive or a
coauthor.

When creating one of these files, or `CITED_WORKS_ERRATA.md` below, add it (and
the erratum's PDF) to the project's `.gitignore`, unless `AGENTS.md` records a
decision to publish it: a committed draft reaches the public history, which
Palomar keeps permanently.

## Errors in cited works

Errors found in a work the paper cites or relies on (an article, preprint or
book, by other authors or by the user) are recorded in every paper
formalization, whatever the publication status, in `CITED_WORKS_ERRATA.md` at
the project root, created at the first entry, from
[`assets/CITED_WORKS_ERRATA.md`](../assets/CITED_WORKS_ERRATA.md), as soon as
they are found. Record the version actually read and its exact location; check
that work's conventions before calling a mismatch an error, and search for a
published erratum or a later version that already corrects it. An entry stays
suspected until an independent audit confirms it, under the stricter checks for
cited works of
[the correction audit](../../lean-statement-audit/references/correction-audit.md#errors-in-cited-works).

A wrong citation by the paper itself is an error in the paper, not an entry
here; a false cited claim that the paper relies on gets an entry in both
places. The register is for the user: never send it to the cited work's
authors, a journal or an archive. An erratum to a cited work of which the user
is an author is drafted from `ERRATUM.tex` only at the user's request.

# Preparing the book's source

Use this page when the project has only the PDF, or a converted text without
review records. The output is a reviewed **source package** for a declared
region: the faithful text of its targets and of the definitions and
conventions they inherit, with records showing what was checked. The PDF stays
the authority; the package is working material checked against it. Convert
the pilot region first and expand as dependencies appear. A whole-book
conversion is optional and uses the same units and checks.

Small Lean probes, such as a Mathlib search or a check that a notion can be
expressed, may run alongside. Statements are specified from accepted source
units only.

## 0. Authority, scope and permissions

- Record the edition and the PDF's path, SHA-256 and page count in the source
  manifest.
- Number PDF pages from 1. Keep printed page labels as strings, or null where a
  page has none, and build a printed-page map: the offset between the two often
  changes between front matter, chapters and back matter.
- Compare any other source (the author's LaTeX, another edition or printing)
  with the chosen PDF before using it, and record the differences. Never merge
  them silently.
- Declare the region and its categories (project rule 3), and list the context
  it is known to need: standing assumptions, notation, appendices.
- Check the provider rule (project rule 2) against the extraction route. A
  vision model transcribing pages receives page images; local OCR or text
  extraction sends nothing. If page images are sent, the rule names them: a
  rule allowing statement-level passages does not cover them. Raw extraction
  output, caches, logs and search indexes follow the rules of the converted
  text.

## 1. Pilot the extraction

Take 5 to 10 representative pages: dense formulas, footnotes, tables or
diagrams, and a statement running across a page break. Try each permitted
route (matching source LaTeX, the PDF's text layer and glyph positions, local
OCR, a vision model) and compare the output with the page images. The text
layer of a mathematical PDF often loses subscripts, superscripts and symbols,
but the pilot decides for the book at hand; a hybrid route is common. Choose a
route for each type of page, record the method, tool versions, and model and
effort where used, note how much repair the output needed, and set the batch
size from it.

## 2. Transcribe in chunks

Faithful means:

- the wording, symbols, numbering, cross-references, meaningful emphasis,
  footnotes, and the start and end of every statement and proof are kept;
- reflowing lines, normalizing typography, and dropping running headers and
  footers are allowed and recorded in the manifest;
- a diagram, table or caption that carries meaning is transcribed, or replaced
  by a precise locator and a checked description;
- unreadable content is marked as unreadable, never guessed;
- the mathematics is never corrected. Machine transcribers silently "fix"
  typos (an index added to a subscript, one relation symbol read as another). The brief
  says to reproduce the page as printed and to list suspicions separately.

Give each page and block a stable anchor, and make each chunk a unit that can
be redone alone. Chapter files are views assembled from chunks, not the unit
of review. Reviewed chunks are authoritative: a regeneration never overwrites
them with older extraction output.

Inventory the region's targets while transcribing, with the IDs, kinds, parts
and page spans of the skill's inventory section.

Mechanical checks catch most silent changes cheaply: a glyph diff (letters,
digits, Greek, accents and relation symbols added or missing) between the chunk
and the PDF's text layer, and a word diff on prose. They support the
comparison below and do not replace it.

## 3. Compare and repair

A reviewer who did not transcribe the chunk compares it with the page images:
prose and formulas, hypotheses, indices, quantifiers, signs, references, and
text continuing across pages and chunks. The ledger entry names the source
pages, the transcript revision or hash checked, the transcriber, the reviewer,
what was compared, what was found, and how it was resolved.

- A later edit reopens the chunk's acceptance, and the neighbouring chunk's
  when a continuation changed. A change to a shared transformation (an
  extraction script, a normalization rule) reopens every chunk it touched.
- Agreement between agents does not settle an illegible symbol: the page
  decides, or the unit stays open.
- A reviewer who may not receive page images under the provider rule cannot
  record an image comparison. A permitted reviewer, local if need be, does it,
  and the ledger says who saw what.
- Keep these claims apart: structural checks passed, source compared,
  mathematically reviewed, Lean verified. Compilation, glyph accounting,
  statement counts and model consensus support the comparison; they do not
  establish fidelity.

| Problem | Handling |
| --- | --- |
| Transcription defect | Fix it to match the page; review the unit again |
| Unclear what is printed | The unit stays pending and blocks the targets that depend on it |
| Suspected printed error | Keep it as printed; open an errata entry saying whether the statement or only the proof is at fault |
| Adopted correction | Never in the transcript: a `variant: corrected` formalization citing the entry |

## 4. Link each target to its context

For each target, record links to its definitions, its standing assumptions
(where each applies and where it is overridden), the equations and results it
cites, and its errata entries; the catalog record's optional `context` list
holds the IDs. Searching for "throughout" or reading a window of preceding
text finds candidates; it does not show that nothing is missing. Context found
here goes back through steps 2 and 3. A target with unresolved context is not
ready.

## 5. Release the region

Four logical records suffice. They can share files, and an existing
extraction or review ledger can serve.

| Record | Contents |
| --- | --- |
| Source manifest | Edition; PDF path, hash and page count; page conventions and printed-page map; region and exclusions; permitted processing; extraction settings; accepted revision |
| Anchored transcript | Faithful text of the region and its context; page and block anchors; item, statement and proof boundaries; uncertainty markers; recorded layout changes |
| Review ledger | For each unit: source locator, revision checked, transcriber, reviewer, result, discrepancies and their resolution, linked errata entries |
| Target and context index | The catalog's IDs, kinds, parts and page spans, with `context` links, enumeration status (`extracted` or `source_checked`) and readiness |

Acceptance gate for the region:

- [ ] The edition and PDF hash are recorded; every included unit has a PDF page
  and a printed page as separate fields.
- [ ] Coverage matches the declared region; blank, excluded, replaced and
  pending units each have a stated disposition.
- [ ] Every accepted unit has an independent comparison of its current
  revision.
- [ ] The targets and their parts have been checked against the source,
  including across page and chunk breaks.
- [ ] Each target's statement and inherited context are present or linked to
  accepted units; missing context blocks that target.
- [ ] No open question about what is printed affects a target marked ready;
  mathematical doubts stay visible in errata entries.
- [ ] IDs are unique, in-region references resolve, page spans are valid, and
  no content is unexplainedly missing or duplicated.
- [ ] The handoff states the region, accepted revision, exclusions and blocked
  targets; its counts describe source readiness, not Lean coverage.

A clearly transcribed but doubtful statement can be accepted as source with
the doubt attached; that does not approve it as a statement to prove. A
suspected error outside the region does not block the region. Source readiness
is the evidence that statement specification and review use; it does not
replace them.

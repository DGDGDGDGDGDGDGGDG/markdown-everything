# Next work

Last reviewed: 19 December 2026 (after the review fixes for PRs 8 to 10 and one score of main on sets 3 to 5), against `status.md`.

This file lists open work and its state. `status.md` is the record of what was done and verified; this file is the forward-looking list. Whenever a change finishes, adds, narrows or blocks an item here, update the item in the same change and record "ROADMAP reviewed" in `status.md`. Delete an item once it is done and verified, and say where in `status.md`. Do not leave finished work listed as open, and do not list ideas as planned unless someone intends to do them.

State words: **open** (not started), **partial** (some done, remainder listed), **blocked** (waiting on something named), **deferred** (deliberately postponed).

## Processing order: a VLM is the last resort

1. Extract native text, tables, metadata and document structure using local code.
2. Reuse explicit review decisions for matching repeated content; repetition alone does not justify exclusion.
3. Run local OCR where text is trapped in images. Avoid OCR over text already reliably extracted.
4. Keep unresolved visual meaning in the review queue. Optional local VLM review (--vlm, off by default) sends picture-only flags as crops with context and other flags as whole pages. `--vlm-pages` and `--ocr-pages` let a person pick whole pages by hand.

Do not make a model a default conversion step. OCR confidence measures text recognition, not whether chart relationships, formulas or diagram meaning were preserved; it must not automatically clear those flags, and neither does a model answer. Review results are cached against the rendered inputs, extracted context, model, settings and instructions.

## PDF accuracy (current focus)

Third set (other authors, a report and scans; scored once, 18 December 2026): 87/140 (62%), well below the two course sets. It exposed row-less tables, rotated scanned tables, run-together chart labels and heavy formula blocks. Since then, on constructed pages only (no new held-out score): ruled tables with multi-line cells (the ResNet shape), turned scans written as tables, fractions in exponents, inline fractions as plain `1/2`, ampersands in table cells and upside-down scans (turned only when the half turn reads clearly better) are read or written. On constructed pages only, quarter-turned and slightly tilted scans of plain tables are now straightened and written as tables, and real table rows are kept when a formula page is rebuilt from its own text. Still open: the real ResNet table (a ruled grid that the grid check rejects over a raised power in a cell; not reproduced on a constructed page; ruled grids whose words differ a little are now kept, which may or may not cover it), run-together chart labels (vertical bar charts and charted pictures are now listed by kind on constructed pages only; line, pie, scatter, horizontal and stacked charts are not), heavy formula blocks, OCR noise, upside-down scans the engine reads line by line (put in order since PR 14 on constructed pages; its flip check skips short prose pages, and no real scan has been measured), and tables with brackets drawn around cells. Scanned tables among other text, and dense sideways tables under spanning headings, now keep one row per printed line (constructed pages, plus one already-seen census page with no score measured); open there: column headings are not placed over their columns, sparse values can land in a neighbouring column, and OCR still misreads or misses characters. See `status.md`.

The held-out real-page scorer (`tests/heldout_score.py`, pages kept in ignored `tmp/heldout/`) is the measure. Latest: first set 184/222 (83%), second set 250/271 (92%; formula 125/141, table 32/34). Both sets are now tuned: the first was used while tuning, and the second set's fixes (flat `F1` subscript, false-table tutorial title, partial shaded table grid) were made after seeing it, so its 92% overstates accuracy. Its one untouched score, before those fixes, was 241/271 (89%), every miss on a flagged page. The honest figure stays near 85 to 89%. No untouched held-out set remains; a fresh one is needed before the next accuracy claim. Use the sets at milestones only; do not tune rules against them.

Since then (19 December 2026): sets 4 and 5 were added and each scored once untouched, set 4 at 397/560 (71%) and set 5 at 252/414 (61%). Both have now been seen. Latest score of main (PRs 8 to 10 together, commit c3081ed), which is not blind: set 3 110/140 (79%), set 4 447/560 (80%), set 5 318/414 (77%), 875/1114 (79%) together. All three sets have been seen and used for fixes, set 5 also by PR 8, so this is not an estimate for new documents. A fresh set is needed before the next accuracy claim. Weakest classes in that run: set 5 chart labels (2/19), and set 4 formulas (30/62) and fractions (1/7).

- **partial** Misses seen on the second set. Fixed (see the second-set fixes and partial shaded table grids entries in `status.md`): flat `F1` subscript where the digit overlaps an italic base, and the tutorial title block read as a false table. Still open: a slide label/value table written as separate lines; slide text split across lines; a wrapped table cell splitting its header row (the one slide checked turned out to be the partial-grid case, now fixed; kept open for wider testing, no other example known). The two remaining second-set table misses were typos in the expected facts, not converter errors.
- **partial** Formulas and fractions. Strict fraction listing and ligature/subscript repairs are in. `∅` (a slash printed over a zero) and short letter-only subscripts (`R<sub>X</sub>`) are now repaired. Big sum/product signs in TeX pages are repaired and false tables around them are rebuilt. Words over words beside a relation sign, one level of nesting, fractions alone in a table cell, sums, products and limits with limits below and above the sign, a square root, an accented letter, a script inside a script and a sum with limits inside a fraction's top or bottom are now listed, and a power and a subscript on one base are written together. All of this is checked on constructed pages and LaTeX probes only, not yet on a held-out set. Still open: long expressions and the base that a fraction in an exponent belongs to (the fraction itself is now listed), deeper nesting, a root in a fraction's top (only the bottom was built and checked), sums with both limits inside a fraction side, word fractions with no relation sign beside them or with characters outside the allowed set (`#`), scans, and picture or font-character bars; `∅` built any other way than slash over zero; inline sums whose limits sit to the right and are split onto separate lines; big brackets (`(cid:18)`), which are still dropped from rebuilt page text (the sum listing keeps them); a column-sum check that can reject a real fraction when another equation's digits sit just above it.
- **partial** Garbled page bodies from the first text extractor. Added: a per-page comparison of the two readers (`cross_check.py`) that also acts on `(cid:` codes, run-together words and lost signs without the six-row trigger; tested on constructed readings only, not measured on any held-out set. Open: choosing per region instead of per page, and the case where each reading is better somewhere (flagged only). Done: pages with six or more false pipe rows plus formula signs or `(cid:`, and no independent table, are rebuilt from the layout library's text (first reading saved as `page-N-first-reading.md`). Still open: garbling that does not reach that trigger, a genuine borderless table on a rebuilt page (its rows are kept beside the rebuilt text when regular and every word is on the page, including two-column and ragged tables whose words stand side by side in the page text; rows found only in position-sorted text need a short column, so two prose columns or a split formula are dropped; other tables are still plain lines), and equations whose pieces the text extractor scatters.
- **partial** Widen the held-out set beyond one author and one course set. A third set (11 English pages: papers, a government report, scans) was scored once: 87/140 (62%; 65% without my own fact faults), table 3/12, formula 10/20, so accuracy on other material is well below the course-page figures. Still open: non-English pages, more tables and scans, and facts written by someone who has not seen the converter. Set 3 is no longer blind for fixes aimed at its misses.
- **open** Complex reading order, malformed Arabic native font maps, handwriting and arbitrary formulas (known limits from the adversarial repairs).

## VLM review: next steps

- **open** Cloud provider and command-line model tool integration: implement vlm.Provider for them; tasks and the result structure stay the same. Decide privacy and consent rules before sending documents off the computer.
- **open** Measure accuracy on a larger, permission-cleared set with known answers for charts, diagrams and formulas. So far only informal live testing exists (qwen3.5:4b: useful but error-prone; relationship direction, cardinality and branch labels were the most common errors). Try larger local models where GPU memory allows, and compare crop versus whole-page review.
- **open** Use the rendered layout to send crops for diagram and table flags, not only embedded pictures.
- **open** Map Word and spreadsheet check-list flags to rendered pages, so whole-document flags do not send every page.

Measure deterministic/OCR runtime separately from VLM calls, reviewed image area, input tokens, latency and cost. Establish a strict-review baseline before claiming a saving. Keep an explicit full-review path for accuracy-critical documents.

## Validate before making performance claims

- **partial** Real Word and PowerPoint coverage. The own readers were checked on a few real Word files and about a dozen decks; expand beyond the recorded samples in [status.md](status.md).
- **blocked** Downstream integration. Preserve the two existing named page checks. The consuming project's `pages.json` integration is still pending; do not claim it complete, and notify it only after fixes and retests are verified.
- **open** Build a permission-cleared evaluation set with logos, watermarks, warnings, repeated legends, scans, vector branding and changed logos. Measure candidate recall and incorrect candidates separately. Explicit approval remains necessary.
- **open** Measure review pages, distinct previews, processing time and actual token use against a strict baseline. Image counts alone do not establish token savings.
- **blocked** Check installation and conversion on clean standard Python environments. The CI workflow is published but switched off (AUTOMATED_TESTS_ENABLED is false) until the account allowance and zero-paid-spend limit are verified. Existing Windows dependencies do not establish clean-machine or cross-platform support.

## Extraction and reliability

- **open** Check the built-in .doc, .ppt and .xls readers (used without LibreOffice) on files saved by Microsoft Office; so far only LibreOffice-written files have been tested.
- **partial** Code indentation. Font-relative indentation for monospaced PDF text is done; screenshot code and ambiguous grids remain unsupported.
- **open** Improve diagram OCR reading order and broaden mixed-layout coverage beyond the repaired highlighted-prose case.
- **partial** Spreadsheet reading. The own reader is in and compared with the earlier one on five workbooks; independent review on more real workbooks is still open. A non-UTF-8 CSV without a byte-order mark is still read as Windows-1252 without a warning unless it holds null characters; detect or flag it.
- **open** Move implementation modules under the package after compatibility checks for installed scripts and the consuming application. Keep a stable conversion API separate from command parsing.
- **blocked** Automated checks on supported Python versions and platforms (same CI blocker as above).
- **open** Strict Open XML presentations are refused; Word comments are listed but not anchored; nested Word tables are flattened (and flagged).

## Standalone Windows program

- **partial:** `packaging/build.ps1` builds a one-file program that passes its sample checks on the development computer. Remaining: run the workflow on a hosted runner, try it on a freshly installed PC, check the bundled licence texts before any release (PyMuPDF is no longer bundled), and include old .doc/.xls reading once it no longer needs LibreOffice. `packaging/smoke_test.py` still makes its sample PDFs with PyMuPDF, which `build.ps1` installs only after the program is built.

## Future hosting considerations

Hosting is deferred. Keep local conversion usable without a server or account. A hosted interface should call the same conversion functions rather than duplicate extraction logic.

`web/` is a static browser test page for Word, PowerPoint, Excel and CSV only (PDF stays out: the PDF libraries and the OCR engine have not been tried in the browser). It is a nice-to-have, not a hosting commitment; do not extend it unless asked.

Before accepting uploads, define privacy, authentication, retention and deletion. Run parsing, OCR and LibreOffice in isolated workers with per-job temporary directories, resource limits, file-size/page limits and timeouts. Avoid exposing local paths or mixing results between jobs. Measure dependency size and worker capacity before choosing a platform; native dependencies and LibreOffice may suit container workers better than short-lived request handlers.

Scope review decisions to the uploaded document and record them with its output. Do not carry logo approvals across unrelated users or documents automatically. Add queues and progress reporting when a hosted workflow is actually built.

## Portfolio presentation

Describe implemented behavior and measured results separately. The current deliverable is an installable local Python CLI with structured extraction, review flags and explicit approval of repeated margin-image exclusions, plus optional local VLM review and Markdown merging. It is not a hosted service or an automatic semantic logo classifier. Do not claim quantified accuracy or token reductions until evaluation supports them; the held-out score above is the only independent figure and is a small, single-author measurement.

# Next work

Last reviewed: 23 December 2026, against `status.md`.

This file lists open work and its state. `status.md` is the record of what was done and verified; this file is the forward-looking list. Whenever a change finishes, adds, narrows or blocks an item here, update the item in the same change and record "ROADMAP reviewed" in `status.md`. Delete an item once it is done and verified, and say where in `status.md`. Do not leave finished work listed as open, and do not list ideas as planned unless someone intends to do them.

State words: **open** (not started), **partial** (some done, remainder listed), **blocked** (waiting on something named), **deferred** (deliberately postponed).

## Processing order: a VLM is the last resort

1. Extract native text, tables, metadata and document structure using local code.
2. Reuse explicit review decisions for matching repeated content; repetition alone does not justify exclusion.
3. Run local OCR where text is trapped in images. Avoid OCR over text already reliably extracted.
4. Keep unresolved visual meaning in the review queue. Optional local VLM review (--vlm, off by default) sends picture-only flags as crops with context and other flags as whole pages. `--vlm-pages` and `--ocr-pages` let a person pick whole pages by hand.

Do not make a model a default conversion step. OCR confidence measures text recognition, not whether chart relationships, formulas or diagram meaning were preserved; it must not automatically clear those flags, and neither does a model answer. Review results are cached against the rendered inputs, extracted context, model, settings and instructions.

## Done so far (see `status.md` for detail)

- PRs 1 to 14 on this repository: column and reading order, joined hyphenated words; scan clean-up before OCR; OCR as an optional extra (`pip install ".[ocr]"`) with RapidOCR 3.10 and PP-OCRv6 small models; sharper scanned tables with few rules and one row per printed line; formula layouts (roots in fraction tops, cube roots, wide-limit sums, brace rows, equation numbers); thin-picture rules, wide hats, drawn underscores and table exponents; ruled tables with written less-than signs; text inside drawn figures, rebuilt label by label or read by OCR; review fixes (PR 12) and the figure-panel and turned-reading fixes in this round.
- The converter's own PDF reading layer replaced PyMuPDF (no AGPL code left in the runtime); the standalone Windows program; old .doc, .ppt and .xls read without LibreOffice.

## PDF accuracy (current focus)

The held-out real-page scorer (`tests/heldout_score.py`, pages kept in ignored `tmp/`) is the measure. Score of main with PRs 12 to 23 together, OCR extra installed, one run per set (19 December 2026); the born-digital headline after PRs 25 to 28 is below the table:

| Set | Facts found | Notes |
| --- | --- | --- |
| 1 | 184/222 (83%) | course pages; tuned; older run |
| 2 | 250/271 (92%) | course pages; tuned; older run (untouched score before tuning was 89%) |
| 3 | 111/140 (79%) | papers, a report, scans; tuned; OCR installed (OCR off 87/140, 19 Dec) |
| 4 | 464/560 (83%) | slides, papers, forms; tuned; OCR installed (OCR off 483/560, 19 Dec) |
| 5 | 331/414 (80%) | tuned; OCR installed (OCR off 212/414, 19 Dec) |
| 6 | 381/612 (62%), OCR off, 19 Dec | scored once at 345/612 (PR 28 era), now a development set; born-digital pages 320/371 (86%); scans unread without OCR |

Sets 3, 4 and 5 together: 906/1114 (81%; set 3 111/140, set 4 464/560, set 5 331/414), no miss on an unflagged page. Every scored set has been used for fixes, so none of these figures is an estimate for new documents. The figures for sets 1 and 2 are from earlier code. Without the OCR extra scans and pictures stay unread (the 83 missed table facts quoted for PR 13 were measured that way); with it, the three sets miss 0, 18 and 7 table facts.

Formula and fraction quick set (formulas are the weakest class): `tmp/heldout-eq/dev` (sets 3 to 5 formula and fraction pages, 102 facts, tuned) and `tmp/heldout-eq/fresh` (7 new arXiv pages, 102 facts, frozen, never tune). Each runs in under a minute with OCR off: `python tests/heldout_score.py tmp/heldout-eq/dev "eq-dev"`. On main, OCR off: dev 74/102 (formula 68/94, fraction 6/8), fresh 52/102 (formula 45/85, fraction 7/17). Fresh is the honest formula figure; the target is to raise it without tuning on it.

Current unseen figures, OCR off, 23 December 2026: two new sets of born-digital English pages from the same evening, each scored once before any fix from it, gave 245/268 (91%) and 230/266 (86%), together 475/534 (89%). Both count phrases and table rows, not the order of the whole page; reading order has its own measure (`tests/reading_order_score.py`), first run 2811/2956 snippet pairs (95.1%) on 29 pages. The first of the two sets is now a development set (255/268 after its fixes); the second still scores 230/266. The 99% quoted below for set 13 is an older set on easier pages and is not the current figure. A third new set (27 pages: slides, lab sheets and textbook pages; 226 facts) scored once on 24 December 2026 gave 197/226 (87%), or 197/213 (92%) without words that exist only inside pictures, with all 144 running-text facts found. It is now a development set (205/226 after Wingdings arrows, Latin Modern math signs without a character map, and raised ion signs and bracketed steps were fixed).

A further new set (34 pages from 28 public born-digital English documents: papers, government reports, course and lab sheets, an annual report, slides; 270 facts written from page pictures) scored once, OCR off, gave 249/270 (92%), or 249/262 (95%) without words that exist only inside pictures. After two fixes (spaces lost between words on a chart page with sideways axis labels, and the tick of one symbol font) it gives 254/270, and is now a development set. What is left outside pictures is eight one-off layout misses.

Figures of 22 December 2026, OCR off (all sets once): set 3 88/140, set 4 490/560, set 5 215/414, set 6 411/612, set 7 570/607, set 8 784/841, set 9 537/559, set 10 815/867, set 11 455/486, set 12 463/513, eq-dev 95/102 (all development sets), eq-fresh 73/102 (frozen, never tuned). The newest unseen figure then was set 12 before fixes: 433/513 (84%), or 433/472 (92%) without chart labels that exist only inside pictures. Set 13 (25 new pages, scored once) then gave 472/477 (99%). It checks phrases and table rows, not the order of the whole page. Its misses are one-off faults: a table whose single-row labels sit half a line low is not read as a table, a two-column budget page puts a line of the right column inside a wrapped row of the left, a rotated chart axis label is mixed into the text, and a small-capitals running head came out in odd letter case (fixed 23 December 2026). Set 13 is now seen. Scans and picture-only text stay unread without OCR. The figures below are older.

Current figures, OCR off, 20 December 2026 (main after the PR 56 review fixes, OCR package not installed, all sets scored once): set 3 88/140, set 4 490/560, set 5 215/414, set 6 403/612, set 7 569/607, set 8 780/841, set 9 537/559 (all development sets), eq-dev 95/102, eq-fresh 73/102 (frozen, never tuned). Figures for sets 3 to 8 given in earlier notes as 120, 508, 353, 516, 585, 809 were measured with OCR installed and are withdrawn. The born-digital headline below was not re-measured in this change.

Current figures, OCR off, 19 December 2026 (main after PR 37 plus the table-quality change): sets 3 to 5 87/140, 483/560, 212/414; born-digital headline 712/754 (94.4%, tuned sets); set 6 381/612 overall and 320/371 on its born-digital pages (a development set). The table-quality change did not move sets 3 to 5 and raised set 6 by one fact (380 to 381); what it changes is table output the score does not see, counted by `python tests/table_quality.py <set folder>` (report only): on set 6 words cut over two cells 3 to 0, merged cells 7 to 5, sparse rows 16 to 11; sets 3 to 5 unchanged (sparse rows 28, merged cells 5, empty rows 4, mostly one set 4 report with long tables). Open: a first body row read as part of the heading on one set 6 table (translation scores), a header band whose spanning label covers only some of its columns, sparse rows on set 4 slide and budget tables.

Born-digital headline (scans excluded, 754 facts on sets 3 to 5): main after PR 27 scores 690/754 (91.5%) with OCR off; the commit before PR 27 (658be82) scored 669/754 (88.7%) with OCR off and 684/754 (90.7%) with the OCR extra installed. PR 25 joined more line-end hyphen breaks, PR 26 read drawn letters and bar values in figures, PR 27 read displayed equations as whole lines (PR 30 and its follow-up made it write nothing when unsure; figures labelled by OCR installed or not in status.md), and PR 28 made the scorer count a hyphen fact as found when the word was joined (a metric change, not a converter gain; now stricter, see status.md). The table above is older and was measured with OCR installed; it is not updated.

Weakest classes in the latest run: formulas and fractions (set 4 formula 30/62, fraction 1/7; set 5 formula 4/12; set 3 formula 14/20), set 5 forms (11/21) and charts (14/19), and prose text on scans (set 3 text 65/86, set 5 text 190/243).

## Next steps, ranked

Focus is born-digital pages (a text layer or vector drawing in the file); scan and OCR items are listed last.

0. **partial** Table layout and headings (`tests/layout_score.py`). On 16 unseen pages, 24 December: 67% of table rows kept whole, 69% of cells kept in column, 67% of headings marked (see status.md). Tables between horizontal rules were improved after that (unseen table pages: 42% to 69% of rows kept whole; see status.md). Open: tables with almost no rules, shaded financial statements, rotated tables, merged header rows, unnumbered and run-in headings.
1. **partial** Reading order on born-digital pages. Done: two-column pages with a table, a figure or a centred page number are read column by column (gutter pairs read across: over 100 down to 3 on 14 pages of sets 3 to 5). Pages whose two columns do not stand level line by line, or hold a table or figure inside one column, are now read column by column too. Open: figure or table labels that cross the gutter, side notes beside body text, margin headings on pages whose wide tables reach into the margin, footnotes mixed into columns, columns on slides and undated name grids read row by row. Measured by `tests/reading_order_score.py` (23 December: 99.3% of snippet pairs in order on 29 pages after two rounds of fixes, 95.1% before).
2. **done** (PR 19, see status.md, 19 December 2026 text-layer repair) Text-layer quality checks: garbled or wrong-encoding layers (private-use glyphs, `(cid:N)` codes, mojibake) routed to a second reader or to OCR; ligatures, small caps and accented letters without a Unicode map.
3. **open** Per-block consensus between the three text readers (pdfplumber, pdfminer, pypdfium2) instead of one reading per page; word and line merging.
4. **partial** Vector-graphics analysis for tables, rules and chart axes so structure is found without OCR. Done: word tables between rules, spanning and multi-line headings, row groups, merged grid headings, chart values from ticks and shapes. Done since: vertical rules with one horizontal rule, shaded rows only, leader dots, no rules, and tables that leave out their outer rules. Open: a row label centred over several rows, footnote rows of a table kept apart, charts without tick marks.
5. **partial** Chart and figure panels. Done: bar, stacked, line and scatter values read from vector shapes and tick marks (`vector_chart.py`);  side-by-side panels are split, labels go to the nearest panel, same-size neighbours are not glued (checked on one real set 4 page and constructed pages); letters drawn as paths (square roots, delta) and value labels far from their category names are put back, hyphen-wrapped and cut OCR labels are repaired. Open: pie charts, log scales, diverging bars and charts without tick marks are not read for values, panels without a drawn cluster of real weight (under 12 objects) are not split, stacked panels were not tried on a real page, and outlined figures cost one OCR pass plus turned passes when sideways text is suspected.
6. **partial** Formulas and fractions: the Higgs, LIGO and LoRA pages, batch-norm hats, fonts without Unicode maps (`(cid:N)` codes), long expressions, fractions in exponents, deeper nesting, big brackets, and fractions that are words or in scans.
7. **partial** Weak-scan OCR (scans are not the current focus). Done (PR 16): a scan read weakly by the small model is read again with the medium model when its files are present; the medium model is opt-in (`MARKDOWN_OCR_MEDIUM=1` downloads it, `0` turns it off). Left: low-contrast, tilted or noisy scans, a lighter gate for the medium model, escalation in image-region OCR, deskew.
8. **open** Degraded scans: upside-down or mixed-orientation scans read line by line, OCR noise, column headings not placed over their columns, sparse values landing in a neighbouring column.
9. **open** State and column lists, forms and key-value pages (set 5 form 11/21); a slide label/value table written as separate lines; a wrapped table cell splitting its header row; tables with brackets drawn around cells.
10. **open** A further unseen set, built and frozen before anything is tuned and scored once, after the next batch of fixes (sets up to 11 are now development sets). Include non-English pages only when English work is done, and facts written by someone who has not seen the converter.
11. **open** Release and licence checks: dependency licences of the wheel and standalone program (no AGPL now), bundled licence texts, a run of the release workflow on a hosted runner, a fresh-PC test, code signing, then a release.
12. **open** Public repository housekeeping: delete merged work branches, keep PR bodies free of personal names and hidden attribution comments, keep CI on a free allowance, keep commits on the no-reply author.
13. **open** Complex reading order, malformed Arabic native font maps, handwriting and arbitrary formulas (known limits from the adversarial repairs); right-to-left text comes out split into lines.

Older detail that stays open (second-set misses, garbled page bodies from the first extractor, choosing per region instead of per page, widening beyond one author) is recorded in `status.md`. Use the sets at milestones only; do not tune rules against them.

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

Describe implemented behavior and measured results separately. The current deliverable is an installable local Python CLI with structured extraction, review flags and explicit approval of repeated margin-image exclusions, plus optional local VLM review and Markdown merging. It is not a hosted service or an automatic semantic logo classifier. Do not claim quantified accuracy or token reductions until evaluation supports them; the held-out scores above are all from sets that were used for fixes, so none is an independent estimate; set 6 is the frozen unscored set, and any measurement is small and single-author.

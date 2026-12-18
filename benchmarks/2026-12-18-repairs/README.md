# Adversarial findings: repairs and verification

This follows the [102-scenario campaign](../2026-12-18-adversarial/README.md). The first priority was content that disappeared without a warning. These changes preserve source content, provide usable native/OCR extraction where verified, and make uncertain or rejected cases explicit. They do not establish general document accuracy.

## Changes

| Finding | Result |
| --- | --- |
| PDF embedded attachments omitted without flags | First-page saved extras list attachment names and metadata, with an unread-content warning. Payloads are not opened or extracted. Flagged-page reading preserves this information. |
| Workbook print headers/footers omitted | Odd/even/first-page headers and footers are retained with their Excel source codes. A warning states that fields and print layout were not reconstructed. |
| Hidden PDF layers mixed into the visible body | The original document's visible native text is used; split-page layout alternatives that lose optional-layer state are not used on these pages. |
| Non-painted/off-page PDF text presented as visible | Exact render-mode-3 and wholly off-page source text is separated into labelled saved extras. Searchable scan-layer content is retained there. Visible duplicates at the same origin and white text on dark backgrounds remain available. White text keeps a visibility warning. |
| PDF attachments, annotations and forms lost during flagged reading | They remain in the existing saved-content block. Checkbox state now includes `[x]` / `[ ]` and checked/unchecked labels. Field names are still source names, not inferred nearby labels. |
| Damaged PDF falsely reported as successfully converted | Structurally repaired/damaged inputs are refused, with a concise error. Password/empty/non-PDF failures no longer need a Python traceback. |
| Reversed Arabic, sideways tables and vertical Japanese | RTL uses native logical character order; dominant quarter-turn text/vector pages are normalized, preserving marginal text separately. Explicit vertical CJK runs join down columns from right to left. Native font-map errors and complex reading order remain limits. |
| Correct native table rows missing from Markdown | Validated native grids supplement missing Markdown rows, retaining warnings. The ResNet example now preserves `34 layers | 28.54 | 25.03`. The sampled sideways Census numeric row is coherent; its multilevel headers remain unresolved. |
| Quoted/escaped percent changes display semantics | Uncertain percent, spacing/fill, multi-percent, conditional and multi-section formats retain the stored number plus source format and a display-not-reconstructed warning. This deliberately avoids pretending to implement Excel's complete display engine. |
| CSV CR and active Markdown/HTML | CR/CRLF are normalized and literal cell/CSV text is escaped. Malformed quoted records retain useful recovery with a parsing warning. |
| Merge changes literal code/escaped links | Indented code, raw HTML code/comment blocks, fences and escaped link-like text remain literal. Real links in nested lists still rebase. The scanner remains conservative rather than a complete Markdown parser. |
| Malformed page/review metadata crashes | Root/record types and required fields are validated; malformed output fails with a concise actionable message and nonzero status before model review. |
| Windows-1252 fallback corrupts characters | Deterministic BOM/UTF-8 decoding is used first; a Windows-1252 fallback is visibly identified as a guess. HTML encoding declarations are honored when usable. |
| HTML MathML loses fractions | A small explicit Presentation MathML subset preserves fractions, roots, powers, subscripts and fences as LaTeX. Unknown elements/attributes, glyph children and malformed trees remain as labelled XML with a warning. Explicitly hidden HTML text is separate from the visible body. |
| Standalone pictures omit text or are rejected | PNG/JPEG/GIF/TIFF/BMP/WebP now reach local OCR with saved PNG review references. Multi-frame files keep frame order up to an explicitly reported 100-frame limit. Empty/failed OCR remains flagged. Textual image metadata is retained. |
| Invalid containers/legacy `.ppt` accepted as plain text | Invalid EPUB containers and legacy PowerPoint are rejected explicitly; `.ppt` users are directed to save `.pptx`. This is not a new binary `.ppt` reader. |

Relevant source: `pdf_pipeline.py`, `structure.py`, `sheets.py`, `xlsx_reader.py`, `convert.py`, `merge.py`, `conversion_metadata.py` and `pages.py`. No new runtime dependency was added.

## Concurrent changes and integration

The normal push of the initial repair commit was rejected because remote main had advanced with PDF fraction/layout repairs and explicit `--ocr-pages` / `--vlm-pages` selection. The local repair was replayed on that newer history, preserving both sets of behavior without a force push. The earlier installed build and evidence below remain a separate verified stage; final combined-source verification and a separately backed-up deployment are recorded at the end.

The integration retains strict metadata/page validation together with comma/range/`all` selection, concise errors together with requested-OCR arguments, and the silent-loss safeguards together with new fraction/table helpers. Hidden/nonvisible-content pages bypass helpers that could reintroduce excluded text. Explicit whole-page OCR is tracked by actual execution, so a selected vertical-text page still reaches OCR even when automatic OCR was intentionally skipped.

## Verification (initial repair stage)

- **23/23 source regression scripts passed**, including four new suites: PDF (14 tests), sheets (4), literal/metadata surfaces (2 tests with multiple cases), and fallback/images (11). The existing XLSX suite passed 111 checks; one raw Markdown expectation was updated for intentional literal underscore escaping. The source aggregate skipped only the optional wheel-content check, which was run separately below.
- **Seven core PDF suites passed again on final code**: bug, structure, false-table, logo, superscript, indentation and refactor.
- **Four wheel/package checks passed**, including byte comparison of every packaged root module to current source. Existing local build tools were reused; nothing was downloaded. An initial restricted wheel read hit a file permission error; the same tests passed when given access. This was not a converter-test failure.
- **Five installed-command tests passed outside the checkout**, covering console/module entry points, import provenance, PDF, CSV, Office, page reading, review listing and merging. **All four new repair suites also passed against installed modules** (31 test methods in total), using scratch copies of the tests so checkout imports could not mask installed code.
- **92 fresh conversion scenarios** were replayed: 23 ordinary PDFs, 44 Office/legacy/scale/EPUB cases, and 25 fallback/image/archive cases. There were 78 output completions and 14 expected input rejections, with no timeouts. Output completion is not a correctness score. The 492-page scale test was not repeated; its earlier bounded outcome remains a performance limit requiring separate work.
- **Eight merge probes preserved every tested literal**, and **eight malformed-metadata probes rejected inputs without tracebacks**.
- **All six standalone raster formats made actual OCR calls**, recovering every independently generated image sentinel and retaining review flags. The initial Office picture cases made two actual OCR calls. Expanded legacy replay did not instrument fresh OCR; its older measured replay and source-path inspection are recorded separately rather than inventing fresh counts.

The original **75 mixed PDF assertions were not changed**: **64 passed, 11 failed**, versus 49 passed before repairs; 15 improved and no formerly passing assertion regressed. This is a development comparison on selected pages, not an 85% document-accuracy claim. Three remaining assertions demand that nonvisible strings disappear from *all* Markdown; the implementation deliberately preserves them in clearly labelled saved extras. White text is retained because it can be visible. The other remaining failures concern two-column order, native Arabic font mapping/order, a display-math phrase and handwriting.

Legacy RTF/DOC/ODT/XLS, valid EPUB, 20,000/20,001/100,000-cell workbooks and the extreme sparse last-cell case retained the specified content and expected truncation/review warnings. Initial Office token checks expecting raw markup or a reconstructed custom-format display are assessed semantically: escaped literals and explicitly unreconstructed source formats are intended changes. BOMless UTF-16BE and ListObject-name omissions remain documented limits. Fresh conversion copies were used throughout; original documents were not rewritten. Tests use known-answer fixtures and selected visual checks, not a whole-document audit of every downloaded source.

## Remaining limits

The two-column paper's layout alternative reads the sampled columns substantially better and satisfies the two ordering assertions, but omits the margin stamp and changes word boundaries/headings. It remains a saved alternative; automatically replacing the body would exchange one known error for others. RTL logical-order preservation cannot repair missing/incorrect native font mappings. Arbitrary PDF fractions, handwriting, complex table headers, mixed-direction layouts and diagram relationships still need visual review or optional model assistance. No live VLM was rerun for these deterministic repairs; the 20 fake-service provider checks passed, and the prior model reliability limitations still apply.

Custom Excel display is still approximate outside the explicitly retained uncertain formats. Print-field codes and external HTML CSS are not interpreted. The browser adapter/build checks passed, but there was no new interactive browser/device matrix. The image cap is visible; it is not a claim to process arbitrarily long animations. No general extraction-completeness guarantee is made.

## Deployment and evidence

The tested wheel was deployed to the standalone scripts and installed package. **38 files were hash-verified; 21 changed.** Previous bytes and a manifest are backed up at `<INSTALL_DIR>/backups/adversarial-repairs-20261218-100431/`. Dependencies, launchers and shared model-server state were not changed. Both installed script copies match the tested source.

Local raw evidence (not published):

- `tmp/checks-zrre3etn/` and `tmp/adversarial-repair-regressions.log` — aggregate regression results.
- `tmp/pdf-repaired-corpus-20261218/` — fresh corpus, unchanged scores, before/after comparison and seven final-source suite logs.
- `tmp/pdf-repairs-20261218/` and `tmp/table2-explore/` — page-specific preparation, renders and native-table investigation.
- `tmp/campaign-office-amlkgvu_/`, `tmp/campaign-office-expanded-42tsq9o5/`, `tmp/sheet-final-replay-summary.json` — Office/legacy replays and assessment.
- `tmp/surface-probes-7qg4rk0v/`, `tmp/image-archive-probes-f4sizm2c/`, `tmp/final-surface-replay/summary.json` — fallback, merge, metadata and measured image OCR.
- `tmp/repairs-release-20261218/` — frozen build source/hashes, wheel, deployment manifest, installed checks and four installed repair-suite logs.

The standalone-image probe was updated to measure real OCR calls, rather than carrying the earlier no-OCR branch assumption into future runs. README reviewed and updated for behavior, commands/check list, output semantics and material limits. `status.md` remains the shared work record. Historical baseline reports and their original measurements were retained.

## Final combined-source verification and installation

- **24/24 source regression scripts passed** after integration: `tmp/checks-fy1m_nd6/`, with transcript `tmp/combined-repair-regressions.log`. The remote layout suite remains in the aggregate alongside the four repair suites. Expanded provider checks passed **25 tests** against a fake service. The four repair suites now contain **33 test methods**, including two integration controls for unsafe-content helpers and explicitly requested OCR on vertical-native text.
- **Four final wheel/package checks passed**, including exact packaged/source module comparison. Fallback helper ASTs, including Unicode literals, were compared to the initial repair snapshot and were unchanged by conflict resolution.
- The **fresh original 23-scenario PDF corpus** again gave 19 completed outputs, four expected rejections and no timeouts. Its unchanged assertions stayed **64/75**, with no loss of previously passing assertions. Actual PDF corpus OCR reach was **four files / 25 calls**; completed output contained **28 pages / 24 flagged**. These counts exclude the old damaged partial output and the unrerun 492-page scale case. Evidence: `tmp/pdf-combined-corpus-20261218/`.
- **29 generated known-answer PDFs passed 56/56 facts**, covering exponent, subscript, drawn fraction, table-row and scanned-number cases: `tmp/pdf-rebase-known-20261218/`. These fixtures informed development and are not independent general accuracy evidence. Narrow drawn-fraction extraction now exists; arbitrary fraction/font/layout recovery remains limited.
- **Five installed command tests passed outside the checkout**, followed by **all four installed repair suites (33 methods) and all 25 installed fake-provider checks**. Additional actual installed-module commands passed requested whole-page OCR, unflagged-page review listing with `--vlm-pages`, and controlled rejection of an invalid requested page. No model was invoked. The initial smoke harness expected the older phrase “flagged place”; its assertion was corrected to the new “flagged or requested place” wording and rerun in fresh output. Converter behavior did not change for that harness correction.
- The combined wheel was deployed separately: **38 files hash-verified, 12 changed relative to the first repair installation**. The previous repair build is backed up at `<INSTALL_DIR>/backups/adversarial-repairs-20261218-102051/`. All build/source and installed hashes were checked again after verification. Final build, manifest, installed-suite and command-smoke evidence: `tmp/repairs-combined-release-20261218/`.

Earlier Office/fallback/merge replays above are initial-stage evidence; their default-path repaired helpers were preserved during integration, and their regression suites passed again. They are not counted as newly replayed conversion scenarios on the combined build. The integrated README preserves both sets of features and documents twenty-four check scripts and the callable OCR-page option. No force push, dependency download, model download, original-input modification or live-model run was needed.

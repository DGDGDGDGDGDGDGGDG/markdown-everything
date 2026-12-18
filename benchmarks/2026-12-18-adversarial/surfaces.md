# Fallback formats and application surfaces, 18 December 2026

Test-only campaign on revision `2e143a970e846a782ecf99e3879ba8c04a49037f`. No production converter changes or installation. The README was reviewed; these experiments do not change commands or output formats.

## Coverage and evidence

Local raw evidence: `tmp/campaign-surfaces-20261218/`. `probe.py` generates 16 small fixtures and launches the actual `convert.py` with a 90-second per-case timeout. `ledger.json` records commands, timing, outputs and stage reach. Fixtures cover UTF-8/UTF-16/Windows-1252 text, JSON, XML, HTML with script/hidden text/table/MathML, empty HTML, Markdown, EML, ICS, invalid EPUB, empty ZIP, binary data, and broken DOCX/PPTX/XLSX archives. These are independently specified synthetic byte strings; no original documents were modified.

Of 16 conversion cases, 12 produced Markdown and exit status 0; binary and the three broken Office archives exited 1. All 12 outputs retained the generic warning that this format has no completeness checks. This success count describes execution, not correct extraction. Invalid EPUB bytes were accepted as plain text, with only the generic fallback warning; this is a validation limitation rather than evidence EPUB structure was read.

Waterfall accounting: all 16 attempted native/fallback extraction, 12 completed with an output, 4 failed. All 16 furthest attempted stages were native/fallback. No decoration approval, OCR or VLM was requested or called by these source branches. These counts concern the new 16 cases only; existing regression suites are not instrumented for individual stage counts and must not be added to these totals.

`merge_probe.py` and `merge-ledger.json` cover 8 separate merge-only cases, outside the extraction waterfall: indented code, escaped link text, HTML comments, inline code, fenced code, HTML preformatted text, HTML script content and inline code in a footnote. Every merge executed; five inputs had link-shaped literal content rewritten. Inline code, fenced code and footnote-inline-code controls kept their link-shaped content intact.

## Confirmed shortcomings

1. **Medium: fallback text encoding changes characters.** `latin1.txt` contains Windows-1252 bytes for `café £ 20`. Output is `cafﻠ ۲ 20`, exit 0. The generic warning does not identify an encoding guess. Reproduce with `probe.py`, case `latin1.txt`. Owning integration: `convert.py:90-96`, which delegates to the dependency without specifying encoding. This is outside the CSV-specific Windows-1252 handling; it is a fallback-path limitation.
2. **Medium: HTML fraction loses its mathematical relationship.** Known-answer HTML `<math><mfrac><mi>x</mi><mn>2</mn></mfrac></math>` becomes `x2`, exit 0, with only the generic warning. Same integration location. Script text is correctly omitted in the same fixture. The fraction loss is confirmed by the generated structure, without needing to infer visual layout.
3. **Medium: merge alters indented code.** At the start of a document, the entire line `    - [label](asset.txt)` is an indented code block. When the merged file is in a child directory it becomes `    - [label](../asset.txt)`. `Document.lines` in `merge.py:73-88` treats indented lines beginning with list markers as prose. The README specifically says code is left alone.
4. **Medium: merge rewrites escaped literal links.** Input `\[literal](asset.txt)` renders literal link-like text, but the destination is still rebased. `merge.py`'s `INLINE` regex and `rewrite_inline` do not exclude escaped opening brackets. Output text is changed even though there is no link to rebase.
5. **Medium: merge rewrites raw HTML code blocks.** Both `<pre>\n[label](asset.txt)\n</pre>` and `<script>const x="[label](asset.txt)";</script>` have their literal strings rebased. The scanner tracks Markdown fences, but not HTML block state. No scripts were executed. HTML comments are also rewritten, though this has lower visible impact.

HTML `hidden` text is emitted as ordinary text in the fallback fixture (`SECRET_HIDDEN`), with only a generic warning. This is a confirmed visibility limitation, but whether hidden content should be preserved separately needs a policy decision. It is not counted as an additional missing-content bug.

## Existing regression results

All 19 source regression scripts passed through `tests/run_checks.py`, with the bundled runtime. Complete logs: `tmp/checks-l8ighll7/`; wrapper transcript: `tmp/campaign-surfaces-20261218/regressions.log`. No check timed out. The package suite reported one skipped optional wheel-content check because no wheel was supplied. Installed-command checks were not requested in this invocation, and no fresh installation was performed. VLM suite checks use a fake service; these are not live-model accuracy tests. Browser tests exercise the local adapter/build, not an interactive browser session. Individual regression stage counts were not instrumented.

## Reusable probe and metadata extension

Run `python benchmarks/2026-12-18-adversarial/surface_probes.py` with the configured project runtime. It resolves the checkout relative to its own location and creates a fresh `tmp/surface-probes-*` directory every time. It requests no model or network access and preserves an incremental ledger and per-command logs. The fixture definitions contain no personal files or machine-specific paths. The ledger and logs are local evidence and may contain local command paths.

Verified by running the script from a directory outside the checkout; evidence: `tmp/surface-probes-gsua9dvc/ledger.json`. The original 16 conversion and 8 merge cases reproduced their earlier outcomes. This repeat is verification of the reusable script, not 24 additional distinct cases.

The script adds 8 metadata-validation CLI cases: missing file, invalid JSON, JSON list at root and inappropriate `pages` data, each through `pages.py` and review-listing `vlm.py`. All rejected input with nonzero status and no model call. Four printed Python tracebacks: three page-reader cases and a review-listing case with a JSON list as metadata. The other four printed concise rejection messages. These are separate from extraction waterfall counts: total unique new cases in this component are 16 conversions, 8 merges and 8 metadata checks.

**Low: wrong-shaped review metadata raises an uncaught exception.** Write `[]` to `conversion.json` in an otherwise empty scratch directory and run `vlm.py DIRECTORY` without `--vlm`. `conversion_metadata.py:61` calls `.get` on the list and raises `AttributeError`, exit 1. Missing or syntactically invalid metadata instead yields a controlled message and exit 2. This is an error-reporting gap on malformed generated metadata, with no document content lost. Page-reader missing/invalid metadata similarly prints tracebacks; the page-count mismatch control is handled cleanly.

## Standalone images and archive extension

`image_archive_probes.py` is a second reusable generator. It creates a fresh scratch directory, makes copies of independently generated inputs, traces actual dependency converter methods around the normal `convert.py` CLI and enforces a 90-second command timeout. Evidence: `tmp/image-archive-probes-_wp5vjo3/ledger.json`, branch traces and command logs. This adds **9 unique dispatch cases**: PNG, JPEG, GIF, TIFF, BMP, WebP, SVG, ZIP and invalid text bearing a `.ppt` extension. No source changed, no original input was modified and no model was requested.

| Cases | Result | Observed branch |
| --- | --- | --- |
| PNG, JPEG | Exit 0; Markdown body empty, all visible sentinel tokens missing; generic completeness warning retained | `ImageConverter` |
| GIF, TIFF, BMP, WebP | Exit 1; explicitly reports no converter attempted | None |
| SVG | Exit 0; raw XML including native sentinel text is output | `PlainTextConverter` |
| ZIP containing text and CSV | Exit 0; specified text and numeric sentinel tokens retained | `ZipConverter`, nested `PlainTextConverter` and `CsvConverter` |
| Invalid `.ppt` text | Exit 0; bytes treated as plain text, with generic warning | `PlainTextConverter` |

The `.ppt` probe is input-validation coverage, **not a genuine legacy PowerPoint compatibility test**. The raw SVG contains literal text; its success is not visual SVG understanding. ZIP CSV uses the dependency's converter, not the standalone project's spreadsheet route.

Stage accounting distinguishes dispatch from conversion: 9 files entered native/fallback dispatch, 5 actually entered a converter and emitted output, 4 were rejected before converter execution. Furthest attempted extraction phase is native/fallback for all 9; none reached OCR, explicit decoration decisions or VLM. This absence is supported by the observed branches and inspected dependency code: `ImageConverter.convert` extracts optional metadata and only describes images when a model client/model is configured; it contains no OCR call. The project constructs `MarkItDown()` without a model client. The observed plain-text and ZIP/text/CSV branches also have no OCR/model route. Flags are not used to infer these stage counts.

**Medium limitation: standalone PNG/JPEG text receives no OCR.** This differs from the embedded Office-image behavior tested elsewhere. The known `IMAGE SENTINEL 742` lettering is omitted entirely and the result has only the generic fallback warning. This is not silent in the sense of being unflagged, and the README does not promise full image conversion; it is a concrete breadth gap for potential improvement. Unsupported raster formats are clearly rejected rather than producing falsely successful content.

With this extension, this component contains **25 conversion/dispatch cases**, **8 merge cases** and **8 metadata checks** (41 unique cases). Of the 25 conversion/dispatch cases, 17 emit output and 8 fail; no case in this component invokes OCR or VLM. Repeated verification executions are excluded from these totals.

## Limits

Fallback outputs were checked against short fixture byte strings and structures. This does not establish real-document accuracy. These probes do not test valid EPUB internals, audio transcription, real browser behavior, hosted environments or fresh installation. Browser, inbox, page-selection and standard merge functionality are covered by existing suites, whose completion is recorded separately. No live model was used in this component of the campaign.

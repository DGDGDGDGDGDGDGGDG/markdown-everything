# Extraction investigation — 17 December 2026

## Outcome

REA 7.2.0 was run successfully against a pinned, selected subset of Mozilla PDF.js source. The investigation identified a reproducible defect in the converter's positional text supplement: fixed page-unit columns change code indentation with font size. A scratch font-relative prototype preserved the expected indentation in three synthetic cases. No production extraction or installed scripts changed; no general accuracy improvement is claimed.

## Method and scope

- Downloaded the public REA package into an ignored scratch directory and verified its registry SHA-512 integrity. Ran its CLI directly, without changing agent registration or configuration.
- Attempted native analysis of the installed LibreOffice `xpdfimport.exe`. It could not proceed because no supported deep-analysis provider is configured. No native algorithm was recovered.
- Ran `analyze-javascript-application` on PDF.js `src/display/text_layer.js` and `src/core/evaluator.js`, then separately on the identified `src/core/text_extraction.js` dependency. Both static analyses completed. These are source inspections, not recovery of a closed-source implementation or runtime traces.
- Source revision: `79cabe3657648676ceaeb76d3677fd1abff73e77`. Only selected files were analyzed. Imported dependencies were not all available, and the semantic graphs explicitly retain unresolved relationships and bounded alias analysis. Completion does not mean complete behavioral understanding.
- The sandbox prevented REA's Windows runtime-control self-test. The same static analysis succeeded outside the sandbox. This did not require disabling REA's runtime controls.
- No personal documents were uploaded, no hosted extraction service was called, and no model was downloaded or run.

## Findings

### 1. Font-relative positioning is a concrete improvement candidate

[PDF.js text grouping](https://github.com/mozilla/pdf.js/blob/79cabe3657648676ceaeb76d3677fd1abff73e77/src/core/text_extraction.js#L126) derives word-gap thresholds from font space width and adjacent glyph advances, with explicit-space and tracking handling. Its [text layer](https://github.com/mozilla/pdf.js/blob/79cabe3657648676ceaeb76d3677fd1abff73e77/src/display/text_layer.js#L426) uses transformed baseline direction and font metrics for positioning. These mechanisms suggested testing scale-dependent layout assumptions; they do not themselves reconstruct programming-language indentation.

The converter's `pdf_pipeline.py:layout_view` instead divides horizontal offsets by a fixed 6 points and groups vertical coordinates into fixed 4-point rows. On three generated horizontal Courier pages, the expected leading-space counts were 0, 4 and 8:

| Font size | Current leading-space counts | Scratch font-relative counts |
| --- | --- | --- |
| 8 pt | 0, 3, 6 | 0, 4, 8 |
| 12 pt | 0, 4, 9 | 0, 4, 8 |
| 24 pt | 0, 9, 19 | 0, 4, 8 |

The installed pipeline converted all three pages and flagged none. Its positional supplements reproduced those incorrect space counts. Every generated original page was visually inspected; the page reader was used on the fresh conversion. The scratch prototype used the known monospaced font's space width, independently implementing the font-relative principle; it is not a port of the PDF.js grouping code.

This establishes a narrow synthetic defect and a candidate remedy. It does not validate mixed fonts, proportional fonts, rotations, multi-column pages, scanned text, or actual course documents. Fixed row grouping was inspected but not experimentally evaluated.

### 2. Difficult pages omit the positional supplement

The current pipeline appends `layout_view` only when `reasons` is empty. A page with a diagram, table or other review reason therefore receives no such supplement. This is confirmed from source, not a new real-file measurement. An improved representation could be retained separately for review without clearing warnings or assuming that spatial text captures diagram edges.

### 3. Formula and screenshot failures need different experiments

Existing local benchmark records still identify lost fraction/radical structure and an OCR identifier ambiguity (`B001` versus `Bool`). Those historical results were reviewed, not freshly reproduced here. The selected PDF.js text-grouping modules do not establish a remedy for either problem. Native formula geometry or a dedicated math recognizer needs a separate controlled evaluation; exact screenshot identifiers need crop/render-resolution and ambiguity checks. No OCR or math accuracy gain was measured in this investigation.

## Verification and remaining work

- Completed two REA static-analysis runs and retained their evidence bundles, selected-source manifests and summaries locally.
- Generated three PDF pages at 8, 12 and 24 points; ran the installed page-by-page extraction and page reader in a fresh directory; inspected all three original renders.
- Compared current and scratch-prototype indentation with known fixture expectations: current 0/3 exact, prototype 3/3 exact. This is a development fixture, not a benchmark accuracy percentage.
- Production regression suites were not run because no production code changed. Existing documents were not reconverted or visually re-audited.
- Before implementing: segment code-like regions, preserve baseline/orientation, test mixed fonts and columns, and compare relevant real course pages against original visuals. Keep existing warnings and raw source text intact.
- README reviewed: setup, commands and output behavior are unchanged, so no usage-document edit was needed.

Raw machine-specific evidence, downloaded third-party code and scratch scripts remain local under ignored `tmp/rea-investigation/`. Key files: `target-manifest.json`, `pdfjs-evidence-full`, `pdfjs-text-evidence`, `layout_probe.py`, `layout-results.json`, and `fixture-conversion-2/`. Scratch material may be removed later.

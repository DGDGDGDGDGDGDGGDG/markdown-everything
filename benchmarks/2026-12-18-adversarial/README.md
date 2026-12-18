# Adversarial converter campaign, 18 December 2026

Testing on source revision `2e143a970e846a782ecf99e3879ba8c04a49037f` found shortcomings that the existing regression suites do not catch. This campaign resumes the earlier PDF corpus and extends Office, delimited text, fallback formats and application surfaces. Production converter code and the installed application were not changed. Results below concern this source revision; the installed copy was not substituted for it.

## Reports and evidence

- [PDF corpus](../2026-12-18-pdf-corpus/README.md): downloaded real-document excerpts, constructed PDFs, the large-document run and visual checks.
- [Office and delimited text](office.md): known-answer files, number formats, notes, hidden content, pictures, malformed archives and legacy formats.
- [Fallback and application surfaces](surfaces.md): text/HTML and other fallback types, merge literals, malformed review metadata and all nineteen existing suites.
- `waterfall.json`: sanitized case-level stage ledger and aggregate counts. Raw commands, inputs, outputs, timings and full diagnostic ledgers remain local beneath the `tmp/campaign-*` directories identified in the component reports.
- `tmp/campaign-live-20261218/`: six synthetic PDFs, actual native/OCR call records, five live review tasks, cache check, original renders and explicit repeated-image decision checks. All six original renders were viewed after running `pages.py`; this is a small known-answer experiment, not a model accuracy benchmark.

## Priorities exposed by the campaign

1. **Silent content loss and wrong values.** A PDF embedded attachment is neither listed nor flagged. Workbook print headers and footers disappear without warnings. A quoted literal percent format renders as `0% literal` in LibreOffice, while conversion emits `15%`. These cases merit attention before cosmetic extraction improvements.
2. **Wrong relationships and reading order.** Arabic PDF text reverses, two-column content interleaves, sideways tables break into characters, and vertical Japanese ordering is wrong. Display equations become false tables. The affected pages generally retain review flags; a flag does not restore meaning.
3. **Damage and unsupported input reporting.** The damaged PDF conversion reports success despite missing page content; repair diagnostics appear in the console rather than a clear corruption warning in the saved review list. Invalid review metadata with a JSON-list root produces an uncaught traceback. Expected rejections are counted separately from incorrect successful conversions.
4. **Literal text changes meaning.** Quoted CSV carriage returns split Markdown rows; CSV metacharacters are emitted as active Markdown/HTML. Merge rewrites link-shaped literals inside indented code, escaped text and raw HTML code blocks. Windows-1252 fallback text corrupts characters, and an HTML MathML fraction loses its fraction relationship.
5. **Standalone pictures follow a weaker path.** PNG/JPEG known-text images produce empty extraction bodies with a generic review warning and no OCR, whereas embedded pictures in the tested Office files do reach OCR. GIF/TIFF/BMP/WebP fixtures are rejected. These are fallback breadth limits, not evidence those formats share the PDF OCR waterfall. A plain-text file renamed `.ppt` is accepted by fallback; this does not establish genuine binary PowerPoint support.

These are groups of findings, not a count of independently fixed defects. See the component reports for expected/actual behavior, reproductions, severity and documented limits. Permissive malformed-CSV recovery and preservation of invisible content are identified as policy/validation limitations rather than assumed design requirements.

## How the waterfall is counted

The implementation is conditional, not a universal linear sequence. PDF processing discovers repeated-image candidates before per-page text extraction; Office readers use different native paths, and fallback formats skip OCR/model stages. Explicit decoration decisions may remove an image review reason. OCR supplements extraction; it does not establish visual meaning. VLM review is separately requested only for flagged places and never establishes human verification.

The main denominator is conversion scenarios, not assertions, distinct byte hashes, output pages or repeated development executions. Different explicit decision settings on the same synthetic repeated-image PDF are distinct scenarios and are identified as such. The six live-review scenarios count once each: later review does not add another conversion to the denominator. The cache replay is separate and does not add another model inference. The earlier 75 PDF assertions, nineteen suite scripts, eight merge cases and eight metadata cases are separate measurements and are not added to conversion totals. Equivalent reruns of public reproducer scripts are excluded.

Stage reach means an actual code path/call was observed, or a branch with no stage call was inspected. Native/API entry includes rejected inputs; output completion is reported separately. Cumulative reach overlaps. Furthest-stage categories are exclusive with precedence VLM, OCR, explicit decoration validation/reuse, native/fallback entry. This precedence is an accounting convention, not a claim that all formats follow that order. Unknown or partial outcomes remain identified in the ledger. PDF decoration *discovery* is not counted as approval reuse.

| Component | Conversion scenarios | Output completed | Scenarios reaching OCR | Scenarios reaching VLM |
| --- | ---: | ---: | ---: | ---: |
| Resumed PDF corpus including scale case | 24 | 20 | 7 | 0 |
| Office and delimited text | 34 | 31 | 2 | 0 |
| Legacy formats, scale boundaries and valid EPUB | 10 | 9 | 0 | 0 |
| Text/HTML and other fallback dispatch | 16 | 12 | 0 | 0 |
| Standalone images and archive dispatch | 9 | 5 | 0 | 0 |
| Six synthetic PDF cases | 6 | 6 | 5 | 5 |
| Repeated-image decision variants | 3 | 2 | 1 | 0 |
| **Total** | **102** | **85** | **15** | **5** |

The 102 scenarios include inputs rejected during dispatch/validation. In the image/archive subset, only five of nine enter a format converter; four unsupported raster types are rejected before that. Across the campaign, 85 output completions are execution outcomes, including outputs with missing content, not correctness passes. The 492-page input timed out at the 180-second test budget; it did not yield a final page/flag count. Rejected inputs and this bounded scale outcome are not all converter defects.

Actual OCR calls: **69 attempted, 69 returned**, across 15 scenarios. The PDF corpus contributes 59 (including 31 before the scale timeout), Office pictures 2, the six synthetic PDFs 5 and the default repeated-image run 3. Returning OCR output does not establish correct characters or layout. Explicit candidate-ID validation was exercised twice: one valid decision applied to three pages; one unknown ID was rejected. Five live model tasks were attempted; four responses succeeded and one timed out. There are **43 completed PDF page records**, **31 retaining flags**, across corpus, synthetic and repeated-image variants; these count repeated-setting outputs separately and exclude partial scale output. Office sheet/slide units are not combined into that PDF-page denominator.

The exclusive furthest-stage partition is **85 native/fallback entry**, **2 explicit decoration validation/reuse**, **10 OCR without VLM**, and **5 VLM**: these sum to 102. The two decision cases include the rejected unknown ID. No inferred or hypothetical model calls are included. The main stage ledger covers conversions; merge/metadata checks and the nineteen regression scripts have separate denominators.

After processing, **48 of 85 completed outputs retain review warnings**; 37 have none. This counts files/scenarios with at least one warning, rather than adding page or sheet warnings together. Successful model responses leave the original extraction warnings in place. Absence of warnings is not evidence of completeness: the attachment and workbook header/footer cases demonstrate gaps in that safety net.

Within native PDF extraction, the 43 completed page reports contain zero MarkItDown failure/fallback records. Sixteen reach the exact table/order condition that requests the PyMuPDF4LLM layout alternative with OCR disabled; fifteen save a nonempty alternative, one saves none, and none records an alternative-extraction exception. `native-details.json` contains the page-level accounting, reconstructed from the saved exact branch reasons and artifact references. It excludes unknown native-substage counts in failed inputs and the partial scale run. These alternative layouts are supplemental evidence, not automatic successful repairs.

## Live model and repeated-image checks

The local `qwen3.5:4b` model used thinking and a 16,384-token context, with a 180-second task timeout. The synthetic flowchart's branch semantics and the bar chart's approximate 10/30/20 values matched the viewed originals. The flowchart addition used Mermaid syntax whose renderability was not validated. The screenshot-code native/OCR output lost indentation; model repair is recorded separately below. Model content remains unverified by the product and retains original warnings.

| Live task | Mode | Outcome | Seconds | Check against the viewed original |
| --- | --- | --- | ---: | --- |
| Flowchart | Whole page | Response succeeded | 30.9 | Both yes/no branch destinations match; diagram syntax unvalidated |
| Bar chart | Whole page | Response succeeded | 27.8 | Approximate 10/30/20 values, title and product labels match |
| Simple invoice scan | Picture crop | Timed out | 180 limit | Extraction already held all three known text lines; timeout does not mean those lines were lost |
| Screenshot code | Picture crop | Response succeeded | 42.1 | Restores 4/8-space indentation and both return strings correctly |
| Fraction | Whole page | Response succeeded | 115.4 | Adds the correct `(x+1)/(x-2)=3` relationship |

Four responses succeeded and one timed out. The timed-out review exits 1, preserves extraction and writes an unresolved record. Repeating the identical flowchart review reused its completed result with zero new model inference. All five original warnings remain applicable. These are selected content comparisons, not a whole-document or general model score. Native/OCR output flattening of screenshot indentation is a known limit; the fraction relationship was absent from the initial linear extraction.

The wrapper signed out after testing. The shared helper's normal stop request left the pre-existing server running because it had not been started under that helper's management; no forced shutdown was attempted.

The repeated-image experiment uses a generated solid navy rectangle in a margin, viewed in page context. The default run kept image warnings and made three actual image-region OCR calls. Supplying the reviewed candidate ID removed that sole reason on three pages and made no OCR calls. An unknown ID was rejected before per-page extraction. This validates explicit decision plumbing on a synthetic image; it does not establish real-logo classification accuracy.

## Reproduce safely

Use the documented project runtime and existing dependencies. `office_cases.py` and `surface_probes.py` resolve the repository from their own paths and create fresh scratch folders. For the six PDF fixtures, choose a new output directory:

```powershell
python benchmarks/2026-12-18-adversarial/live_cases.py extract tmp/new-live-run
```

Review is optional and uses an existing extraction directory. Run it through the shared local-model wrapper required by the project, with the following command as the wrapped command:

```powershell
python benchmarks/2026-12-18-adversarial/live_cases.py review tmp/new-live-run
```

The review generator does not download models. Its five tasks can take several minutes; it preserves extraction and per-task review artifacts. The public generator's extraction mode was verified from outside the checkout, using a fresh absolute output path; that verification is excluded from main counts. Downloaded source PDFs and raw local diagnostic artifacts are not published.

## Verification limits

All nineteen source regression scripts passed; one optional wheel-content check was skipped, installed-command checks were not run, and no fresh installation was performed. Fake-service VLM regression tests are separate from the live tasks. Browser adapter/build checks passed, but an interactive browser/device matrix was not exercised in this campaign. Large-file and legacy-format coverage is recorded per case, not generalized to all inputs. New `.xlsm`/array-formula fixture combinations were not added to this campaign; existing suites cover some spreadsheet formula behavior. Real-document visual checks cover the specified excerpts, not every page of downloaded sources. No claim of exhaustive accuracy or general success percentage follows from this campaign. Handwriting, complex diagrams, broader languages and arbitrary corrupt files remain open areas for testing. Fixes require a separate implementation decision.

README reviewed: this report and its fixture generators do not change converter usage or output behavior, so the project README required no edit.

# PDF corpus adversarial checks — 18 December 2026

Tested source revision `2e143a9`. No converter behavior or installation was changed. Earlier artifacts were preserved and every conversion used a fresh output directory. This is targeted development testing, not a general accuracy estimate.

## Coverage and evidence

The local corpus contains selected pages from IRS W-9 and Arabic/Chinese/Korean taxpayer-rights publications, the ResNet paper, a display-equation paper, Census income statistics, the Universal Declaration of Human Rights, a handwritten letter, and a PDF.js vertical-writing sample. Generated fixtures cover filled forms, skewed scans, hidden optional-content layers, embedded file attachments, invisible/white/off-page text, watermarks, sideways text, owner/user encryption, truncation, empty files and non-PDF bytes. A new upright-on-screen page with rotation metadata separates realistic scanner rotation from deliberately sideways content.

Local-only evidence: `tmp/campaign-pdf-20261218/` contains `run.py`, `ledger.json`, per-case logs, conversion output and actual stage-call traces. `score.py` and `scores.json` repeat the previous independent expected-string/order/flag checks. Original corpus and its generation/check specifications remain in `tmp/pdf-corpus-20261218/`. Downloaded source documents remain local; redistribution rights were not reviewed.

The 23 ordinary pipeline cases completed: 20 conversions returned zero, and three invalid/password-protected inputs returned nonzero. Completed conversions contain 31 pages, of which 23 are flagged. A separate `convert` invocation on a copy of the truncated file is not included in those denominators. The 492-page scale case is reported separately below.

## Confirmed shortcomings

| Severity | Case | Expected versus observed | Scope / source route |
| --- | --- | --- | --- |
| High | Embedded attachment | The body directs readers to attached prices; the PDF contains `prices.csv`. No attachment name/content or attachment-specific review flag is emitted, and the page has no reasons. | `pdf_pipeline.extract_pdf` has no embedded-file enumeration. Silent loss on this generated fixture. |
| High | Arabic | Native structured text preserves logical Arabic order; Markdown reverses codepoints within text and orders the left column before the right. General mismatch/order flags exist, without identifying RTL corruption. | Native-to-Markdown extraction path, not a failure to open the PDF. |
| High | Sideways Census table | The source has a rotated multi-column numeric table; expected row values fail and output fragments into characters. It is flagged. | Layout/Markdown extraction; no whole-document statistical accuracy claim. |
| Medium | Table 2 / two-column paper | Visible 18/34-layer rows and plain/ResNet columns become separate runs; numbers survive but their pipe-table row association does not. Page-1 reading-order checks also fail. | Existing table/reading-order warnings remain. |
| High | Hidden optional-content layer | A disabled layer's safe-code text appears as ordinary Markdown. Only a generic order warning is produced. | Visibility is not reliably represented in native text. |
| Medium | Vertical Japanese | Columns are reversed, characters split into separate lines, and OCR adds `日本籍` where the source says `日本語`. | Actual OCR call completed; completion does not establish correctness. |
| Medium | Truncated file | `convert` exits zero and says Converted despite MuPDF reporting non-page objects and missing MediaBox. Three pages are produced; later pages lack source text. Saved review checklist has generic low-text/visual warnings, without a corruption warning. | Separate copied-input CLI repro; console diagnostic exists, so damage is not wholly silent. |
| Medium | Filled checkboxes | Typed values survive but checkbox values/internal names do not satisfy the readable selected-checkbox check. | Form-value representation; raw state is not absent. |
| Low | Invalid/password-protected files | Empty/non-PDF/password-protected inputs fail with tracebacks. | Nonzero exit, not falsely successful pipeline execution. |

Other repeated failures include the handwriting phrase checks and display-equation text. These remain corpus observations rather than newly verified full-page transcription assessments. Watermark `DRAFT` survives after the main text and in the positional supplement; an expected-flag check fails, which by itself does not establish a content omission. White/invisible/off-page text survives in extraction, but this fixture explicitly has a white/invisible-text warning, so it must not be called wholly unflagged.

## Checks and visual review

The existing 75 mixed string/order/flag checks again yield **49 passed, 26 failed**. These checks have different meanings and weights: they are not 75 independently sampled documents or a 65% accuracy score. Chinese and Korean pass their sampled phrases/order checks; their rendered source pages were viewed, without claiming a linguistic audit of every sentence. Census pages 1–3, paper page 2, Arabic, vertical Japanese and the new rotation control were also visually inspected. Small-print table cells were not exhaustively audited. The upright rotation control visibly reads `UPRIGHT ROTATED 73829` and extracts that exact string; realistic rotation does not reproduce the deliberately sideways fixture's failure.

## Waterfall accounting

`run.py` wraps the actual `decorations.discover` and RapidOCR calls without changing production source. Each trace is flushed before and after calls. Native-pipeline entry/completion, discovery, OCR attempts/completions/failures are distinct events. All 23 ordinary cases enter the pipeline; 20 finish. Discovery is attempted on 22 and completes on 21; the encrypted input fails within discovery. Six ordinary files reach OCR, making 28 completed calls. No local VLM is requested in this PDF-only subset; model review is a separate campaign stage. No explicit decoration exclusions are supplied. Discovery is not an approval and does not clear warnings.

At file level, the mutually exclusive furthest observed stages are six OCR cases and 17 pipeline/native-only cases (including failures). This is stage reach, not quality. Eight of the 31 successfully emitted pages are unflagged; 23 retain review flags. A flagged page is not proof OCR was attempted. OCR call count differs from page count because image-region OCR may make multiple calls on one page.


## Scale case

The 492-page NIST SP 800-53 Rev. 5 input reached the 180-second test timeout. Decoration discovery completed and 31 actual OCR calls completed before termination. There is no completed `pages.json` or final page/flag total; partial images and stage events remain available. This is a bounded performance observation, not proof of a hang. The timed-out Python process was killed and waited for by `subprocess.run`; no separate converter subprocess is launched by this extraction path. An exhaustive process-tree audit was not performed.

Including this scale case gives **24 pipeline scenarios: 20 completed, three failed, one timed out; seven files reached OCR, with 59 completed OCR calls**. The file-level furthest-stage partition is seven OCR and 17 pipeline/native-only cases. Completed output remains 31 pages / 23 flagged, excluding the incomplete scale case. VLM and approved-decoration exclusions remain zero in this subset. The copied truncated-file CLI invocation is an additional interface repro, excluded from pipeline-stage totals.

## Source provenance

Source downloads were retained locally from these locations; this list records provenance, not a redistribution licence grant:

- IRS: `https://www.irs.gov/pub/irs-pdf/fw9.pdf`, `p1ar.pdf`, `p1zhs.pdf`, `p1ko.pdf` in the same directory.
- ResNet: `https://arxiv.org/pdf/1512.03385`; equation sample: `https://arxiv.org/pdf/hep-th/9711200v1`.
- Census: `https://www2.census.gov/library/publications/2024/demo/p60-282.pdf`.
- NIST scale input: `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf`.
- Handwriting: `https://archive.org/download/lettertomydearwi00garr39/lettertomydearwi00garr39.pdf`.
- Declaration: `https://www.un.org/sites/un2.un.org/files/2021/03/udhr.pdf`.
- Vertical writing: `https://raw.githubusercontent.com/mozilla/pdf.js/master/test/pdfs/vertical.pdf`.

README reviewed: the campaign changes no setup, commands or converter behavior. Findings are documented here; no production fixes or installation changes were made.

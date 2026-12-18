# Office adversarial tests, 18 December 2026

34 unique synthetic file cases exercised the current repository's `convert.convert_file` API: 13 CSV/TSV, 9 XLSX, 4 DOCX, 5 PPTX and 3 malformed archives (one per OOXML family). Each input was generated with predetermined text/structure, copied to a case folder and converted there. Originals were untouched. Check lists were read before output Markdown. The public script is `office_cases.py`; authoritative initial-campaign evidence is `tmp/campaign-office-xm60n_sc/ledger.json` and the case directories. Repeated development executions are excluded from counts; the final ledger contains one entry per unique case. Source production code was not changed or installed.

## Waterfall counts

| Measurement | Unique files |
| --- | ---: |
| Native extraction attempted | 34 |
| Native extraction completed | 31 |
| Native extraction failed (invalid ZIP archives) | 3 |
| OCR attempted and returned | 2 |
| Explicit decoration decision reuse | 0 |
| VLM attempted | 0 |
| Completed output retaining review flags | 4 |

OCR attempts were measured by wrapping the actual `office.ocr_words` call, forwarding every call to the real function; each of the two picture files made one call. Both OCR outputs contained the independently generated `OCR SENTINEL 742` text. These are file-level counts, not page-level coverage. Furthest attempted stage: native 32, OCR 2, VLM 0; the 32 include three native failures. Of 31 completed native conversions, 29 did not proceed to OCR. Stages are not a universal linear sequence for these formats. No decoration or VLM requests were made. Flags are counted separately from attempted processing. There were 26 completed files passing the specified token checks; five completed files missed tokens. This is not a document accuracy score: token checks do not establish structure or completeness, and some missing-token cases are documented limitations.

## Confirmed findings

1. **Wrong formatted display for a quoted percent in a custom Excel format (medium).** `formats.xlsx` stores B2 as 0.15 with format `0"% literal"`. A percent inside a quoted literal must not multiply the stored number by 100. A LibreOffice review rendering, viewed directly, shows `0% literal` (rounding 0.15 to zero decimal places and appending the literal). Converter output is `15%`, with no flags and without the literal suffix. Correct extraction may preserve stored 0.15 as supplementary data; the finding does not require that stored value to replace the formatted display. `sheets.py:40` tests for any `%` in the format and applies scaling. This violates quoted-literal formatting semantics; approximate number display is already a documented limitation. The stored value is not changed, and 15% still represents the numeric value 0.15. Minimal construction: assign 0.15 to a cell and set `number_format = '0"% literal"'`.
2. **Workbook print header/footer silently omitted (medium).** `header.xlsx` puts `HEADER-ONLY-742` and `FOOTER-ONLY-951` in the center odd-page header/footer. Neither appears in output, and no flags remain. `xlsx_reader.read_sheet` does not extract the `headerFooter` content. These are explicit OOXML text values independent of the cell grid. No visual layout claim is made.
3. **Quoted CSV carriage return breaks the Markdown row (medium).** `cr.csv` contains a legal quoted field `left\rright`. The output retains the carriage return in a pipe-table row. Markdown readers treat it as a line ending, splitting the row. No warning. `sheets.py:208` replaces LF only, unlike `shown()` which normalizes CRLF and CR. Minimal input bytes: `a,b\n"left\rright",x\n`.
4. **CSV literal text is emitted as active Markdown/HTML (medium).** `markdown.csv` includes literal `**bold**`, `<script>` and `[x](https://example.test)` text. The pipe table contains these verbatim, so Markdown meaning replaces literal content; a renderer may hide the HTML tag. This finding does not assert executable script behavior in any particular renderer. `read_csv` escapes pipes but does not otherwise protect Markdown syntax.
5. **Unclosed quoted CSV record accepted without a warning (low).** `unclosed.csv` contains `a,b\n"unterminated,x\n`; conversion returns normally and merges the comma into a single field. `csv.reader` uses its default permissive mode, and no flag records malformed input. This is an input-validation limitation; permissive recovery may be intentional.

## Documented limits and positive coverage

- BOMless UTF-16BE loses the Chinese/Korean strings, but the null-character encoding warning is present. This is outside the documented BOM-marked UTF-16 support.
- An Excel ListObject's table name `SALES742` is omitted without a table-specific warning; table-description omission is already documented in project status.
- Quoted comma and newline, doubled quotes, UTF-16 with BOM, Windows-1252, ragged rows, TSV, semicolon delimiter, empty CSV and Arabic/Hebrew CSV survived the specified checks.
- Hidden rows/columns, cell notes, external link fragments, uncached formula text/warning and struck-through cells survived the specified checks.
- Word subscript, hidden text safety-net content, multilingual text and tab/line-break text survived the specified checks. DOCX cases use explicit minimal package XML rather than a Word-produced file; they do not establish Office rendering compatibility.
- PowerPoint speaker notes, hidden-slide notice, table pipe/newline escaping and superscript survived the specified checks.
- Picture-only PowerPoint and a workbook picture both invoked real local OCR and recovered the specified sentinel. Both retained picture review flags.
- Three malformed archives raised `BadZipFile` through the API; this campaign does not assess their CLI exit codes.

## Limits and reproduction

Run `office_cases.py` with the project's required bundled Python from the repository root. It requires the existing test dependencies openpyxl, python-pptx and Pillow; no additional dependency was installed. An earlier developmental ledger used the wrong expected token `0.15` for the quoted-percent display; it is superseded by the fresh ledger above, which expects `0% literal`. Execution totals are unchanged, and neither token count is an accuracy score. The initial attempt to use python-docx found it unavailable, so DOCX fixtures use explicit XML. The public script creates copies under a fresh `tmp/campaign-office-*` directory, instruments OCR calls and writes the ledger after each case. This is an API campaign with no subprocess exit-status measurement. There are no per-case timeouts in this script; the completed final execution had no hangs. The two live OCR cases took about 14.2 and 0.7 seconds respectively (model initialization affects the first).

The initial 34 cases included no private real files, macros, model inference, legacy .doc/.odt/.rtf/.xls conversion, browser UI, images requiring visual semantic interpretation, rendered page comparison or whole-document visual accuracy audit. Legacy conversion coverage added afterward is described below. Known-answer extraction assertions and OOXML/CSV semantics support the findings above; a single LibreOffice-rendered format example was visually checked, without general layout-accuracy claims. Production fixes require a separate decision. README reviewed: usage/output behavior is unchanged by this report and test fixture generator, so no README edit was needed.


Reproducer hardening verified by invoking the public script from the parent directory (outside the checkout). It resolves the checkout from its own path and creates a fresh evidence directory: `tmp/campaign-office-xm60n_sc/`. Earlier evidence was retained.

## Expanded campaign: legacy formats, size boundaries and EPUB

A second, disjoint ledger adds 10 unique CLI cases (`tmp/campaign-office-20261218/expanded/ledger.json`). Reproducer: `office_expanded_cases.py`. The script generates a simple RTF with text, bold, subscript and a two-cell table; LibreOffice exports actual binary `.doc`, OpenDocument `.odt` and binary `.xls` fixtures before conversion. The XLS combines currency, a recalculated formula and a hidden row. It also creates 20,000-, 20,001- and 100,000-cell workbooks, an extreme sparse workbook with values at A1 and XFD1048576, a minimal valid EPUB with heading/bold/table, and an invalid XLSX archive. Each source is copied to a case folder; the actual `convert.py` CLI runs with a 120-second timeout, separate output and captured stdout/stderr. The build conversions have 90-second limits. No timeout occurred.

All nine valid inputs produced Markdown, exit 0 and the specified tokens; the malformed archive exited 1 without a Markdown output. The RTF, DOC and ODT each retained a copy-conversion warning and review PDF. The 20,000-cell case was not truncated; the 20,001- and 100,000-cell cases explicitly warned that output stops at 20,000 cells. They took approximately 1.0, 1.0 and 3.3 seconds respectively. The sparse extreme-cell file retained both values in 0.8 seconds rather than traversing the implied rectangular grid. EPUB retained the predetermined strings and a format-completeness warning. This does not establish correctness of EPUB reading order in larger books.

Additional stage counts were verified by replaying the same ten scenarios into fresh directories under `tmp/campaign-office-observed-iy84obp9/`, using a child shim that forwards and records both `office.ocr_words` and `RapidOCR.__call__`, then invokes the actual CLI through `runpy` with the same arguments. This replay is authoritative for these ten cases and does not add ten more unique tests. All ten trace files exist and contain zero OCR invocations. The replay retained the same nine successful outputs, one exit-1 invalid archive and all expected tokens. Initial extraction attempted 10, completed 9, failed 1; nine attempted structured/legacy-native paths and one attempted MarkItDown fallback (EPUB). No decoration or VLM request was supplied. Six completed outputs retained warnings. CLI exit status is measured here, unlike the original API campaign. Raw replay commands, stdout/stderr, trace and elapsed times are recorded in the replay ledger. No timeout occurred.

Across both disjoint ledgers there are **44 unique files, 40 completed outputs and four invalid-archive failures**. Two files reached OCR, making two `office.ocr_words` calls in the initial campaign. The expanded replay measured zero `office.ocr_words` and zero RapidOCR engine calls; it therefore adds no OCR attempts. Exact file-level furthest-attempted stages across these Office scenarios are initial/native/fallback extraction **42**, OCR **2**, VLM **0**. The 42 include four invalid archives. Counts of initial extraction attempts are 44; 40 completed. These are stage-reach counts, not accuracy. The native/fallback grouping explicitly includes one EPUB fallback case, rather than implying that EPUB uses an Office native reader.

The initial format-display finding was additionally checked by viewing `tmp/campaign-office-20261218/format-render/page.png`, a LibreOffice-rendered copy of the synthetic workbook. The correct zero-decimal quoted-literal display is `0% literal`, whereas conversion emits `15%`.

The expanded public reproducer resolves its root from its own location and uses a new `tmp/campaign-office-expanded-*` directory each run. The executed development version used the fixed expanded scratch path above; its changes for public reuse were syntax-checked without repeating the approximately two-minute LibreOffice campaign. These cases add format/scale coverage, not new confirmed production bugs. README reviewed again: no converter usage or behavior change.

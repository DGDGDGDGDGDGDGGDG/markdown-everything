# Markdown Everything: full guide

Detailed behaviour, options and limits. Start with the [README](../README.md).

## Processing order

Native text and document structure come first, followed by reuse of explicit repeated-content review decisions and local OCR. A vision-language model (VLM) is a last resort for unresolved visual meaning, preferably using a focused crop with enough context. High OCR confidence does not establish understanding of a diagram or chart. A VLM is used only when you pass --vlm (see [Optional local VLM review](#optional-local-vlm-review)); ordinary conversion calls no model and needs no API key. Review flags keep unresolved content visible for a later human or model review.

### Skipping ahead to a later step

The order above only passes flagged places on, so content the earlier steps missed on an unflagged page never reaches OCR or the model. Two options force a later step on pages you choose (numbers, ranges, commas or `all`; invalid pages are refused):

~~~powershell
markdown-converter review "output" --vlm --vlm-pages 4 8-12   # send these whole pages to the model, flagged or not
markdown-converter pdf "lecture.pdf" "output" --ocr-pages 4   # also run local OCR on whole page 4
~~~

- **--vlm-pages** works with review, convert, pdf and office. A requested page is always sent whole (never as a picture crop), with the note that you asked for it. Requested pages are remembered in vlm-review.json, so a later review without the option keeps their additions. Delete vlm-review.json to forget them. For Word, PowerPoint and spreadsheet folders from convert, pages are those of the LibreOffice PDF copy (slides for PowerPoint); the copy is made on demand if nothing was flagged.
- **--jobs** sets how many processes convert the pages of a PDF at once (pdf and convert). By default a PDF of 8 pages or more uses up to 4, which needs more memory (about 2 GB for 100 pages against 1 GB); `--jobs 1` turns it off. The files written are the same. Pages that need OCR are read one at a time; with `--gpu`, the other processes still do the rest of the work on those pages and only the reading is one at a time.
- **--ocr-pages** works with pdf and convert (PDFs only) and needs a new extraction. OCR text the extraction lacks is appended and the page gains a review flag; a page with no new text stays unflagged.

## Page pictures

By default a PDF page gets a picture (`page-N.png` in the check folder) only when it needs a look. `convert` and `pdf` can change that:

~~~powershell
markdown-converter convert "lecture.pdf" --page-images all --link-pages
~~~

- `--page-images all` saves every page; `flagged` is the default.
- `--image-scale` sets the size in multiples of 72 dots per inch (default 1.5, at most 4). `--image-format jpg` makes smaller files. A very large sheet is held to 8000 pixels on its longer side.
- `--link-pages` shows each saved picture under its page heading in the Markdown.

These change only the pictures. Flags, page text and OCR are the same whatever is chosen.

## Password-protected PDFs

`convert` and `pdf` take the password from an environment variable you name, or ask for it when run in a terminal. There is no option that takes the password itself, so it does not land in shell history or process lists. It is never written to the output; the output does hold the document's content, unprotected.

~~~powershell
$env:PDF_PASSWORD = Read-Host
markdown-converter convert "lecture.pdf" --password-env PDF_PASSWORD
~~~

A missing or wrong password gives one message and exit code 2. A PDF that only restricts printing or copying opens without a password and is converted as usual, with a line saying so. The inbox lists a protected PDF instead of converting it. The optional VLM review does not take a password: it uses only the page pictures saved at conversion. Protected Office files are still refused.

## Standalone Windows program

`MarkdownEverything.exe` is one file with Python, the libraries and the OCR models inside, for a Windows PC with nothing else installed.

- Drag files onto it, or double-click it and choose files. Each Markdown file is written beside its original, and the window stays open until you press Enter.
- From a terminal it takes the same commands as below, for example `MarkdownEverything.exe convert "lecture.pdf"` or `MarkdownEverything.exe inbox "Convert Inbox" --watch`.
- Each start unpacks the program to the temporary folder first, which takes a few seconds. It is not code-signed, so Windows may warn before the first run.
- PDF, .docx, .pptx, .xlsx, .xlsm, CSV, pictures and text formats need nothing else. Old .doc, .xls, .odt and .rtf files, and the PDF review copy of Office files, still need LibreOffice. The optional VLM review still needs Ollama. Audio files and YouTube links are left out. Windows N and KN editions also need the Media Feature Pack for OCR.

Build it on Windows with Python 3.14 (this needs a connection to download the libraries):

~~~powershell
powershell -File packaging\build.ps1
~~~

The script installs into `build\standalone-venv`, writes `dist\MarkdownEverything.exe` and runs `packaging\smoke_test.py`, which converts sample files with no Python on the search path. The "Standalone program" workflow does the same on GitHub when started by hand or by a `v*` tag; a tag also prepares a draft release. It runs only when the repository variable `AUTOMATED_TESTS_ENABLED` is `true`.

The program does not bundle PyMuPDF. It carries the licence texts of what it does bundle; check them before giving it to other people.

## Python package and CLI

Package metadata accepts Python 3.11–3.14; this build was tested on Python 3.13.11. Use a standard installation in a virtual environment:

~~~powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install ".[ocr]"
.\.venv\Scripts\markdown-converter --help
~~~

OCR is an optional extra. `pip install ".[ocr]"` includes it; `pip install .` leaves it out. Without it, conversion still runs: a scanned page gets a "Page not read by OCR" line in its Markdown and a flag, pictures are flagged as unread, and `--ocr-pages` says it did not run. requirements.txt and the standalone program include OCR.

### Graphics card OCR

OCR runs on the processor unless you ask for the graphics card with `--gpu` (on `convert`, `pdf`, `office` and `inbox`) or set `MARKDOWN_OCR_GPU=1`, which also covers files dragged onto the shortcuts. It works on Windows through DirectML, which needs a different build of one package in the same Python environment:

~~~powershell
python -m pip uninstall -y onnxruntime
python -m pip install onnxruntime-directml
~~~

Do this again after reinstalling the converter with `".[ocr]"`, which puts the processor build back (`pip check` will then report `onnxruntime` as missing, which is expected). The card with the most memory of its own is used; set `MARKDOWN_OCR_GPU_CARD` to a number (0, 1, ...) to choose another. The first line of OCR output names the card. If there is no usable card, or it fails while reading, the conversion continues on the processor and says so. On the card OCR reads 16 lines at once instead of 6. Only OCR uses the card, so a whole conversion gains less than OCR alone, and on a few pages the difference hardly shows. The standalone program always uses the processor.

```sh
markdown-converter convert --gpu "lecture.pdf"
```

Activate that environment, or use its full executable path for later commands. The distribution is named local-markdown-converter; the command is markdown-converter and the import package is markdown_converter. It is installable locally and has not been published to a package index.

~~~powershell
markdown-converter convert "lecture.pdf" "notes.docx"
markdown-converter pdf "lecture.pdf" "output"
markdown-converter pages "output" 3 8-12
markdown-converter office "slides.pptx" "slides-output"
markdown-converter inbox "Convert Inbox" --watch
markdown-converter review "output" --vlm
markdown-converter merge "a.md" "output\enriched.md" --output "combined.md"
~~~

After installation, python -m markdown_converter exposes the same commands. Existing scripts and Windows drag-and-drop shortcuts still work. The convert command writes beside the source; pdf and office take an output folder. Use a fresh output folder for each run.

The bundled Windows Python has a restricted module search path; use the script shortcuts with that runtime, or install the package before using -m. LibreOffice is a separate, optional dependency: it makes Office review PDFs, gives the fullest reading of old .xls, .doc and .ppt files, and is required for .odt and .rtf. Its discovery code currently checks standard Windows installation directories. Packaging does not establish support on other operating systems.

## Browser test page

An experimental page converts Word, PowerPoint and Excel files (.docx, .pptx, .xlsx, .xlsm, .csv, .tsv) inside the visitor's browser. It runs the same Python modules as the command, through [Pyodide](https://pyodide.org); the file is not uploaded.

~~~powershell
python web/serve.py
~~~

Then open http://127.0.0.1:8765. `python web/serve.py --build` only writes web/dist, the folder a static host would serve. web/web_convert.py is the small adapter around `convert.convert_file`.

- The first visit downloads Python and two packages from cdn.jsdelivr.net, so it needs a connection.
- PDF and the older .doc, .xls, .odt and .rtf formats are not supported. Words in pictures are not read (no OCR), no review copy is rendered, pictures are not saved, and the check list is written at the top of the Markdown.
- serve.py sends a header that limits the converting worker to this server and the download site. A static host needs the same header on worker.js (see WORKER_POLICY in web/serve.py); without it the page still converts but that limit is absent.
- Tried only on small synthetic files in one Chromium-based browser. Large files, phones, Firefox and Safari are untested.

## Optional local VLM review

VLM review is off unless you ask for it, like an unticked checkbox. It sends only places the converter still flags, after native extraction and local OCR, to a vision model running in local [Ollama](https://ollama.com). Nothing leaves the computer.

~~~powershell
markdown-converter convert "lecture.pdf" --vlm
markdown-converter pdf "lecture.pdf" "output" --vlm
markdown-converter office "slides.pptx" "slides-output" --vlm --vlm-model qwen3.5:4b
markdown-converter review "output"          # list what would be sent; sends nothing
markdown-converter review "output" --vlm    # enrich an existing conversion without extracting again
~~~

- **What is sent.** Each flagged page, slide or check-list place is one task. A page flagged only for embedded pictures is sent as crops of those pictures with surrounding context; any other reason (diagrams, tables, formulas, reading order) sends the whole rendered page. A spreadsheet chart or a whole-document flag sends the rendered pages, up to --max-pages (default 8). Flags with no visual reference, such as formulas without saved results or truncated cell output, cannot be shown to a model and stay unresolved.
- **Output.** Original extraction files are never changed. The folder gets enriched.md (the extraction plus clearly labelled additions after the relevant page, slide or sheet, with unresolved places noted), vlm-review.json (model, settings, source location, input hashes, generated content, unresolved issues and timings for each task) and vlm-inputs/ (images rendered for review). Model output is marked as model-processed, never as human-verified, and a successful response does not establish completeness. Original warnings still apply.
- **Reliability.** Tasks run one at a time with progress; Ctrl+C cancels and keeps finished results (exit status 130). Each task has a 300-second limit (--vlm-timeout). If Ollama is unavailable, the model is missing or cannot read images, an answer is invalid or cut off, or a task times out, the conversion output and completed results are kept, the unresolved places are listed, and the command exits with status 1. Running review again repeats only unfinished tasks: results are reused only when the images, extracted context, model, settings and review instructions all match. --refresh reruns everything.
- **Models.** The default is qwen3.5:4b (or MARKDOWN_CONVERTER_VLM_MODEL). Models are never downloaded automatically; run ollama pull yourself. Model thinking stays on because, in testing, qwen3.5:4b with thinking off reported "nothing missing" for diagrams and formulas it could describe; --vlm-no-think is much faster but misses more. The context window defaults to 16,384 tokens (--vlm-context), since Ollama's 4,096-token default cut off answers.
- **Shared Ollama.** On the default local address, review signs in to the shared-server convention (a file named after the process in ~/.ollama/users) and uses the convention's ollama_service.py when found (set MARKDOWN_CONVERTER_OLLAMA_SERVICE to its folder). That helper starts Ollama if needed and stops it only when nobody else is signed in. Without the helper, review never starts or stops the server. Another address (--ollama-url or OLLAMA_HOST) is used as is.
- **Older folders.** Review needs the conversion.json written into new output folders. A folder made by an earlier version gets an error asking you to convert the original again.

The review code uses a provider interface (vlm.Provider), so a future cloud provider can receive the same tasks and return the same result structure. Only local Ollama is implemented.

## Merging Markdown files

~~~powershell
markdown-converter merge "week1.md" "week2 - PDF check\enriched.md" --output "course.md" --title "Course notes"
~~~

Inputs are merged in the order given. Choose exactly which files to include: first extractions, enriched files or a mixture. Merging never runs a VLM and never substitutes another version of a file. Each input gets a "Source N: file name" heading (--no-source-headings omits it) and a hidden provenance comment. Document content, labels and unresolved warnings are kept unchanged; nothing is summarized, deduplicated or rewritten.

Local images are copied into a companion folder named after the output (combined_assets/), with -2, -3 suffixes where names collide. Other relative links are rebased to the output's location, and links between merged inputs point inside the merged file. External links are kept. Each document's heading anchors, HTML ids, reference definitions and footnotes get a d1-, d2-, ... prefix, with explicit anchors inserted before headings, so documents cannot capture each other's links. Fenced and inline code is left alone. Missing linked files are reported. An existing output file or asset folder, or an output that names an input, is refused.

Indented code (including list-looking text), raw HTML pre/script/style/textarea blocks and comments are also left literal. Escaped link-like text is not rebased. The scanner is conservative, rather than a full Markdown parser. Heading anchors follow GitHub-style rules; setext (underlined) headings and renderer-specific anchor schemes are not namespaced.

## Logos and repeated images

The converter does **not** decide that an image is inconsequential. Candidates have an identical rendered image region and relative placement on at least three pages, occupy at most 2% of the page, sit in a narrow margin and do not overlap extractable text. A repeated warning can satisfy these rules too.

Candidates remain flagged by default. List them once each, with a preview and page numbers:

~~~powershell
markdown-converter pages "output" --decorations
~~~

Review each preview and an original page in context. If it is safe to ignore, rerun into a fresh folder with its full identifier:

~~~powershell
markdown-converter pdf "lecture.pdf" "output-reviewed" --ignore-decoration FULL_ID_FROM_LIST
~~~

Repeat --ignore-decoration for multiple reviewed candidates. Unknown identifiers are refused. The report records every exclusion. Other images and review reasons remain active. Approvals are supplied per run, not stored globally. Omit the option to review everything again.

This version covers embedded images, not vector logos or branding baked into a scanned page. Changed artwork, placement or slight rendering differences may yield separate candidates or none. Savings occur when an approved decoration was the only review reason; a page flagged for a formula or diagram still needs inspection. No accuracy or token-saving percentage has been measured on real documents.

## Files and output

- pdf_pipeline.py: callable `extract_pdf(source, output, *, ignore_decoration=(), ocr_pages=())`, OCR and page flags. It writes the same review files as the PDF command, prints its extraction summary and returns page records; model review remains a separate step.
- pages.py: prints unflagged text and lists flagged pages. For a flagged page it still prints the saved content its picture does not show (PDF annotations, form values and links; speaker notes, comments, slide links and hidden-slide marks). --decorations lists candidates.
- office.py: structured Word/PowerPoint pages and review PDF.
- convert.py and Convert to Markdown.cmd: conversion beside sources.
- inbox.py and Watch Inbox.cmd: inbox conversion and review tracking.
- conversion_metadata.py: shared conversion metadata and source hashes, independent of model review.
- vlm.py and ollama_signin.py: optional VLM review and the shared Ollama sign-in.
- ocr_guard.py: keeps the local OCR model from enlarging very thin pictures until memory runs out.
- pdfengine.py, pdftext.py, pdfgeometry.py: the converter's own PDF reading layer (text with positions and fonts, drawings, pictures, tables, rendering), built on pypdfium2, pdfplumber and pdfminer.six.
- merge.py: ordered Markdown merging.
- structure.py, decorations.py and sheets.py: extraction helpers.
- instructions/pdf-reading.md: page-by-page reading rules.
- tests/: synthetic documents with known answers. `tests/heldout_score.py` scores the converter on a local, never-committed set of real pages whose expected facts were written from the page pictures before any output was read; it reports recall per kind of content and the misses on pages that were not flagged for review.

PDF and structured Office output includes pages.json, extracted.md, report.json and conversion.json (what a later review needs: source path and hash, extraction file and units). Folders from convert include conversion.json with the check list when the folder is kept. Each structured page has page, text (only the page's own words), tables, flags, reasons, notes, ocr and markdown. text never holds the page heading, notes or flag messages.

Programs should test flag codes, never the wording of a reason. flags lists a page's codes: table, diagram, image, formula, scan, order, other, low_confidence and picture_text_left_out. A code is never renamed or removed; new ones may be added. flag_details holds one {code, page, message} for each reason, and reasons keeps the same messages for people to read (they may be reworded at any time). A code can appear in flags without a detail, for example order on a page read as columns. PDF report.json pages carry flags and flag_details too, each entry of the check list in conversion.json has a codes list, and conversion.json has schema_version 2 or higher when these fields are present (3 or higher for line positions and picture text). Diagram relationships are not inferred from pictures. On a formula page where the first extractor wrote table rows but no table was detected (and sometimes `(cid:N)` codes for symbols), the page's own text is used in reading order instead; the first extractor's reading stays beside the output as `page-N-first-reading.md` and the page is flagged. Every page with no table found, no hidden layer and at least ten words is also compared reading against reading (`cross_check.py`): each reading is counted for `(cid:N)` codes, long runs of table rows, words run together and math signs the page has but the reading lacks; the page's own text replaces the first reading (kept as `page-N-first-reading.md`) when it is better on one count and worse on none, and the page is flagged when each is better on something. Region-by-region choice inside a page is not done.

Each PDF and PowerPoint page record also has section, the headings in force at the end of that page, outermost first (an empty list when none are known), and sections, a list of every such heading path on the page: the one carried over from the pages before, then one for each bookmark that starts on it. Search sections to find a heading; a short section that ends on the page it starts on is only there. A heading at the very top of a page still has the carried-over one listed before it. For a PDF they come from its bookmarks, which are also listed in report.json (outline) and as a Contents list at the top of extracted.md. A PDF without bookmarks gets section names from the headings found on its pages (numbered headings, lines in larger type, and bold words such as Abstract or References; in a deck of pages wider than tall, the title of each slide), with no outline and no Contents list. These are a best reading: a heading can be missed or a large line taken for one. report.json section_source says which was used: bookmarks, headings or null. For PowerPoint they are the section name and the slide title. For Word they come from the bookmarks that LibreOffice makes from headings in the PDF copy. Spreadsheets have no page records; their Markdown already heads each sheet with its name.

note_items lists the same notes as {kind, text}, with kind speaker_notes, comment (including PDF annotations), link (including PDF link destinations), underlined, hidden_slide or other, so that nothing has to be read from the wording. Each table has an id (page 3, second table: p3-t2); rows[0] is its first row under the header. In converted Markdown, slide notes come under a "### Speaker notes:" heading. Spreadsheet tables already carry the sheet row numbers and column letters.

PDF and PowerPoint pages.json records also say where the output stands on the original page, so that a quoted line can be highlighted. page_size is the width and height in points of the page as shown, and boxes are [left, top, right, bottom] in the same units from the top left corner (multiply by the picture scale, 1.5 by default, for pixels of the saved page picture). lines lists {line, text, bbox, boxes}, where line counts from 0 in the page's markdown split at line breaks and boxes holds one box for each printed row of a wrapped line. table_row_boxes maps a table id to one box per row, header first, with null for a row that could not be placed. A line is matched to the page by its letters and digits, so a line that cannot be found well enough has no entry, and when the same words occur twice the match may be the other one. A page printed sideways is read after turning it upright, but its boxes and its saved picture stay as the page is shown. A slide stores a box for each shape, not for each line: PowerPoint entries have precision "shape" (the whole text box) or "row" (a table row, from the stored row heights), speaker notes have no box, and a shape with no stored size has none. Word has pages only through its PDF copy, so its boxes refer to that copy.

picture_text lists {kind, text, bbox} for words that belong to pictures: figure (labels of a drawn figure), ocr (read from a picture by local OCR, so only when the OCR extra is installed) and diagram (arrows and plain lines that join two worded boxes of a drawing, written as "A -> B", "A <-> B" or "A -- B"; connectors of a slide). Where pictures on a page were not read, the page has the picture_text_left_out flag. The reading is deliberately strict, so that charts and tables give none. A box must be outlined or filled and hold only a label of at most 20 words. A titled frame round such boxes, such as a screen of a wireframe, counts as a box, and a box in it is written as "Button (in Screen)" where that tells it apart. A connector is one straight stroke, up to four level and upright strokes, or, with an arrowhead, up to four curves. A line without an arrowhead must start and end on a box outline. Connectors that do not touch a box, block arrows, the words written beside a connector and diagrams that are pictures are not reported.

Words read from the pixels of a picture may be misread, and are marked in both outputs. In pages.json they are the picture_text entries with kind ocr (the other two kinds are copied from the file and drawing, not recognised from pixels). In the Markdown, each such block starts with a label line in square brackets that contains the word OCR, for example `[Local OCR from image region 1; verify against page]`; the block runs to the next label line or page heading. Within a picture block, a line is left out only when the page's own text already holds it at that same place, so a diagram label or table cell stays even when the same word occurs in the prose.

When a whole page was wanted read by OCR, its records also have ocr_status (read, not_run or failed), so an unread page can be told from a badly read one. With OCR, ocr_confidence holds the engine's own confidence: mean (weighted by letters), min_line, low_lines and lines. A mean under 0.9 (set MARKDOWN_OCR_CONFIDENCE to change it) adds the low_confidence flag. This is not a measure of accuracy and has not been calibrated against one; pictures inside a page that has its own text are not scored.

PDF output also includes decorations.json and a preview for each candidate. report.json records candidates, approvals and exclusions for each page. PDF pages.json records also include ignored_decorations and explanatory review-policy notes, so downstream consumers retain that provenance. Existing page fields retain their meanings.

PDF embedded attachments are listed by name and metadata on the first page, with a warning that their contents were not read; payloads are not opened or extracted. This saved information is printed even when the page requires visual review. Checkbox values carry checked/unchecked labels. Structurally repaired/damaged PDFs are rejected with a concise error instead of reporting a successful partial extraction, and so is a password-protected PDF without its password (see Password-protected PDFs).

PDF reading does not use PyMuPDF, which is licensed under the AGPL; the libraries it uses instead carry MIT, BSD or Apache licences. The tests still build their sample PDFs with PyMuPDF, so it is needed only to run them. Known differences from the PyMuPDF version: a line that mixes right-to-left and left-to-right text comes out split (the page is flagged), and pictures are rendered by a different engine, so OCR of a scan can read a few words differently.

PDFs with optional-content layers use the original page's visible native text, avoiding hidden text introduced by splitting pages. The letters of a right-to-left word are read in order; line breaks and spacing in right-to-left or mixed text can be wrong. Predominantly sideways text/vector pages without pictures are normalized for extraction; explicit vertical CJK runs are read down each column, from right to left. These paths retain layout warnings: mixed-direction columns, multilevel table headers, arbitrary fractions and complex table associations can remain unresolved. Original files are never rewritten.

Explicitly non-painted (render-mode-3) and wholly off-page PDF text is separated into labelled saved extras, rather than presented as visible body text. Searchable OCR layers are preserved there for review. White text is retained because it can be visible on a dark background, with a visibility warning. Validated native table grids supplement Markdown when its rows are missing; they remain labelled for review rather than treated as verified reconstructions.

PDF Markdown and structured notes also include supplemental source lines with small raised numeric text marked using <sup> and small lowered numeric text using <sub>; a script inside a script is nested (`e<sup>s·u<sub>i</sub></sup>`), a subscript and a power on one base come out as `x<sub>t−1</sub><sup>2</sup>`, and a bar or hat drawn over a letter is joined to it. Raised text needs native font flags, size and position to agree, except for a short run that extraction cut off from its line, which is judged by size and position; lowered text is judged by size and position only, since PDFs do not flag subscripts. A line is included only when a raised or lowered run contains a digit, or when a lowered run is one to three letters (`R<sub>X</sub>`); letter-only superscripts and longer lowered words stay flat. The empty set, which TeX draws as a slash over a zero and which extracts as `/0`, is written as ∅ when every `/0` on the page is such an overstrike. A small raised number standing alone before a slash and a number (a fraction typed inline) is written as plain `1/2`, not `<sup>1</sup>/2`; a power glued to a letter or bracket (`n<sup>2</sup>/2`) stays marked. A marked line also replaces its plain copy in the page body when that copy is found exactly once; other body text stays flat. Lines above detected vector fraction bars are omitted to avoid treating numerators as powers. Image or glyph-based bars may escape this check. These lines may be incomplete. Formula review flags remain.

Fractions drawn as text above and below a straight horizontal line are listed as (top)/(bottom) in a labelled section and flag the page as a possible formula. A wrong fraction is worse than a missing one, so a fraction is listed only when one line of digits, single letters and operators, with its powers and subscripts, sits centred right above the bar and another right below it, and nothing else is near: not text carrying on beside either part, a further number stacked above or below, a drawn grid, axis or second bar, a struck-through or root-covered bar, or a symbol or bracket that would be left out. Underlined text, table and column rules, section dividers, footnote rules, header and footer lines, overbars, column sums and diagrams are therefore left alone. The text before a fraction is kept only when it is plain. Three wider cases are also listed: words over words (`(distance)/(time)`, up to 60 characters a side) when an equals or other relation sign sits level with the bar right beside it; one level of nesting, a small fraction inside the top or bottom of a larger one (`((a)/(b) + 1)/(c)`), when both pass the same checks with the other's bar set aside; and a table cell that holds one fraction and nothing else, which is written as (top)/(bottom) in the table and flags the page. A side may also hold a square root (`(1)/(√γ<sub>t</sub>)`, a longer radicand in brackets after the sign) and letters with a bar, hat or tilde TeX draws over them, which are joined into one accented letter; a script inside a script (`e^{s·u_i}`) and a sum or product with its limits centred under or over the sign (`∑<sub>j</sub>`) are also read inside a side. Many real fractions are still not listed: long expressions, brackets drawn around parts, deeper nesting, fractions in sentences set in a different size, scans, and bars stored as pictures or font characters. A missing line does not mean a page has no fraction; a narrow table header over a number, a two-number sum without an operator or answer row, or an overbar set tightly between two lines can still read as a fraction. A fraction set as an exponent (the `e^{-(x-μ)²/2σ²}` of a normal density) is listed on its own as (top)/(bottom), without the base it belongs to; a power in the bottom row no longer hides it, and a base or sign of another size beside the bar no longer counts as text carrying on. Check every listed fraction against the page. Diagram connections are not reconstructed.

A scan whose text sits hidden under one full-page picture is read by local OCR from a 200 dpi drawing of the page, and each hidden line is also used when most of its words occur in that OCR; the layer is used only when its kept lines hold at least 70% of the OCR's words, otherwise the OCR alone is the body. The page is flagged, and the whole hidden text stays in the labelled extras. A ruled grid whose cell text differs slightly from the page's words (a word cut by a rule) is kept rather than rejected: each cell is refilled from the words inside its box, the page is flagged, and the table is accepted only when the readings differ by at most a tenth of the words, there are three or more rows, most cells are filled and the grid has three or more horizontal and two or more vertical rules. In native PDF tables written as Markdown, `&` stays `&`; only an ampersand that would start an entity is escaped, and `<` and `>` are. Tables set between horizontal rules with no vertical lines, whose cells run over several lines (a network architecture table with the row label halfway down each cell), are read by columns and rows: columns from the gaps between words, rows from the columns of one-line cells, such as the labels, and a cell that spans columns is kept whole. The page is then written from its own words with that table as Markdown, a cell's lines joined with `<br>`, the first extractor's reading saved as `page-N-first-reading.md`, and the page flagged. A table of figures with one printed line to a row, set between three or more horizontal rules, with three or more columns and two or more body rows, is read the same way when no other reader took it; it is added below the page's text, without rebuilding the page. Prose between rules, two columns of prose and tables of words are left to the other readers. A scan whose lines run up or down the page is turned upright before OCR (the engine reads sideways text almost as well as upright, so the turn it does not have to flip lines for is kept, then the better reading), a scan tilted by 0.8 to 25 degrees is straightened from the slope of lines of its OCR boxes and read again (kept only when it reads at least as confidently and comes out level), and one that reads weakly (under 88% mean confidence) is also tried upside down and turned only when that reads at least a quarter better; when the OCR engine reports that it flipped most lines itself, its lines are put back in top-to-bottom order (a page it flips but reads with high confidence is reordered without a second pass, and one it flips on prose may still be skipped for lack of lines); when its text forms three or more columns and three or more rows it is written as a table, including a plain table of one-line cells (one wordy label or description column at the left or right edge is allowed when the other columns are short or numeric; prose in columns and contents pages are not read as tables) (cells read below the usual confidence but at least 0.5 are kept inside such a table and counted in the page's flag); check headers, merged cells and values against the page. Only tables of that shape are read this way: tables with ruled sides, scans with fewer than three columns and tables with merged header rows are not. A table standing among a title, notes or prose is read from its own stretch of lines, with the other lines kept above and below it. When the grid stacks several printed rows of numbers in one cell (a dense table under headings that span columns), it is read again with one row for each printed line and columns taken from the number lines alone; the headings are then listed above the table and the page flag says to check which column each value is in. If that fails too, the page is left as plain OCR lines. When a page is rebuilt from its own text because the first extractor wrote false table rows, a run of four or more regular rows of that reading (same cell count of three or more, mostly filled, cells up to 30 characters, every word on the page, no `(cid:` code) is kept as a table after the rebuilt text and the page flagged. A looser run is also kept on stronger proof: two or more columns, cells up to 60 characters, at least 70% filled, at least 80% of rows with the common cell count, and at least 80% of rows whose words stand side by side in the page's own text; rows found only in the text sorted by position count only when some column is short (two words or fewer on average), so two columns of prose read across, or a formula split in two, are not kept.

TeX's large-symbol font has no Unicode map in most PDFs, so a display sum extracts as `X` or `(cid:88)`, a product as `Y` and big brackets as control codes. These are written as the real signs (∑, ∏, ∫, brackets) in the page text, and `(cid:N)` codes in the first reading are replaced on pages that use that font. Sums, products, integrals and the words lim, max, min, sup and inf whose limits are printed below and above the sign are listed in a labelled section as sign<sub>below</sub><sup>above</sup> with the rest of the line (`∑<sub>i=1</sub><sup>n</sup> x<sub>i</sub> = n x̄`), and flag the page. A limit must be one short line of smaller text centred on the sign; the rest of the line stops at anything it cannot read, such as a fraction the strict reading does not list. The listed line replaces its scattered pieces in the body only when each is a whole line found in one place. Limits set to the right of a sign, as in running text, are left to the superscript and subscript marking.

Two repairs apply to the page body. Lines holding two columns of prose that were read as a table are repeated one column at a time, and rows run on under a separately checked table are split off it.

A drawn bar chart (three or more filled bars of similar width on one base, standing on a shown scale: an axis line, a column of axis values or a value label over each bar; numbered step boxes and badges are not bars, whatever their heights; with their labels around them) gets a labelled section that lists its labels by kind instead of in one run: series from the legend, vertical axis values top to bottom, category labels left to right, value labels left to right, each value paired with its category and, where the bar colour matches a legend swatch, its series, and any other chart text. Captions and prose beside the chart stay out of the list, and the first extractor's text is kept. A picture of a chart that is read by OCR is sorted the same way when its labels form one (a column of aligned axis values plus a row of labels under them); short axis and value labels are accepted there at a lower OCR confidence (0.5) than other OCR lines (0.7), only when they form a chart. A grid of labels is read as a table, not a chart. Line charts, pies, scatter plots and horizontal bars are not sorted. The page is flagged to verify values.

Horizontal monospaced text can also produce labelled source excerpts in fenced blocks and structured notes when the same excerpt is not already present. Literal spaces are retained; leading spacing encoded as positioning is estimated using font advances and rounded to a character column. Original tab widths are unknown. Prose, font changes, large gaps and columns separate excerpts; ambiguous character grids and rotated text are omitted. These supplements remain available on flagged pages without clearing warnings or changing raw text. They do not reconstruct screenshot code, infer missing syntax or guarantee executable code. With OCR installed, a picture of code or a terminal in fixed-width type is separately written as a fenced block, line by line, with indentation and blank lines taken from where each line stands in the picture; closing brackets and list dashes the OCR passed over are read from the picture. The text is still an OCR reading and can hold wrong characters.

## Office files and the inbox

Code reads comments, notes, hidden content, formulas and chart data. Workbooks (.xlsx, .xlsm) are read by xlsx_reader.py: shared and rich-text strings, built-in and custom number formats (including the 1904 date system), shared formulas rebuilt for each cell, merged ranges, hidden sheets, rows and columns, notes, links (with their #location), drop-down rules, conditional-formatting ranges and workbook and sheet names. Values left under merged cells, formats whose meaning depends on Excel's language, impossible dates and other unreadable parts are kept and flagged. openpyxl is used only by the tests, to build sample workbooks. Content it cannot fully interpret, such as pictures or shape arrangements, is flagged in check.txt. LibreOffice makes review PDFs and reads old .xls files (without it, see below). CSV files may be UTF-8, UTF-16 with a byte-order mark, or Windows-1252, which is the fallback guess; text holding null characters is flagged. Timestamps keep their seconds and milliseconds.

Workbook print headers and footers keep odd/even/first-page source text, including Excel formatting and page-field codes. Fields are not evaluated and print layout is not reconstructed, so this content is flagged. Quoted/escaped percent signs, multiple percent operators, percent spacing/fill controls, multi-section percent formats, conditions, fractions, scientific notation and formats that split the digits with text retain the stored number and original format with an explicit warning instead of guessing their display. Other number formats, including accounting and currency ones, are shown as the spreadsheet shows them (thousands separators, decimals, signs, symbols); when that rounds the value or shows a negative only by colour, the stored value follows as `(exact …)`. Dates and times are shown in the cell's format (`31-Jan-25`, `3:05 PM`, `30:15`); when that leaves part of the value out (the year, the day, seconds) or a number-only date could be read as day/month or month/day, the full value follows as `(exact 2025-01-31)`. The region-dependent short date formats are shown as US English Excel shows them (`1/31/2025`). A date format that is not understood, or month names in another language, gives the ISO value. Up to 200,000 cells of each sheet are written; a larger sheet is cut there and flagged. PowerPoint text drawn by a slide layout or master (not its placeholders) is listed once after the slides. Literal cell and CSV text is escaped for Markdown/HTML; CR and CRLF in fields are normalized. Malformed quoted CSV records retain recoverable content and a parsing warning.

PowerPoint files (.pptx) are read straight from their XML by pptx_reader.py: titles, lists with their levels and numbers, tables, grouped shapes, links, equations, chart data, SmartArt text, comments and speaker notes. Strict Open XML presentations are not read; the converter reports this.

Word files are read straight from their XML by docx_reader.py. Headings come from paragraph styles; lists keep their nesting and the numbers or letters Word shows; footnotes and endnotes become Markdown footnotes (`[^1]`); equations become LaTeX between `$` signs (`$$` for display equations); links, link fields, pictures (with their descriptions), text boxes and accepted tracked insertions are kept; hidden text and tracked deletions are left out of the main text and listed by the extra reading. Characters that would otherwise turn into Markdown are escaped. Comments, headers, footers and other extras are read separately and listed after the main text. A table's first row becomes the Markdown header only when Word marks it as a header row; otherwise the header row is left empty. Letter and multi-level list labels (such as `a)` or `1.2.1`) are kept as text on bullet items, because Markdown numbered lists only count 1, 2, 3. Nested tables are flattened inside their cell and flagged. Symbols from old symbol fonts are converted where known, and unknown ones are shown as `[symbol …]` and flagged. Old .doc, .odt and .rtf files are converted to .docx by LibreOffice first and always flagged, with a review PDF of the original; equations in them may arrive as pictures.

Word tables keep a rectangular column grid when merged cells are flattened into Markdown. Covered positions are blank; merged, ragged and nested layouts retain table-specific visual-review warnings with a rendered reference when available.

Subscripts and superscripts are written as `<sub>` and `<sup>` tags in Word text, headers, footers and comments, and in PowerPoint slide text. The structured page text of the office command does not add them.

Watch Inbox.cmd watches a Convert Inbox folder on the Desktop and keeps To check.md, the list of flagged places to review later. A file that fails to convert is tried again: every one-off inbox run retries it, and the watcher retries after about 30 seconds, 2 minutes and 10 minutes, then waits until the file changes or the watcher is restarted. Marking the failure as checked with --done stops the retries. Each failed PDF or Office attempt can leave an extra check folder behind. The inbox folder also holds a small .inbox.lock file used to protect the list; leave it there. The existing Windows installation uses Python 3.13 with pip install -r requirements.txt; the .cmd files expect Python in a python folder beside them.

## Old Office files without LibreOffice

When LibreOffice is not installed, legacy_office.py reads .doc, .ppt and .xls itself (with olefile and xlrd). The conversion prints a note and flags the file, and no review PDF is made.

| Format | Kept | Lost |
| --- | --- | --- |
| .xls | Every sheet's saved values, number formats, merged cells, hidden sheets, rows and columns, notes, links | Formulas (only their results), charts, pictures, text boxes, drop-down rules, conditional formatting, names |
| .doc (Word 97 or later) | Text, heading styles, simple tables, footnotes, endnotes, comments; headers and text boxes are read too but not yet tested | List numbers, pictures, equations, layout, character formatting, merged-cell shape |
| .ppt | Slide text in slide order, titles, speaker notes, hidden-slide marks | Pictures, table grids, charts, SmartArt layout, reading order |

Password-protected, damaged and Word 95 or older files are refused with a message. .odt and .rtf still need LibreOffice. These readers are tested on files written by LibreOffice. The .doc reader also matched LibreOffice word for word on three other .doc files of unrecorded origin. Files known to be saved by Microsoft Office are not yet tested.

## Limits

Standalone pictures process up to 100 frames, with any remaining frames explicitly reported. OCR failures or empty results remain flagged, and a successful OCR call does not verify diagrams, layout or handwriting. Original textual image metadata is retained where available. Image review references use normalized PNG copies; originals remain unchanged.

Fallback text files use BOM-marked UTF-8/16/32 or UTF-8 first, followed by an explicitly warned Windows-1252 guess. Declared HTML encodings are used when valid. Basic Presentation MathML fractions, powers, subscripts, roots and fences become LaTeX; unsupported MathML retains its XML with a warning. Explicitly hidden HTML text is separated from the visible body; external CSS can still affect visibility. Invalid EPUB containers, and .ppt files that are not real PowerPoint files, are rejected.

Malformed page/review metadata is rejected with an actionable message and nonzero status before model review. Flags are heuristics and do not guarantee completeness. Formulas can extract incorrectly. Handwriting and complex diagrams remain unreliable. Tables and reading order are best effort. Savings can be small when most pages require visual review.

VLM additions can be wrong. In live testing on an 8 GB laptop GPU, qwen3.5:4b took about 20 seconds to 3 minutes per task. It transcribed fractions and chart axes correctly, but on a large entity-relationship diagram it got 3 of 10 relationships wrong (wrong entities or reversed cardinality) and placed an attribute on the wrong item, and it swapped decision branches in a handwritten flowchart. It sometimes repeats text that was already extracted, and for workbooks without saved formula results it can report values LibreOffice calculated while rendering. Check additions against the original before relying on them.

## Automated tests

The Tests workflow in .github/workflows/tests.yml uses one Windows Server 2022 job with Python 3.13. It installs LibreOffice, builds and installs the wheel, verifies local OCR initialization, runs all the regression scripts and checks the installed command outside the checkout.

It runs for relevant code/configuration pushes and pull requests to main, or by manual dispatch. It has a 20-minute job timeout, cancels superseded runs on the same branch, uses a read-only repository token, and uploads no artifacts or dependency caches. No scheduled runs or model APIs are used; VLM checks use a fake local Ollama service.

Hosted execution is disabled unless the repository variable AUTOMATED_TESTS_ENABLED equals true. Before enabling it, verify the repository owner's remaining Actions allowance and set a zero-paid-spending budget with the hard-stop option enabled in account billing. The repository variable is an execution switch, not a billing limit; billing controls must be configured separately.

Run the same checks locally:

~~~powershell
python tests/run_checks.py
python tests/run_checks.py --wheel dist/local_markdown_converter-0.1.0-py3-none-any.whl --installed
~~~

The second command expects the wheel already installed into the current environment, rather than an editable source installation. If the console command is not on PATH, supply --cli with its full executable path. Each check gets an isolated scratch folder; output and the exit-code summary are saved beneath tmp/checks-*. A failure or timeout makes the overall command fail. The runner continues after ordinary failures and terminates the owned process tree on timeout; it stops if that cleanup cannot be confirmed.

## Development and checks

From an environment containing the dependencies, plus PyMuPDF to build the sample PDFs (`pip install pymupdf==2.2`):

~~~powershell
python tests/inbox_checks.py
python tests/saved_content_checks.py
python tests/bug_checks.py
python tests/flag_checks.py
python tests/structure_checks.py
python tests/false_table_checks.py
python tests/word_table_checks.py
python tests/script_checks.py
python tests/superscript_checks.py
python tests/pdf_layout_checks.py
python tests/fraction_checks.py
python tests/chart_label_checks.py
python tests/formula_checks.py
python tests/ligature_checks.py
python tests/indentation_checks.py
python tests/logo_checks.py
python tests/package_checks.py
python tests/word_reader_checks.py
python tests/xlsx_reader_checks.py
python tests/pptx_reader_checks.py
python tests/vlm_checks.py
python tests/merge_checks.py
python tests/refactor_checks.py
python tests/web_checks.py
python tests/pdf_adversarial_checks.py
python tests/sheet_adversarial_checks.py
python tests/surface_adversarial_checks.py
python tests/fallback_adversarial_checks.py
python -m pip wheel --no-deps --wheel-dir dist .
python tests/package_checks.py dist/local_markdown_converter-0.1.0-py3-none-any.whl
~~~

Synthetic logo checks do not establish classification quality on real documents. See [ROADMAP.md](../ROADMAP.md) for remaining validation and future hosting considerations.

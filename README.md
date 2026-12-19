# Markdown Everything

Converts documents to Markdown on your own computer and flags what may have been lost, so you only need to check those places against the original.

## What it reads

- **PDF:** page by page, with optional local OCR for scans.
- **Word, PowerPoint and spreadsheets:** text, tables, comments, notes, formulas and hidden content.
- **Pictures:** optional local OCR (PNG, JPEG, GIF, TIFF, BMP, WebP).

## Install

Needs Python 3.11 to 3.14 (tested on 3.13, on Windows). [LibreOffice](https://www.libreoffice.org) is optional: it makes Office review copies, reads old `.doc`, `.ppt` and `.xls` files most fully (without it they are [read with less detail](docs/guide.md#old-office-files-without-libreoffice)) and is required for `.odt` and `.rtf`.

~~~powershell
git clone https://github.com/DGDGDGDGDGDGDGGDG/markdown-everything.git
cd markdown-everything
python -m venv .venv
.\.venv\Scripts\python -m pip install ".[ocr]"
.\.venv\Scripts\Activate.ps1
~~~

`[ocr]` adds the OCR engine that reads scans and words in pictures (RapidOCR 3.10 with the PP-OCRv6 small models, about 31 MB, bundled in the package; Apache 2.0). A plain `pip install .` leaves it out: everything else still works, and each scan or picture that was not read is marked and flagged. For harder scans, an optional larger model (PP-OCRv6 medium, about 140 MB) re-reads each scanned page when its files are present; set `MARKDOWN_OCR_MEDIUM=1` once to download them (`0` turns it off). It is several times slower. On 17 scanned test pages (12 from set 5, 5 from set 4) it found 13 more of 314 facts than the small model alone (11 on set 5; the 2 on set 4 are within noise); both sets were used for tuning, so this is not an estimate for new documents. If the download fails (for example offline) it is not tried again in that run.

To build a one-file Windows program that needs no Python, see [the guide](docs/guide.md#standalone-windows-program).

## How accurate it is

On held-out real pages with known answers (English only), main reads 900 of 1114 facts (81%): set 3 111/140, set 4 460/560, set 5 329/414, measured with the OCR extra installed and no miss on an unflagged page. All three sets were used for fixes, so this is not an estimate for new documents; a fresh set is needed for that. Weakest: formulas and fractions, forms, charts and degraded scans. Details in `status.md` and `ROADMAP.md`.

## Use

The command is `markdown-converter`.

~~~powershell
markdown-converter convert "notes.docx"           # writes Markdown beside the file
markdown-converter pdf "lecture.pdf" "output"     # page-by-page output in a new folder
markdown-converter pages "output" 3 8-12          # read pages and see which are flagged
~~~

`office` and `inbox` handle structured Office output and a watched folder.

## Check flagged content

A flag means a page or item (a diagram, formula, table, scan and so on) may be incomplete or wrong. Compare it with the original. Flags can miss things, so also check anything important.

Add `--vlm` to have a vision model running locally in [Ollama](https://ollama.com) review flagged places. It is off by default, and its answers can be wrong too.

## More

- [Full guide](docs/guide.md): all commands, options, output files, limits and tests.
- [Roadmap](ROADMAP.md) and [status](status.md).

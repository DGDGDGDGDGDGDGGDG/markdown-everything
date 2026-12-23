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

On held-out real pages with known answers (English only), the headline is born-digital pages only (scans excluded), measured with OCR off: 712 of 754 facts (94.4%) on sets 3 to 5 on main after PRs 34 to 37 and the table-quality change, and 320 of 371 (86%) on the born-digital pages of set 6, which was scored once at 284/371 before PRs 34 to 37 and has been a development set since. Latest whole-set totals with OCR off (20 December 2026): set 3 88/140, set 4 490/560, set 5 215/414, set 6 408/612, set 7 569/607, set 8 780/841, set 9 537/559, set 10 814/867; scans count as misses without OCR. With the OCR extra installed more chart and diagram labels are read, so say which was used. Sets 3 to 6 were all used for fixes, so these are not estimates for new documents; a fresh set (7, frozen) is needed for that. Table quality is also counted by `tests/table_quality.py` (empty or sparse rows, words cut over two cells, merged cells; report only). The stricter line-end hyphen scoring (next paragraph in `status.md`) costs one fact. Weakest: formulas and fractions, forms, charts and degraded scans. Details in `status.md` and `ROADMAP.md`. For formulas alone there is a quick set (dev and fresh parts, under a minute with OCR off) described in `ROADMAP.md`.

## Use

The command is `markdown-converter`.

~~~powershell
markdown-converter convert "notes.docx"           # writes Markdown beside the file
markdown-converter pdf "lecture.pdf" "output"     # page-by-page output in a new folder
markdown-converter pages "output" 3 8-12          # read pages and see which are flagged
~~~

`office` and `inbox` handle structured Office output and a watched folder.

## MCP server for agents

An optional local server lets an agent use the converter through three tools instead of written instructions.

~~~powershell
.\.venv\Scripts\python -m pip install ".[mcp]"
.\.venv\Scripts\markdown-converter mcp --allow "C:\path\to\documents"
~~~

The server talks over standard input and output, so an MCP client starts it itself: give the client the full path of `markdown-converter.exe` with the arguments `mcp --allow <folder>`. It opens no network port. Repeat `--allow` for more folders.

| Tool | Input | Returns |
| --- | --- | --- |
| `convert` | full file path | A document id, the page count, the flagged pages and why. For a spreadsheet, the Markdown file's path and the checks |
| `read_pages` | document id, pages such as `3 8-12` | Text of unflagged pages. Flagged pages give only what their picture does not show, unless `include_flagged_text` is set |
| `view_page` | document id, page, optional section 1 to 4 | The page picture, or one of four overlapping zoomed quarters for small print |

- It reads PDF, Word, PowerPoint and spreadsheet files. Paths are resolved first, so a link inside an allowed folder cannot lead outside it. A hard link is an ordinary file to Windows and is not detected.
- Each file is copied to a temporary folder and converted there. Nothing is changed or written beside the original. The temporary folder is removed when the server stops normally.
- A changed file is converted again the next time `convert` is called. Long results stop at a page boundary and name the next pages.
- Word and PowerPoint need LibreOffice, which makes the pages. For Word, the pages are read from that copy, so hidden text and tracked deletions that are not printed are not returned.
- The standalone Windows program does not include the server.

## Check flagged content

A flag means a page or item (a diagram, formula, table, scan and so on) may be incomplete or wrong. Compare it with the original. Flags can miss things, so also check anything important.

Add `--vlm` to have a vision model running locally in [Ollama](https://ollama.com) review flagged places. It is off by default, and its answers can be wrong too.

## More

- [Full guide](docs/guide.md): all commands, options, output files, limits and tests.
- [Roadmap](ROADMAP.md) and [status](status.md).

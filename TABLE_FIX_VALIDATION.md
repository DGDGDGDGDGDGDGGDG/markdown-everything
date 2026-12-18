# Table fixes: validation on 17 December 2026

## Word table alignment

The DOCX-to-HTML stage retained rowspans, but the HTML-to-Markdown stage omitted their occupied positions on later rows. This shifted Actor/System and Core goal data into the wrong columns.

The converter now expands spans into a rectangular grid before Markdown conversion. Text remains at the merged cell's origin, with blank covered positions. Merged, ragged/invalid and nested tables receive explicit table-specific review warnings. An error in this normalization cannot silently fall back to the previous DOCX converter.

Two complete real DOCX copies were converted:

| File | Tables | Source rows checked | Result |
| --- | ---: | ---: | --- |
| Real template document | 1 | 9 | Correct source column positions and per-cell word sequences |
| Real multi-table document | 4 | 52 | Correct source column positions and per-cell word sequences |

Every output row was compared with the original OOXML cells, expanding `gridSpan` and retaining vertical-merge continuation cells. Comparisons checked column counts and ordered word tokens within each cell; they do not establish character-perfect punctuation or visual fidelity. Actor/System rows and Core goal continuations no longer shift left. Relevant reference pages were also visually inspected. Review flags point to existing rendered PDFs, and source copies are unchanged.

## False PDF tables

One slide in a real deck has inline highlight boxes around nouns. The Markdown extractor treated these as table cells even though the independent table detector found no table.

The pipeline now recognizes this limited combination and reconstructs prose in geometric reading order before adding OCR and saved annotations. It retains a visual-review warning. Adjacent styled runs are joined without joining across wide column gutters.

The real slide was visually inspected. All three damaged sentences now remain complete in Markdown. There are no false pipe tables on that page.

All six previous PDF benchmark excerpts were reconverted: three slide decks, a lab sheet, a formula sheet and a solutions document (17 pages total). Comparison of structured `text`, `tables`, `markdown` and `ocr` against the prior frozen outputs found only the intended Markdown change on that slide. The genuine statistics table remained unchanged. This checks regressions against prior output, not full correctness of all extracted content.

## Checks and artifacts

- New `tests/word_table_checks.py`: merged-cell positions, combined spans, ragged/invalid layouts, nested tables, ordinary tables and failure propagation.
- New `tests/false_table_checks.py`: highlighted sentences remain prose; a genuine shaded grid remains a table.
- Existing checks passed: structure 13/13, bug 6/6, format/flag cases 27/27.
- Task-only release, excluding concurrent edits: all seven Word checks, false-table checks and structure 13/13 passed again. Primary Markdown for both real Word documents matches the previously validated output; that slide's text, tables, Markdown and OCR match the repaired real-page output.
- Scratch outputs and comparison records: `tmp/table-fixes-20261217/`; original benchmark/reference material: `tmp/real-benchmark-20261217/`. Scratch is ignored by Git and may not persist.
- Concurrent opacity and superscript changes in the shared tree are separate work. This task uses an isolated release for final checks, installation and staging. Consult `status.md` for final installation and publication outcomes.

## Remaining limits

Markdown does not retain merged-cell geometry. Upstream omitted Word grid positions are not generally reconstructed. False-table repair is conservative and does not handle every mixed page layout. Formulas, diagram relationships, exact OCR identifiers and code indentation retain the previously documented limitations. No original documents or rendered references are included in the commit.

# Font-relative indentation validation

## Result

Selected pages from real slide and lab-sheet PDFs support an additive monospaced source supplement. The original extraction already preserved literal-space examples correctly; those are controls, not accuracy improvements. Positional indentation in a SQL example and two form-configuration examples was missing from the baseline representation and is now retained in labelled fenced excerpts.

Leading whitespace is estimated by rounding physical offsets to font-relative character columns. Original tab widths are unknown, so this is preservation of visible relative indentation, not recovery of an original source file or a guarantee of executable code.

## Real-document scope

Twelve selected original pages were visually inspected after fresh page-by-page preparation:

| Document | PDF page numbers (1-based) | Purpose |
| --- | --- | --- |
| Slide deck A | 8, 9, 10, 16, 32 | Native monospaced text, prose, diagram and screenshot controls |
| Slide deck A | 38, 44, 53 | Position-encoded SQL indentation |
| Lab sheet A | 3, 8, 14 | Folder trees and a 37-line Python data example already preserved by baseline |
| Lab sheet B | 7 | Position-encoded country choices and widget settings |

PDF page numbers differ from printed slide numbers. Selection was purposive. Font and coordinate inventories across additional files helped identify candidate pages but do not constitute visual review or an accuracy audit of those files.

### Confirmed improvement

- Deck A page 38: seven SQL lines now retain their visible column indentation in a source supplement. The baseline did not contain this indented excerpt.
- Lab sheet B page 7: an eight-line country-choice list and four-line widget dictionary now retain their indented bodies. Neither indented excerpt was present in the baseline.
- Deck A page 32 also gains a two-line spatial SQL excerpt within a diagram. This preserves text positioning; it does not recover the diagram's relationships and is not counted as a programming-accuracy improvement.
- The five lab sheet A excerpts, including the 37-line data example, were already present correctly. They are not duplicated. This corrected an initial hypothesis that they needed repair.
- Ambiguous deck A page 8 positioning and the SQL examples on pages 44 and 53 remain unsupported by the conservative character-grid checks. Screenshot code remains outside this native-text improvement.

## Implementation

`structure.indented_source_blocks` uses measured character advances for horizontal, consistently monospaced regions. It retains literal spaces, handles separate whitespace-only runs emitted before tab-positioned content, and splits at prose, font changes, large gaps and columns. Ambiguous grids, overlapping character positions, rotations and excessively wide output are refused. Leading offsets within 0.35 character of a column may be rounded; intra-line glyph positions must remain within 0.2 character of the measured grid.

`pdf_pipeline.py` adds only excerpts absent from the existing Markdown, uses a fence longer than any contained backtick run, and copies the labelled excerpts into structured notes. The generic page-layout view is unchanged. Raw structured text, tables, OCR and review warnings keep their existing meanings. Supplements are available even on flagged pages.

## Verification and limits

- The initial twelve-script source regression run passed. Focused indentation, structure and bug checks passed again after refining whitespace-run handling. The final indentation suite also exercises actual PDF conversion and fence safety.
- Fresh before/after conversions cover the twelve selected pages. Raw `text`, `tables`, `flags`, `reasons`, `ocr` and reviewed-decoration identifiers match for every page. Original input hashes remain unchanged.
- The real examples informed development, so these are development checks, not an untouched accuracy benchmark. No whole-document accuracy percentage, OCR improvement or formula improvement is claimed.
- The synthetic suite covers literal and position-only 4/8-space indentation at 8, 12 and 24 points, directory trees, proportional text, rotation, ambiguous half-column shifts, prose interruptions, separate columns and whitespace-only runs.
- Mixed font weights/families, proportional-font code, irregular tabs, ambiguous grids, lost glyphs, screenshots and code continued between pages may remain incomplete or be omitted. Existing visual-review warnings remain authoritative.
- Source work preserved the independently completed callable-PDF refactor. No model was called, no dependency was downloaded for this change, and no original document was modified.
- Installed both standalone and packaged copies of the two changed modules with backups and SHA-256 verification. Installed standalone and module CLI outputs matched validated source page records exactly on the four positioned-example pages. All four deployed hashes matched source. Package checks passed three tests with one optional wheel-content check skipped; no new wheel was built, so older build artifacts predate this change.

Raw source paths, manifests, page renders, prototypes and per-page comparisons stay local in ignored `tmp/font-layout-validation/`. Key evidence is `final-comparison.json`, `positioned-comparison.json`, the two source manifests and `final-validation-2.log`. The aggregate regression log is `tmp/checks-erydlze4/summary.json`.

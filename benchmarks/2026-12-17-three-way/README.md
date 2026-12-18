# Real-file converter comparison

Measured on 17 December 2026 using the same source excerpts and fixed semantic checks. A pass requires content and its relevant relationships to survive in text; conversion completion, review warnings and image placeholders do not count as content passes.

| Configuration | Original PDF checks | Additional page checks | Word and CSV checks |
| --- | --- | --- | --- |
| Starting converter | 58/68 (85.3%) | 9/12 (75.0%) | 20/20 |
| PyMuPDF4LLM 2.2 defaults | 59/68 (86.8%) | 10/12 (83.3%) | Unsupported |
| Docling 2.159.1 defaults | 58/68 (85.3%) | 9/12 (75.0%) | 20/20 |
| Improved converter | 60/68 (88.2%) | 10/12 (83.3%) | 20/20 |

The original set comprised six local PDFs with 17 selected pages, two complete Word documents with selected facts audited, and one small CSV. The additional set comprised three predetermined pages with 12 expectations frozen from original visuals before extraction output was inspected. Those pages also informed the final safeguard, so they are development validation rather than an untouched final test set.

The improvement preserves native superscript source lines, recovering the variance expression's squared coefficient, a negative exponent in a quiz answer and a fourth power on an additional page. Raw structured text remains unannotated. An initial candidate confused fraction numerators with superscripts and was rejected; horizontal vector strokes and thin rectangles now suppress ambiguous supplemental lines. Image or glyph-based bars can escape this safeguard, and source lines may be incomplete. Formula review warnings remain.

The improved converter leads by one check over PyMuPDF4LLM on the original PDFs and ties it on the additional set. This small purposive sample does not establish general document accuracy or a universal winner. Fractions, radical scope, diagram connections, screenshot identifiers and numerical-table layout remain weak areas.

Docling used cached models with its default pipeline. Its optional formula enrichment was not evaluated because the model was absent. PyMuPDF4LLM used default layout processing and automatic OCR. No new models were downloaded. Concurrent execution makes timings unsuitable for a speed ranking.

Six regression suites passed, covering structured output, page reading and errors, format flags, highlighted prose, merged Word tables and superscript safeguards. Installed-copy checks confirmed source hashes, explicit exponent preservation, retained formula flags, unannotated raw text and matching page-record/Markdown content.

Detailed per-check judgments, original files, rendered pages, machine-specific manifests, snapshots and execution scripts are retained locally. They are deliberately excluded from this published summary.

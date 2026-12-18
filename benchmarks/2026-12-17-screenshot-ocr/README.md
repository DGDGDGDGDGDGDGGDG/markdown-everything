# Local screenshot OCR experiment

## Outcome

Umi-OCR 2.1.5 did not demonstrate a substantial character-recognition improvement over the current RapidOCR on the selected code and API screenshots. Its code-layout postprocessor restored six expected Python indentation offsets at one render scale, but gave six spaces instead of four at the larger scale. Neither engine recovered reliable complete code or JSON.

This is a two-example development experiment, not a general accuracy ranking or a statistical significance test. Further REA analysis was not run: the proposed requirement of a clearly better application has not been met for recognition.

## Scope and method

- Slide deck A, PDF page 10: Python class/main example, nine nonblank reference lines. Pages 9 and 16 were also prepared and viewed as context; they were not scored.
- Lab sheet C, PDF page 4: the visible beginning of a Postman JSON response, eight reference lines. The screenshot stops after the first object's trailing comma; missing off-screen content was not expected.
- Created fresh PDF excerpts, ran the installed page-by-page preparation pipeline and page reader, and viewed every prepared original page. The lab's small print was also inspected in four overlapping enlarged sections. Original document SHA-256 hashes were unchanged after testing.
- Manually selected code/body crops excluded line-number gutters and unrelated interface text. Each crop was rendered at 2x and 4x page scale. These are two renderings of each example, not four independent examples. Cropping and scale selection are part of this development experiment.
- Compared identical PNG inputs through the current installed RapidOCR package and the Paddle engine shipped in the official portable Umi-OCR 2.1.5 Windows release. Both bundled English and Simplified Chinese configurations use PP-OCR v3 models. Paddle settings: side limit 960, four CPU threads, acceleration enabled, angle classification disabled.
- Invoked Umi's shipped engine wrapper and unmodified `SingleCode` layout class directly, without launching its graphical interface. Also fed RapidOCR boxes through that layout class to separate recognition from formatting. This tests application components; interactive capture, clipboard handling and default graphical settings were not tested.
- All recognition ran locally. Only public software was downloaded. No source documents, screenshots or extracted content were uploaded. No converter source, installed scripts or model-review settings changed.

## Character results

The metric is Levenshtein insertions, deletions and substitutions after removing all whitespace, retaining letter case and exact punctuation. Lower is better. Whitespace is assessed separately; removing it here can conceal internal word-space errors and does not establish valid syntax.

| Input | Reference characters | Current RapidOCR edits | Umi Paddle English edits | Umi Paddle Chinese edits |
| --- | ---: | ---: | ---: | ---: |
| Slide code, 2x | 132 | 18 | 25 | 17 |
| Slide code, 4x | 132 | 18 | 28 | 21 |
| Lab response, 2x | 92 | 8 | 10 | 8 |
| Lab response, 4x | 92 | 6 | 10 | 12 |
| Total across correlated renderings | 448 | 50 | 73 | 58 |

The Chinese model's one-edit advantage on the smaller slide crop did not persist at the larger scale. The English model was worse on every scored image. All outputs retained meaningful errors such as case changes, missing delimiters, lost underscores or confused identifiers.

The tight lab crop let current RapidOCR read `B001` correctly at both scales. Umi's Chinese configuration read it correctly at 2x but returned `Boo1` at 4x; its English configuration returned `BO01` at 4x. This suggests crop/preprocessing sensitivity deserves attention before changing engines. It does not establish that cropping fixes other identifiers or the full-page converter.

## Indentation results

The slide reference has six lines beginning at a four-space offset. The converter's current plain line join preserves none of these leading offsets. Applying Umi's layout class to the same RapidOCR boxes restored all six at 2x, isolating a formatting benefit without changing recognition. With Paddle boxes, the class produced four spaces at 2x and six spaces at 4x. Some surrounding text was still joined incorrectly; recognition and valid syntax did not follow from correct leading offsets.

Source inspection explains the limit: Umi estimates two-space units from average detected text-box height, rather than measuring monospaced glyph advance. It also fills internal gaps using text-box height. This is a useful comparison mechanism, but it does not recover original tabs, guarantee spaces or supply a recognition fix. The lab response did not retain reliable bracket/brace recognition or indentation.

## Other candidates and next experiment

[Text Grab](https://github.com/TheJoeFin/Text-Grab) was researched, not executed. Its code editor mode alone is not evidence of accurate screenshot transcription. Its special on-device Windows recognition option has additional hardware/distribution requirements.

[Capture2Text](https://capture2text.sourceforge.net/) offers a local CLI and configurable preprocessing. Two attempts to retrieve the official 4.6.3 ZIP, including a SourceForge mirror, returned HTML rather than a valid archive. It was not run and has no score here.

The next bounded experiment should compare another engine on these frozen crops and additional unseen examples, while separately testing crop boundaries and preprocessing. A future screenshot supplement should preserve raw OCR, mark estimated spacing, retain visual-review warnings and refuse to imply executable code. REA becomes useful once a reproducible improvement identifies a specific application component worth investigating.

## Evidence and maintenance

Local-only material is in ignored `tmp/screenshot-ocr-20261217/`: `prepare.py`, original-page renders and zooms, `manifest.json`, `truth.json`, `compare.py`, raw engine outputs, `score.py`, `scores.json`, `tool-hashes.json` and portable downloads. The reference was fixed before recognition outputs were inspected. The downloaded archive and selected component hashes are recorded locally; a local hash is not an independent publisher signature.

No production regression suite was run because converter behavior did not change. Successful checks were fresh preparation, all selected-page visual review, twelve image/engine comparisons, four RapidOCR-box layout comparisons, deterministic scoring and original-file hash verification. README reviewed: setup, commands and output behavior are unchanged, so no usage edit was needed.

Official candidate sources: [Umi-OCR feature documentation](https://github.com/hiroi-sora/Umi-OCR), [pinned release](https://github.com/hiroi-sora/Umi-OCR/releases/tag/v2.1.5), [code-layout implementation](https://github.com/hiroi-sora/Umi-OCR/blob/v2.1.5/UmiOCR-data/py_src/ocr/tbpu/parser_single_code.py).

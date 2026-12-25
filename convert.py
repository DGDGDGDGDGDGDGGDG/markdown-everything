import argparse
import codecs
import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote

PIPELINE = Path(__file__).with_name('pdf_pipeline.py')
sys.path.insert(0, str(PIPELINE.parent))  # bundled Python does not add this
from flagcodes import coded
LEGACY_WORD = ('.doc', '.odt', '.rtf')  # read as .docx copies made by LibreOffice
STRUCTURED = ('.docx', *LEGACY_WORD, '.pptx', '.ppt', '.xlsx', '.xlsm', '.xls', '.csv', '.tsv')
RASTER = ('.png', '.jpg', '.jpeg', '.gif', '.tif', '.tiff', '.bmp', '.webp')
TEXT = ('.txt', '.md', '.markdown', '.json', '.xml', '.html', '.htm', '.xhtml', '.svg', '.ics')
_image_engine = None


def unused(path):
    if not path.exists():
        return path
    for number in range(2, 10000):
        candidate = path.with_name(f'{path.stem} ({number}){path.suffix}')
        if not candidate.exists():
            return candidate
    raise RuntimeError('Could not find an available output filename.')


def new_folder(source):
    base = f'{source.stem} - PDF check'
    for number in range(1, 10000):
        folder = source.with_name(base if number == 1 else f'{base} ({number})')
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise RuntimeError('Could not find an available output folder name.')


def convert_pdf(source, ocr_pages=(), password=None, pictures=None, jobs=1):
    import pdfengine  # the PDF reader, which the browser page does without
    folder = new_folder(source)
    try:
        from pdf_pipeline import extract_pdf
        extract_pdf(source, folder, ocr_pages=ocr_pages, password=password, jobs=jobs, **(pictures or {}))
    except Exception as exc:
        if not any(folder.iterdir()):
            folder.rmdir()
        if isinstance(exc, pdfengine.PasswordError) or str(exc).startswith('Invalid page or range'):
            raise
        raise RuntimeError(f'The PDF workflow failed: {exc}') from exc

    pages = json.loads((folder / 'report.json').read_text(encoding='utf-8'))['pages']
    flags = [{'where': f"Page {p['page']}", 'reason': '; '.join(p['reasons']), 'view': p['image'],
              'codes': list(dict.fromkeys(d['code'] for d in p['flag_details']))}
             for p in pages if p['reasons']]
    text = (folder / 'extracted.md').read_text(encoding='utf-8')
    return text, folder, flags


def convert_structured(source):
    """Word, PowerPoint and spreadsheets: read from the file's own structure."""
    import office
    import sheets

    suffix = source.suffix.casefold()
    reader = office if suffix in ('.docx', '.pptx', '.ppt', *LEGACY_WORD) else sheets
    folder = new_folder(source)
    if suffix == '.docx':
        import docx_reader
        with tempfile.TemporaryDirectory() as tmp:
            copy = docx_reader.transitional_copy(source, tmp)  # Strict Open XML files only
            text, flags = office.convert(copy or source, folder)
        return text, folder, flags
    if suffix in ('.doc', '.ppt') and not office.find_libreoffice():
        import legacy_office
        try:
            text, flags = (legacy_office.read_doc if suffix == '.doc' else legacy_office.read_ppt)(source)
        except Exception:
            folder.rmdir()
            raise
        return text, folder, flags
    if suffix not in (*LEGACY_WORD, '.ppt'):
        try:
            text, flags = reader.convert(source, folder)
        except Exception:
            if not any(folder.iterdir()):
                folder.rmdir()
            raise
        return text, folder, flags
    newer = '.pptx' if suffix == '.ppt' else '.docx'
    try:
        if suffix == '.ppt':  # LibreOffice would open any text file renamed .ppt
            import legacy_office
            legacy_office.open_ole(source).close()
        with tempfile.TemporaryDirectory() as tmp:
            copy = office.to_pptx(source, Path(tmp)) if suffix == '.ppt' else office.to_docx(source, Path(tmp))
            text, flags = office.convert(copy, folder)
    except Exception:
        if not any(folder.iterdir()):
            folder.rmdir()
        raise
    # Review copy of the original itself; it replaces any made from the .docx copy.
    view = office.render(source, folder)
    if not view:
        for item in flags:
            if (item['view'] or '').startswith(f'{source.stem}.pdf'):
                item['view'] = None
    flags.insert(0, {'where': 'File', 'view': view,
                     'reason': coded('other', f'read from a {newer} copy that LibreOffice made of this {suffix} file; '
                               'compare anything doubtful with the original')})
    return text, folder, flags


def literal_block(text, language='text'):
    fence = '`' * max(3, max((len(m[0]) + 1 for m in re.finditer(r'`+', text)), default=3))
    return f'{fence}{language}\n{text}\n{fence}'


def decoded_text(data, html=False):
    """Deterministic text decoding; never silently accept a short statistical guess."""
    for bom, encoding in ((codecs.BOM_UTF32_LE, 'utf-32'), (codecs.BOM_UTF32_BE, 'utf-32'),
                          (codecs.BOM_UTF8, 'utf-8-sig'),
                          (codecs.BOM_UTF16_LE, 'utf-16'), (codecs.BOM_UTF16_BE, 'utf-16')):
        if data.startswith(bom):
            return data.decode(encoding), []
    warnings = []
    if html:
        declared = re.search(br'<meta\b[^>]*\bcharset\s*=\s*[\"\x27]?\s*([a-zA-Z0-9_.:-]+)', data[:8192], re.I)
        if declared:
            encoding = declared[1].decode('ascii')
            try:
                return data.decode(encoding), []
            except (UnicodeError, LookupError):
                warnings.append(f'declared HTML encoding {encoding!r} could not decode the file')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        try:
            text = data.decode('cp1252')
        except UnicodeDecodeError:
            text = data.decode('cp1252', errors='replace')
            warnings.append('some bytes could not be decoded and were replaced')
        warnings.append('text was not UTF-8; Windows-1252 was used as an encoding guess; verify non-ASCII text')
    if '\x00' in text:
        warnings.append('null characters remain; the encoding may be wrong (for example UTF-16 without a byte-order mark)')
    return text, warnings


def mathml_latex(node):
    """A small explicit Presentation MathML subset; unsupported trees stay as XML."""
    from bs4 import Tag
    name = node.name.split(':')[-1]
    allowed = {'id', 'class', 'xmlns'}
    if name == 'math':
        allowed.add('display')
    if name == 'mfenced':
        allowed.update(('open', 'close', 'separators'))
    if set(node.attrs) - allowed:
        raise ValueError('MathML attributes require source review')
    children = [child for child in node.children if isinstance(child, Tag)]
    if name in ('mi', 'mn', 'mo', 'mtext', 'ms'):
        if children:
            raise ValueError('MathML glyph content requires source review')
        value = node.get_text()
        if name in ('mtext', 'ms'):
            value = re.sub(r'([\\{}%$#&_])', r'\\\1', value)
            return r'\text{' + value + '}'
        return ''.join({'×': r'\times ', '÷': r'\div ', '−': '-', '≤': r'\le ',
                        '≥': r'\ge ', '≠': r'\ne ', '∞': r'\infty ',
                        '{': r'\{', '}': r'\}', '%': r'\%', '$': r'\$', '#': r'\#',
                        '&': r'\&', '_': r'\_', '\\': r'\backslash '}.get(c, c) for c in value)
    if any(isinstance(child, str) and child.strip() for child in node.children):
        raise ValueError('MathML container has non-token text')
    if name == 'semantics':
        children = [c for c in children if c.name.split(':')[-1] not in ('annotation', 'annotation-xml')]
        if len(children) != 1:
            raise ValueError('unsupported MathML semantics')
        return mathml_latex(children[0])
    if name in ('math', 'mrow', 'mstyle'):
        return ' '.join(mathml_latex(c) for c in children)
    if name in ('mfrac', 'msup', 'msub', 'mroot') and len(children) == 2:
        a, b = map(mathml_latex, children)
        return {'mfrac': lambda: rf'\frac{{{a}}}{{{b}}}',
                'msup': lambda: rf'{{{a}}}^{{{b}}}', 'msub': lambda: rf'{{{a}}}_{{{b}}}',
                'mroot': lambda: rf'\sqrt[{b}]{{{a}}}'}[name]()
    if name == 'msubsup' and len(children) == 3:
        a, b, c = map(mathml_latex, children)
        return rf'{{{a}}}_{{{b}}}^{{{c}}}'
    if name == 'msqrt' and children:
        return r'\sqrt{' + ' '.join(mathml_latex(c) for c in children) + '}'
    if name == 'mfenced':
        separators = ''.join(node.get('separators', ',').split())
        if any(c not in ',;|' for c in separators):
            raise ValueError('unsupported MathML fence separators')
        parts = [mathml_latex(c) for c in children]
        value = ''.join((separators[min(i - 1, len(separators) - 1)] if i and separators else '') + part
                        for i, part in enumerate(parts))
        escape = lambda s: s.replace('{', r'\{').replace('}', r'\}')
        return escape(node.get('open', '(')) + value + escape(node.get('close', ')'))
    raise ValueError(f'unsupported MathML element {name}')


def prepared_html(text):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, 'html.parser')
    additions, replacements, warnings = [], {}, []
    for node in list(soup.find_all(True)):
        if node.parent is None or node.name in ('script', 'style'):
            continue
        style = node.get('style', '')
        if node.has_attr('hidden') or re.search(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)', style, re.I):
            value = node.get_text(' ', strip=True)
            if value:
                additions.append('Hidden HTML text (not part of the visible body):\n' + literal_block(value))
            warnings.append('hidden HTML content was separated from the visible body; external styles may also affect visibility')
            node.decompose()
    for node in list(soup.find_all(lambda t: t.name and t.name.split(':')[-1] == 'math')):
        if node.parent is None:
            continue
        token = 'MATHMLPLACEHOLDER' + str(len(replacements)) + 'END'
        while token in text:
            token += 'X'
        try:
            latex = mathml_latex(node)
            replacements[token] = ('$$' if node.get('display') == 'block' else '$') + latex + ('$$' if node.get('display') == 'block' else '$')
        except (ValueError, RecursionError):
            replacements[token] = '[MathML preserved below; interpretation requires review]'
            additions.append('Unconverted MathML source:\n' + literal_block(str(node), 'xml'))
            warnings.append('unsupported MathML was preserved as source XML instead of flattened text')
        node.replace_with(token)
    return str(soup), additions, replacements, warnings


def image_ocr(image):
    global _image_engine
    if _image_engine is None:
        from ocr_guard import load_engine
        _image_engine = load_engine()
    result, _ = _image_engine(image)
    return '\n'.join(item[1] for item in (result or []))


def convert_image(source):
    from PIL import Image, ImageOps
    from ocr_guard import MISSING, OcrNotInstalled
    folder = new_folder(source)
    flags, parts = [], []
    with Image.open(source) as original:
        metadata = [f'{key}: {value}' for key, value in original.info.items()
                    if isinstance(value, str)]
        from PIL.ExifTags import TAGS
        metadata.extend(f'{TAGS.get(key, key)}: {value}' for key, value in original.getexif().items()
                        if TAGS.get(key) in ('ImageDescription', 'Artist', 'Copyright', 'DateTime',
                                             'DateTimeOriginal', 'Make', 'Model') and isinstance(value, str))
        if metadata:
            parts.append('## Image metadata\n\n' + literal_block('\n'.join(metadata)))
        count = getattr(original, 'n_frames', 1)
        for index in range(min(count, 100)):
            original.seek(index)
            frame = ImageOps.exif_transpose(original.copy()).convert('RGB')
            target = folder / f'image-{index + 1}.png'
            frame.save(target)
            reason = 'image content requires visual review; OCR cannot establish diagrams, layout or completeness'
            body = None
            try:
                words = image_ocr(str(target))
                if not words.strip():
                    reason += '; local OCR returned no text'
            except OcrNotInstalled:
                body = f'[Words in this image were not read: {MISSING}. Check {target.name}]'
                reason += f'; unread, {MISSING}'
            except Exception as exc:
                words = ''
                reason += f'; local OCR unavailable or failed: {exc}'
            if body is None:
                body = '[Local OCR; verify against image]\n' + literal_block(words)
            parts.append(f'## Image {index + 1}\n\n{body}')
            flags.append({'where': f'Image {index + 1}', 'reason': coded('image', reason), 'view': target.name})
        if count > 100:
            flags.append({'where': 'File', 'reason': coded('image', f'only the first 100 of {count} image frames were processed'), 'view': None})
    return '\n\n'.join(parts), folder, flags


def json_tables(data, path='$'):
    """Markdown tables for every list of two or more flat objects in parsed JSON, with its path."""
    found = []
    def cell(v):
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False, separators=(',', ':'))
        text = '' if v is None else str(v).lower() if isinstance(v, bool) else str(v)
        for ch in '\\|[]`':
            text = text.replace(ch, '\\' + ch)
        text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        return ' '.join(text.split())
    if isinstance(data, list):
        if len(data) >= 2 and all(isinstance(r, dict) and r for r in data):
            keys = list(dict.fromkeys(k for r in data for k in r))
            if True:
                lines = ['| ' + ' | '.join(cell(k) for k in keys) + ' |', '|' + ' --- |' * len(keys)]
                lines += ['| ' + ' | '.join(cell(r.get(k)) for k in keys) + ' |' for r in data]
                return [(path, '\n'.join(lines))]
        for i, item in enumerate(data):
            found += json_tables(item, f'{path}[{i}]')
    elif isinstance(data, dict):
        for key, item in data.items():
            found += json_tables(item, f'{path}[{json.dumps(str(key), ensure_ascii=False).replace(chr(96), chr(92) + "u0060")}]')
    return found


def json_with_tables(value):
    """The JSON text with each array of objects also written as a Markdown table, or None."""
    try:
        data = json.loads(value)
    except ValueError:
        return None
    tables = json_tables(data)
    if not tables:
        return None
    parts = [f'Table at `{path}`:\n\n{table}' for path, table in tables]
    return '\n\n'.join(parts) + '\n\nSource JSON:\n\n' + literal_block(value.strip(), 'json')


def convert_other(source):
    from markitdown import MarkItDown, StreamInfo  # not needed for Office/browser

    suffix = source.suffix.casefold()
    if suffix == '.epub':
        if not zipfile.is_zipfile(source):
            raise ValueError('The EPUB is not a valid ZIP container.')
        with zipfile.ZipFile(source) as archive:
            if 'META-INF/container.xml' not in archive.namelist():
                raise ValueError('The EPUB has no container manifest.')
    warnings, additions, replacements = [], [], {}
    if suffix == '.json':
        value, warnings = decoded_text(source.read_bytes())
        text = json_with_tables(value)
        if text is None:
            text = MarkItDown().convert_stream(io.BytesIO(value.encode('utf-8')),
                        stream_info=StreamInfo(extension=suffix, charset='utf-8')).text_content
    elif suffix in TEXT:
        value, warnings =decoded_text(source.read_bytes(), html=suffix in ('.html', '.htm', '.xhtml'))
        if suffix in ('.html', '.htm', '.xhtml'):
            value, additions, replacements, extra = prepared_html(value)
            warnings.extend(extra)
        text = MarkItDown().convert_stream(io.BytesIO(value.encode('utf-8')),
                    stream_info=StreamInfo(extension=suffix, charset='utf-8')).text_content
        for token, value in replacements.items():
            text = text.replace(token, value)
        if additions:
            text += '\n\n' + '\n\n'.join(additions)
    else:
        text = MarkItDown().convert(str(source)).text_content
    folder = new_folder(source)
    flags = [{'where': 'File', 'reason': coded('other', 'this format has no completeness checks'), 'view': None}]
    flags.extend({'where': 'File', 'reason': coded('other', warning), 'view': None} for warning in dict.fromkeys(warnings))
    return text, folder, flags


def convert_file(source, ocr_pages=(), keep_folder=False, password=None, pictures=None, jobs=1):
    """Convert one file; return (Markdown file, check folder, flags)."""
    suffix = source.suffix.casefold()
    if suffix == '.pdf':
        text, folder, flags = convert_pdf(source, ocr_pages, password, pictures, jobs)
        if (pictures or {}).get('link_pages'):  # this Markdown sits beside the folder, not inside it
            text = re.sub(r'(?m)^(!\[Page \d+\]\()(?=page-\d+\.(?:png|jpg)\)$)',
                          lambda found: f'{found[1]}{quote(folder.name)}/', text)
    elif suffix in RASTER:
        text, folder, flags = convert_image(source)
    elif suffix in STRUCTURED:
        text, folder, flags = convert_structured(source)
    else:
        text, folder, flags = convert_other(source)

    if flags:
        places = ', '.join(dict.fromkeys(f['where'] for f in flags))
        note = (f'> Not fully readable by code, check later: {places}. See "{folder.name}/check.txt". '
                'Unflagged parts can still have missed content.')
        lines = [f"{f['where']}: {f['reason']}" + (f" [view: {f['view']}]" if f['view'] else '') for f in flags]
        (folder / 'check.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    else:
        note = '> Nothing was flagged. This is not a guarantee that nothing was missed.'
    if not keep_folder and folder.exists() and not any(folder.iterdir()):
        folder.rmdir()
    output = unused(source.with_suffix('.md'))
    output.write_text(f'{note}\n\n{text}', encoding='utf-8')
    if folder.exists() and suffix != '.pdf':  # the PDF pipeline records its own page metadata
        import conversion_metadata
        rendered = f'{source.stem}.pdf' if (folder / f'{source.stem}.pdf').is_file() else None
        conversion_metadata.write_metadata(folder, source, 'convert', f'../{output.name}', 'flags', rendered, flags)
    return output, folder, flags


def main(argv=None):
    sys.stdout.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(description='Convert files to Markdown beside their originals.')
    parser.add_argument('files', nargs='*', help='one or more source files')
    import pdfengine
    import vlm
    parser.add_argument('--ocr-pages', nargs='+', default=[], metavar='PAGES',
                        help='also run local OCR on these whole PDF pages, flagged or not (3 8-12, or all)')
    pdfengine.add_password_option(parser)
    from pdf_pipeline import add_picture_options, picture_options
    add_picture_options(parser)
    import parallel
    parallel.add_jobs_option(parser)
    import ocr_guard
    ocr_guard.add_gpu_option(parser)
    vlm.add_options(parser)
    args = parser.parse_args(argv)
    vlm.check_options(parser, args)
    if args.gpu:
        ocr_guard.use_gpu()
    password = pdfengine.password_from_env(parser, args.password_env)
    items = args.files
    if not items:
        print('Drag one or more files onto this shortcut to convert them.')
        return
    failed = review_failed = locked_out = 0
    for item in items:
        source = Path(item).resolve()
        try:
            if not source.is_file():
                raise ValueError('This is not a file.')
            print(f'Working on {source.name} ...', flush=True)
            if args.ocr_pages and source.suffix.casefold() != '.pdf':
                print('--ocr-pages applies to PDFs only; it is ignored for this file.')
            pictures = picture_options(args)
            if pictures and source.suffix.casefold() != '.pdf':
                print('Page picture options apply to PDFs only; they are ignored for this file.')
            output, folder, flags = pdfengine.with_password_prompt(
                lambda given: convert_file(source, args.ocr_pages, keep_folder=bool(args.vlm_pages), password=given,
                                           pictures=pictures, jobs=args.jobs),
                password, source.name)
            places = ', '.join(dict.fromkeys(f['where'] for f in flags)) or 'nothing'
            print(f'Converted: {source.name}\nSaved: {output}\nTo check later: {places}')
            for item in flags:
                if item['reason'].startswith('LibreOffice was not found'):
                    print(f"Note: {item['reason']}")
        except Exception as exc:
            failed += 1
            locked_out += isinstance(exc, pdfengine.PasswordError)
            print(f'Could not convert {source.name}: {exc}')
        else:
            if args.vlm and folder.exists():
                code = vlm.review_folder(folder, args)
                if code == 130:
                    print('Stopped after cancellation; later files were not converted.')
                    return 130
                review_failed += bool(code)
            elif args.vlm:
                print('Nothing was flagged, so no VLM review was needed.')
        print()
    if failed or review_failed:
        sys.exit(2 if locked_out == failed and not review_failed else 1)  # 2: only passwords stood in the way


if __name__ == '__main__':
    main()

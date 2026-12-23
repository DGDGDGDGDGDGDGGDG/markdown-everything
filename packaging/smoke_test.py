"""Check a built standalone program on sample files, with no Python reachable.

Usage: python packaging/smoke_test.py path/to/MarkdownEverything.exe
The program is copied to a temporary folder and run with a bare Windows environment.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import openpyxl
import pptx
import pymupdf
from PIL import Image, ImageDraw, ImageFont

WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def text_picture(words):
    picture = Image.new('RGB', (1200, 300), 'white')
    ImageDraw.Draw(picture).text((60, 100), words, fill='black', font=ImageFont.load_default(size=64))
    return picture


def make_samples(folder):
    """Write one sample per route; return {file name: words its Markdown must hold}."""
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), 'Native heading about harbours', fontsize=18)
        for row, cells in enumerate((('Item', 'Count'), ('Apples', '41'), ('Pears', '57'))):
            for column, value in enumerate(cells):
                box = pymupdf.Rect(72 + column * 120, 120 + row * 24, 192 + column * 120, 144 + row * 24)
                page.draw_rect(box, color=(0, 0, 0))
                page.insert_text((box.x0 + 6, box.y0 + 16), value)
        document.save(folder / 'native.pdf')

    text_picture('Scanned walrus sentence').save(folder / 'scan.png')
    with pymupdf.open() as document:
        page = document.new_page(width=600, height=150)
        page.insert_image(page.rect, filename=str(folder / 'scan.png'))
        document.save(folder / 'scanned.pdf')

    with zipfile.ZipFile(folder / 'word.docx', 'w') as archive:
        archive.writestr('[Content_Types].xml',
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>')
        archive.writestr('_rels/.rels',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr('word/document.xml', f'<w:document xmlns:w="{WORD}"><w:body><w:p><w:r>'
                         '<w:t>Paragraph about lighthouses</w:t></w:r></w:p></w:body></w:document>')

    deck = pptx.Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = 'Slide about glaciers'
    deck.save(folder / 'deck.pptx')

    book = openpyxl.Workbook()
    book.active.append(['Harvest', 1234])
    book.save(folder / 'book.xlsx')

    (folder / 'page.html').write_text('<h1>Heading about meadows</h1>', encoding='utf-8')
    (folder / 'table.csv').write_text('name,value\nquartz,7\n', encoding='utf-8')

    return {'native.pdf': ['harbours', 'Apples', '57'], 'scanned.pdf': ['walrus'], 'scan.png': ['walrus'],
            'word.docx': ['lighthouses'], 'deck.pptx': ['glaciers'], 'book.xlsx': ['Harvest', '1234'],
            'page.html': ['meadows'], 'table.csv': ['quartz']}


def main():
    built = Path(sys.argv[1]).resolve()
    failures = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        if (built.parent / '_internal').is_dir():  # one-folder build
            program = Path(shutil.copytree(built.parent, root / 'program')) / built.name
        else:
            program = Path(shutil.copy2(built, root / built.name))
        samples, home = root / 'samples', root / 'home'
        samples.mkdir()
        home.mkdir()
        windows = os.environ['SystemRoot']
        env = {key: os.environ[key] for key in ('SystemRoot', 'SystemDrive', 'ComSpec', 'ProgramData', 'ProgramFiles',
                                                'ProgramFiles(x86)', 'NUMBER_OF_PROCESSORS') if key in os.environ}
        env.update(PATH=f'{windows}\\System32;{windows}', TEMP=str(home), TMP=str(home),
                   USERPROFILE=str(home), LOCALAPPDATA=str(home), APPDATA=str(home))

        def run(*args, expect=0):
            start = time.monotonic()
            result = subprocess.run([str(program), *args], cwd=samples, env=env, capture_output=True,
                                    stdin=subprocess.DEVNULL, timeout=600)
            output = (result.stdout + result.stderr).decode('utf-8', errors='replace')
            print(f'{" ".join(args)}: exit {result.returncode} in {time.monotonic() - start:.1f} s', flush=True)
            if (result.returncode or 0) != expect or 'Traceback' in output:
                failures.append(f'{args}: exit {result.returncode}\n{output}')
            return output

        run('--help')
        run()  # no console to choose files in, so the help is shown
        for name, words in make_samples(samples).items():
            output = run(name)
            markdown = (samples / name).with_suffix('.md')
            text = markdown.read_text(encoding='utf-8') if markdown.exists() else ''
            markdown.unlink(missing_ok=True)
            checks = samples / f'{Path(name).stem} - PDF check' / 'check.txt'
            report = checks.read_text(encoding='utf-8') if checks.exists() else ''
            missing = [word for word in words if word.lower() not in text.lower()]
            broken = [line for line in report.splitlines()
                      if any(word in line.lower() for word in ('unavailable', 'failed', 'not installed'))]
            if missing or broken:
                failures.append(f'{name}: missing {missing} {broken}\n{output}\n{text}')
            for folder in samples.glob(f'{Path(name).stem} - PDF check*'):
                shutil.rmtree(folder)
        run('pdf', 'native.pdf', 'extracted', '--ocr-pages', '1')
        run('pages', 'extracted', '1')
        # enough pages that the program starts worker processes, which a frozen build has to do itself
        with pymupdf.open() as document:
            for number in range(1, 13):
                document.new_page().insert_text((72, 72), f'Page {number} about estuaries')
            document.save(samples / 'long.pdf')
        output = run('pdf', 'long.pdf', 'long', '--jobs', '2')
        written = samples / 'long' / 'extracted.md'
        if 'in parallel' in output or not written.exists() or 'Page 12 about estuaries' not in written.read_text(encoding='utf-8'):
            failures.append(f'pdf: converting on two processes failed\n{output}')
        extracted = samples / 'extracted' / 'extracted.md'
        if not extracted.exists() or 'harbours' not in extracted.read_text(encoding='utf-8'):
            failures.append('pdf: the page text was not extracted')

    for failure in failures:
        print('FAILED', failure, sep='\n')
    print('Standalone checks passed' if not failures else f'{len(failures)} standalone checks failed')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())

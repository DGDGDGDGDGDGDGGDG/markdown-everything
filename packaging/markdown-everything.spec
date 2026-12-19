# PyInstaller recipe for the standalone Windows program. Run it through build.ps1.
import os
import tomllib
from importlib import metadata
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent
ONEFILE = os.environ.get('STANDALONE_ONEFILE', '1') == '1'
NAME = 'MarkdownEverything'

project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
# The command line tool imports these by name, so they are listed rather than detected.
hidden = list(project['tool']['setuptools']['py-modules']) + ['markdown_converter.cli']

datas, binaries = [], []
# OCR models and settings, the file type model and the PDF libraries carry files that are not code.
for package in ('rapidocr_onnxruntime', 'magika', 'pypdfium2', 'pypdfium2_raw', 'pdfplumber', 'pdfminer'):
    try:
        metadata.distribution({'rapidocr_onnxruntime': 'rapidocr-onnxruntime', 'pypdfium2_raw': 'pypdfium2',
                               'pdfminer': 'pdfminer.six'}.get(package, package))
    except metadata.PackageNotFoundError:
        if package == 'rapidocr_onnxruntime':
            raise SystemExit('The standalone program must include OCR: pip install ".[ocr]" first.')
        continue  # not a dependency any more
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hidden += package_hidden

# Ship the licence texts of everything that is installed in the build environment.
for distribution in metadata.distributions():
    for entry in distribution.files or []:
        if any(word in entry.name.upper() for word in ('LICENSE', 'LICENCE', 'COPYING', 'NOTICE')) \
                and entry.suffix not in ('.py', '.pyc'):
            source = Path(distribution.locate_file(entry))
            if source.is_file():
                datas.append((str(source), f'licenses/{distribution.metadata["Name"]}'))

analysis = Analysis(
    [str(ROOT / 'packaging' / 'standalone.py')],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    # Audio, YouTube and cloud readers of MarkItDown: unused, and some need other programs.
    excludes=['speech_recognition', 'pydub', 'youtube_transcript_api', 'azure', 'msal',
              'msal_extensions', 'pytest', 'IPython'],
)
# OpenCV's video library: only pictures are read.
analysis.binaries = [item for item in analysis.binaries
                     if not Path(item[0]).name.lower().startswith('opencv_videoio_ffmpeg')]
archive = PYZ(analysis.pure)

if ONEFILE:
    EXE(archive, analysis.scripts, analysis.binaries, analysis.datas, name=NAME, console=True, upx=False)
else:
    program = EXE(archive, analysis.scripts, exclude_binaries=True, name=NAME, console=True, upx=False)
    COLLECT(program, analysis.binaries, analysis.datas, name=NAME, upx=False)

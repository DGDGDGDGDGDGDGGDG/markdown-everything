"""Standalone image/ZIP branches. Fresh local evidence; no network or model.

The --child mode traces dependency converter entry/completion around the actual
conversion CLI. Use the normal mode with no arguments to build and run cases.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def child(source):
    import inspect
    import markitdown.converters as converters
    events = []
    trace = Path(source).parent / 'branches.json'
    import rapidocr_onnxruntime
    real_ocr = rapidocr_onnxruntime.RapidOCR
    ocr_events = []
    ocr_trace = Path(source).parent / 'ocr-calls.json'
    ocr_trace.write_text('[]', encoding='utf-8')

    class ObservedOCR:
        def __init__(self, *args, **kwargs):
            self.engine = real_ocr(*args, **kwargs)

        def __call__(self, *args, **kwargs):
            event = {'attempted': True, 'completed': False}
            ocr_events.append(event)
            ocr_trace.write_text(json.dumps(ocr_events), encoding='utf-8')
            try:
                result = self.engine(*args, **kwargs)
                event['completed'] = True
                return result
            finally:
                ocr_trace.write_text(json.dumps(ocr_events), encoding='utf-8')

    rapidocr_onnxruntime.RapidOCR = ObservedOCR

    def wrap(original, name):
        def observed(self, *args, **kwargs):
            event = {'converter': name, 'attempted': True, 'completed': False}
            events.append(event)
            try:
                result = original(self, *args, **kwargs)
                event['completed'] = True
                return result
            finally:
                trace.write_text(json.dumps(events, indent=2), encoding='utf-8')
        return observed

    for name in dir(converters):
        cls = getattr(converters, name)
        if inspect.isclass(cls) and 'convert' in cls.__dict__:
            cls.convert = wrap(cls.convert, name)
    import convert
    convert.main([source])


def main():
    from PIL import Image, ImageDraw, ImageFont
    (ROOT / 'tmp').mkdir(exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix='image-archive-probes-', dir=ROOT / 'tmp'))
    originals = base / 'originals'
    originals.mkdir()
    image = Image.new('RGB', (1000, 220), 'white')
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype('arial.ttf', 48)
    except OSError:
        font = ImageFont.load_default(size=48)
    draw.text((25, 60), 'IMAGE SENTINEL 742', font=font, fill='black')
    cases = []
    for ext in ('png', 'jpg', 'gif', 'tiff', 'bmp', 'webp'):
        source = originals / ('known.' + ext)
        image.save(source)
        cases.append((source, ['IMAGE', 'SENTINEL', '742'], 'standalone raster image'))
    svg = originals / 'known.svg'
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="220"><rect width="1000" height="220" fill="white"/><text x="25" y="100" font-size="48">IMAGE SENTINEL 742</text></svg>', encoding='utf-8')
    cases.append((svg, ['IMAGE', 'SENTINEL', '742'], 'standalone SVG native text'))
    archive = originals / 'known.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('nested/readme.txt', 'ARCHIVE SENTINEL 951')
        z.writestr('values.csv', 'key,value\nCOUNT,123\n')
    cases.append((archive, ['ARCHIVE SENTINEL 951', 'COUNT', '123'], 'ZIP containing text and CSV'))
    unsupported = originals / 'bad.ppt'
    unsupported.write_bytes(b'Not a valid legacy PowerPoint file')
    cases.append((unsupported, [], 'legacy extension with invalid format; not a genuine PPT compatibility test'))
    ledger = []
    for index, (source, expected, feature) in enumerate(cases, 1):
        folder = base / f'case-{index:02d}'
        folder.mkdir()
        copied = folder / source.name
        copied.write_bytes(source.read_bytes())
        command = [sys.executable, str(Path(__file__).resolve()), '--child', str(copied)]
        started = time.monotonic()
        try:
            result = subprocess.run(command, cwd=folder, capture_output=True, timeout=90,
                                    env={**os.environ, 'PYTHONUTF8': '1'})
            code = result.returncode
            log = (result.stdout + result.stderr).decode('utf-8', 'replace')
        except subprocess.TimeoutExpired:
            code, log = 124, 'TIMEOUT after 90 seconds'
        (folder / 'command.log').write_text(log, encoding='utf-8')
        out = copied.with_suffix('.md')
        text = out.read_text(encoding='utf-8') if out.exists() else ''
        trace = folder / 'branches.json'
        ocr_trace = folder / 'ocr-calls.json'
        ocr_events = json.loads(ocr_trace.read_text()) if ocr_trace.exists() else []
        ledger.append({'id': f'image-archive-{index:02d}', 'name': source.name,
                       'feature': feature, 'command': command, 'exit_status': code,
                       'seconds': round(time.monotonic() - started, 3),
                       'expected_tokens': expected, 'missing_tokens': [x for x in expected if x not in text],
                       'native_attempted': True, 'native_completed': out.exists(),
                       'furthest_attempted': 'ocr' if ocr_events else 'native/fallback', 'ocr_attempted': bool(ocr_events),
                       'ocr_calls': ocr_events,
                       'vlm_attempted': False, 'decoration_attempted': False,
                       'stage_basis': 'Observed converter classes and actual RapidOCR calls; no model client configured.',
                       'branches': json.loads(trace.read_text(encoding='utf-8')) if trace.exists() else [],
                       'output_text': text, 'source_unchanged': copied.read_bytes() == source.read_bytes()})
        (base / 'ledger.json').write_text(json.dumps(ledger, indent=2), encoding='utf-8')
        print(source.name, code, flush=True)
    print(f'Ledger: {base / "ledger.json"}')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--child':
        child(sys.argv[2])
    else:
        main()

"""Shared conversion provenance and output metadata, independent of model review."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from flagcodes import codes

METADATA = 'conversion.json'
METADATA_FORMAT = 1
# Raised when fields are added that another program may rely on. 2: flag codes.
# 3: line positions, page size, table row boxes and picture text in pages.json.
SCHEMA_VERSION = 3


class MetadataError(Exception):
    """Conversion metadata is missing or cannot be used."""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def write_metadata(folder, source, command, markdown, units, rendered=None, flags=None):
    """Record what a later `review` needs, so it never repeats extraction.

    units is 'pages' (report.json and pages.json hold one record per page or slide)
    or 'flags' (the check list from `convert`). markdown is relative to folder.
    """
    try:
        from markdown_converter import __version__
    except ImportError:  # the standalone scripts are installed without the package folder
        __version__ = 'scripts'
    source = Path(source).resolve()
    data = {
        'format': METADATA_FORMAT,
        'schema_version': SCHEMA_VERSION,
        'tool_version': __version__,
        'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'command': command,
        'source': {'path': str(source), 'name': source.name, 'type': source.suffix.casefold().lstrip('.'),
                   'sha256': sha256_file(source) if source.is_file() else None},
        'markdown': markdown,
        'units': units,
        'rendered': rendered,
        'flags': [{**f, 'codes': f.get('codes') or codes([f['reason']])} for f in flags or []],
    }
    (Path(folder) / METADATA).write_text(json.dumps(data, indent=2), encoding='utf-8')
    return data


def read_metadata(folder):
    path = folder / METADATA
    if not path.is_file():
        raise MetadataError(
            f'{folder} has no {METADATA}, so it was made by an older version (or is not a conversion folder). '
            'Convert the original file again with this version, for example '
            '"markdown-converter convert FILE --vlm", or run review on the new folder.')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError) as exc:
        raise MetadataError(f'{path} is not valid JSON ({exc}); convert the original file again.') from None
    if not isinstance(data, dict):
        raise MetadataError(f'{path} must contain a metadata object; convert the original file again.')
    if data.get('format') != METADATA_FORMAT or data.get('units') not in ('pages', 'flags'):
        raise MetadataError(f'{path} uses an unsupported metadata format; convert the original file again.')
    if not isinstance(data.get('markdown'), str) or not data['markdown']:
        raise MetadataError(f'{path} has no valid extraction filename; convert the original file again.')
    data.setdefault('flags', [])
    source = data.get('source')
    if not isinstance(source, dict) or any(not isinstance(source.get(key), str) for key in ('path', 'name', 'type')):
        raise MetadataError(f'{path} has invalid source metadata; convert the original file again.')
    if data.get('rendered') is not None and not isinstance(data['rendered'], str):
        raise MetadataError(f'{path} has an invalid rendered filename.')
    if not isinstance(data.get('flags', []), list) or any(not isinstance(f, dict) or
            any(not isinstance(f.get(key), str) for key in ('where', 'reason')) or
            (f.get('view') is not None and not isinstance(f['view'], str)) for f in data.get('flags', [])):
        raise MetadataError(f'{path} has invalid review flags.')
    if not (folder / data['markdown']).is_file():
        raise MetadataError(f'The extraction {data["markdown"]} named in {path} is missing; convert the original file again.')
    if data['units'] == 'pages' and not ((folder / 'report.json').is_file() and (folder / 'pages.json').is_file()):
        raise MetadataError(f'report.json or pages.json is missing from {folder}; convert the original file again.')
    if data['units'] == 'pages':
        try:
            report = json.loads((folder / 'report.json').read_text(encoding='utf-8'))
            contents = json.loads((folder / 'pages.json').read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise MetadataError(f'Cannot read page metadata: {exc}') from None
        records = report.get('pages') if isinstance(report, dict) else None
        if not isinstance(records, list) or not isinstance(contents, list) or len(records) != len(contents):
            raise MetadataError('Page metadata must contain matching page lists; convert the original again.')
        for index, (record, content) in enumerate(zip(records, contents), 1):
            if (not isinstance(record, dict) or type(record.get('page')) is not int or record['page'] != index
                    or not isinstance(record.get('reasons'), list) or any(not isinstance(v, str) for v in record['reasons'])
                    or not isinstance(content, dict) or not isinstance(content.get('markdown'), str)
                    or content.get('page', index) != index
                    or (record.get('image') is not None and not isinstance(record['image'], str))):
                raise MetadataError('Invalid page record; convert the original again.')
            regions = record.get('regions', [])
            if not isinstance(regions, list) or any(not isinstance(v, dict) or
                    'image' not in v or not isinstance(v.get('bbox'), list) or len(v['bbox']) != 4 or
                    any(type(n) not in (int, float) for n in v['bbox']) or
                    (v.get('image') is not None and not isinstance(v['image'], str)) for v in regions):
                raise MetadataError('Invalid image-region metadata; convert the original again.')
    return data

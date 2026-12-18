"""Run the normal Office conversion for one file held in the browser's memory.

The conversion itself is convert.convert_file, the same function the command uses.
This module only gives it a scratch folder and rewords the note that points at files
a web page does not keep.
"""
import json
import tempfile
from pathlib import Path

import convert

SUPPORTED = ('.docx', '.pptx', '.xlsx', '.xlsm', '.csv', '.tsv')


def convert_upload(path):
    """Convert the file at path; return JSON with its Markdown and review flags."""
    source = Path(path)
    if source.suffix.casefold() not in SUPPORTED:
        raise ValueError(f'This test page reads {", ".join(SUPPORTED)} files only.')
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / source.name
        copy.write_bytes(source.read_bytes())
        output, folder, flags = convert.convert_file(copy)
        text = output.read_text(encoding='utf-8')
    flags = [{'where': f['where'], 'reason': f['reason']} for f in flags]
    if flags:
        # The check folder is gone, so the list of places goes into the file itself.
        reference = f' See "{folder.name}/check.txt".'
        note, _, rest = text.partition('\n\n')
        listed = '\n'.join(f"> - {f['where']}: {f['reason']}" for f in flags)
        text = f'{note.replace(reference, "")}\n>\n{listed}\n\n{rest}'
    return json.dumps({'markdown': text, 'flags': flags})

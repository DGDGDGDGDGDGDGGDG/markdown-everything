"""Use the shared local Ollama server without stopping it under another program.

Several programs on one computer share a single Ollama server. They follow one convention:
while using Ollama, a program keeps a file named after its process id in ~/.ollama/users;
only the last program to finish may stop a server that the convention started.

When the convention's own helper (ollama_service.py) can be found, it is used as is: it
starts Ollama if needed and stops it afterwards only when nobody else is signed in. Set
MARKDOWN_CONVERTER_OLLAMA_SERVICE to the folder that holds it. Without that helper this
module only signs in and out: it never starts or stops the server.
"""
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path

USERS = Path.home() / '.ollama' / 'users'
CANDIDATES = [os.environ.get('MARKDOWN_CONVERTER_OLLAMA_SERVICE')]


def shared_helper():
    """The convention's ollama_service module, or None."""
    for folder in filter(None, CANDIDATES):
        path = Path(folder) / 'ollama_service.py'
        if path.is_file():
            spec = importlib.util.spec_from_file_location('ollama_service', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    return None


@contextmanager
def signed_in():
    helper = shared_helper()
    if helper is not None:
        with helper.ollama():
            yield
        return
    USERS.mkdir(parents=True, exist_ok=True)
    marker = USERS / str(os.getpid())
    existed = marker.exists()  # another sign-in in this process keeps its file
    marker.touch()
    try:
        yield
    finally:
        if not existed:
            marker.unlink(missing_ok=True)

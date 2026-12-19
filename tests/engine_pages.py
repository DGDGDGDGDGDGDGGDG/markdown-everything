"""Let checks build pages with PyMuPDF (a test-only tool) and have the converter read them with its own reader.

Importing this wraps the converter's functions: a PyMuPDF page or document given to one is saved and
reopened by the converter's PDF layer, so the code under test never sees PyMuPDF objects.
"""
import functools
import inspect
from pathlib import Path
import sys

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import decorations  # noqa: E402
import pdf_pipeline  # noqa: E402
import pdfengine  # noqa: E402
import structure  # noqa: E402


def engine(value):
    if isinstance(value, pymupdf.Page):
        return pdfengine.open(stream=value.parent.tobytes())[value.number]
    if isinstance(value, pymupdf.Document):
        return pdfengine.open(stream=value.tobytes())
    if isinstance(value, pymupdf.Rect):
        return pdfengine.Rect(*value)
    return value


def _wrapped(function):
    @functools.wraps(function)
    def call(*args, **kwargs):
        return function(*map(engine, args), **{key: engine(value) for key, value in kwargs.items()})
    return call


for module in (structure, pdf_pipeline, decorations):
    for name, function in list(vars(module).items()):
        if inspect.isfunction(function) and function.__module__ == module.__name__:
            setattr(module, name, _wrapped(function))

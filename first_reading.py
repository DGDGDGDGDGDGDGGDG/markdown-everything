"""The first text reading of a one-page PDF: MarkItDown's PDF reader, with the page parsed once.

MarkItDown reads a page with pdfplumber to see whether it is laid out like a form, and then, for
almost every page, parses it a second time with pdfminer to write the text. Here the page is parsed
once and that parse serves both. Drawn paths are skipped while parsing, since neither step reads them.
The text is the same as MarkItDown's. Anything unexpected is left to MarkItDown itself.
"""
import io
import re

import pdfplumber
from markitdown import MarkItDown
from markitdown.converters import _pdf_converter
from pdfminer.converter import PDFPageAggregator, TextConverter
from pdfminer.layout import LAParams, LTChar, LTContainer
from pdfminer.pdfinterp import PDFPageInterpreter
from pdfplumber.utils import extract_words


class _TextOnly(PDFPageAggregator):
    """Gathers the characters of a page; drawn paths are not turned into objects."""

    def paint_path(self, *args, **kwargs):
        pass


class _Words:
    """What MarkItDown's form check asks of a pdfplumber page: its width and its words."""

    def __init__(self, width, chars):
        self.width, self.chars = width, chars

    def extract_words(self, **settings):
        return extract_words(self.chars, **settings)


def _characters(item):
    for child in item:
        if isinstance(child, LTChar):
            yield child
        elif isinstance(child, LTContainer):
            yield from _characters(child)


def _read(path):
    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) != 1:
            return None
        page = pdf.pages[0]
        device = _TextOnly(pdf.rsrcmgr, pageno=page.page_number, laparams=None)
        PDFPageInterpreter(pdf.rsrcmgr, device).process_page(page.page_obj)
        layout = device.get_result()
        # the coordinates pdfplumber gives each character
        left, top, height = page.mediabox[0], page.mediabox[1], page.height
        chars = [{'text': c.get_text(), 'upright': c.upright, 'size': c.size, 'fontname': c.fontname,
                  'x0': c.x0 + left if left else c.x0, 'x1': c.x1 + left if left else c.x1,
                  'top': height - c.y1 + top, 'bottom': height - c.y0 + top, 'doctop': height - c.y1 + top,
                  'width': c.width, 'height': c.height, 'object_type': 'char'} for c in _characters(layout)]
        markdown = _pdf_converter._extract_form_content_from_words(_Words(page.width, chars))
        if markdown is not None:
            markdown = markdown.strip()
        if markdown is None:
            written = io.StringIO()
            laparams = LAParams()
            layout.analyze(laparams)
            TextConverter(pdf.rsrcmgr, written, laparams=laparams).receive_layout(layout)
            markdown = written.getvalue()
    return markdown or None


def read(path, converter):
    """The text converter.convert(path).text_content gives, for a PDF of one page."""
    markdown = None
    if isinstance(converter, MarkItDown):  # a stand-in reads the page its own way
        try:
            markdown = _read(path)
        except Exception:
            markdown = None
    if not markdown:
        return converter.convert(path).text_content
    markdown = _pdf_converter._merge_partial_numbering_lines(markdown)
    text = '\n'.join(line.rstrip() for line in re.split(r'\r?\n', markdown))
    return re.sub(r'\n{3,}', '\n\n', text)

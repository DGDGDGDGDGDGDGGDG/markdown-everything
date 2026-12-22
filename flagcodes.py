"""Fixed codes for review flags, so that other programs never have to read the wording of a reason.

A reason is still an ordinary string (report.json and pages.json store it unchanged), but it is
created with its code. Messages may be reworded at any time. Codes are never renamed or removed;
new ones are only added at the end of CODES.
"""

CODES = ('table', 'diagram', 'image', 'formula', 'scan', 'order', 'other', 'low_confidence', 'picture_text_left_out')


class Reason(str):
    """The message of one flag, carrying its code."""

    def __new__(cls, code, message):
        if code not in CODES:
            raise ValueError(f'Unknown flag code: {code}')
        self = super().__new__(cls, message)
        self.code = code
        return self

    def __reduce__(self):
        return Reason, (self.code, str(self))


def coded(code, message):
    return Reason(code, message)


def code_of(reason):
    return getattr(reason, 'code', 'other')


def codes(reasons):
    """The codes of these reasons, each once, in the order first met."""
    return list(dict.fromkeys(map(code_of, reasons)))


def details(reasons, page):
    return [{'code': code_of(r), 'page': page, 'message': str(r)} for r in reasons]

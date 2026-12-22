"""Compare the two text readers of one PDF page and say which reading to keep.

The first reader (MarkItDown) and the second (the page's own text in reading order)
sometimes disagree about a page. Each reading is scored on a few plain counts and
the second replaces the first only when it is better on at least one count and not
worse on any; when each is better somewhere, neither wins and the page is flagged.
"""
import re

MATH = re.compile(r'[\u2200-\u22ff\u27c0-\u27ef\u2a00-\u2aff\u0338\u00b1\u00d7\u00f7\u221a\u221e\u2264\u2265\u2260]')
CID = re.compile(r'\(cid:\d+\)', re.IGNORECASE)
WORD = re.compile(r'[A-Za-z]{2,}')
PIPE_ROW = re.compile(r'^\s*\|', re.MULTILINE)
# A block of table rows is only called false when it is long and the page has other
# damage signs; a short borderless table is left to the first reader.
LONG_TABLE = 6


def crossed(reading, joins):
    """How many gutter pairs of a two-column page the reading wrote next to each other (it ran across the columns)."""
    if not joins:
        return 0
    pairs = set()
    for line in reading.splitlines():
        tokens = line.split()
        pairs.update(zip(tokens, tokens[1:]))
    return sum((a[4], b[4]) in pairs for a, b in joins)


def scores(reading, page_text, real_table_rows=0):
    """Counts for one reading of a page whose own text is page_text."""
    page_words = {w.casefold() for w in WORD.findall(page_text)}
    words = WORD.findall(reading)
    run_together = sum(1 for w in words if len(w) >= 25 and w.casefold() not in page_words)
    real = sum(1 for w in words if w.casefold() in page_words)
    pipes = len(PIPE_ROW.findall(reading))
    false_pipes = max(0, pipes - real_table_rows) if pipes >= LONG_TABLE else 0
    return {
        'cid': len(CID.findall(reading)),
        'false_pipe_rows': false_pipes,
        'run_together': run_together,
        'lost_math': max(0, len(MATH.findall(page_text)) - len(MATH.findall(reading))),
        'real_words': real,
    }


def parted(reading, pairs):
    """How many of these pairs of lines that follow one another on the page are not next to each other here."""
    def bare(text):
        return re.sub(r'[\W_]', '', re.sub(r'<[^>]+>', '', text))
    text = bare(reading)
    return sum(bare(a)[-14:] + bare(b)[:14] not in text for a, b in pairs)


def compare(first, second, page_text, real_table_rows=0, joins=()):
    """Return (verdict, first_scores, second_scores).

    verdict is 'agree' (nothing separates them), 'first' or 'second' (that reading
    is better on some count and no worse on any) or 'neither' (each is better on
    something, so no rule can pick).
    """
    a = scores(first, page_text, real_table_rows)
    b = scores(second, page_text, real_table_rows)
    first_better = second_better = 0
    for key in ('cid', 'false_pipe_rows', 'run_together', 'lost_math'):
        if b[key] < a[key]:
            second_better += 1
        elif a[key] < b[key]:
            first_better += 1
    # Running across the columns of a two-column page: the reading with far fewer such pairs is better.
    cross_a, cross_b = crossed(first, joins), crossed(second, joins)
    if cross_a >= 3 and cross_b * 3 <= cross_a:
        second_better += 1
    elif cross_b >= 3 and cross_a * 3 <= cross_b:
        first_better += 1
    margin = max(3, a['real_words'] // 20)  # a few words either way is noise
    if b['real_words'] >= a['real_words'] + margin:
        second_better += 1
    elif a['real_words'] >= b['real_words'] + margin:
        first_better += 1
    if second_better and not first_better:
        return 'second', a, b
    if first_better and not second_better:
        return 'first', a, b
    if first_better and second_better:
        return 'neither', a, b
    return 'agree', a, b

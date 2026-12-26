"""Two things the plain text of a page loses: how deep each bullet sits, and that a running header is not part of
the sentence it was drawn in the middle of."""
import re

BULLETS = '•‣▪◦●○■□➢\uf07d'  # the last is a triangle of the Wingdings 3 font
BULLET = re.compile(rf'^[{BULLETS}]\s*')
STEP = 4  # points: the least by which a deeper bullet is set in
FAR = 45  # points: a bullet further right than this starts another column, not another level


def _plain(line):
    return ' '.join(BULLET.sub('', line).split())


def _wrapped(words, row):
    """The lines below a bullet's own that hang where its text starts."""
    texts = [w for w in row if w[4].strip(BULLETS)]
    if not texts:
        return []
    left, bottom, height = texts[0][0], max(w[3] for w in row), texts[0][3] - texts[0][1]
    found = []
    for top in sorted((w for w in words if abs(w[0] - left) <= STEP and w[1] >= bottom - height / 2), key=lambda w: w[1]):
        if top[1] - bottom > .8 * height:
            break
        line = sorted((w for w in words if w[0] >= left - STEP and top[1] <= (w[1] + w[3]) / 2 <= top[3]), key=lambda w: w[0])
        found.append(' '.join(w[4] for w in line))
        bottom = top[3]
    return found


def nest_bullets(content, page):
    """Bullets set further in than the one above are written as a nested list, each with its wrapped lines."""
    words = page.get_text('words')
    marked = []  # (bullet, the words on its row)
    for mark in sorted((w for w in words if w[4][0] in BULLETS), key=lambda w: (w[1], w[0])):
        row = [w for w in words if w[0] >= mark[0] and mark[1] <= (w[1] + w[3]) / 2 <= mark[3]]
        marked.append((mark, sorted(row, key=lambda w: w[0])))
    levels, wraps, stack, deepest = {}, {}, [], 0
    for mark, row in marked:
        x = mark[0]
        while stack and x < stack[-1] - STEP:
            stack.pop()
        if not stack or x > stack[-1] + FAR:
            stack = [x]
        elif x > stack[-1] + STEP:
            stack.append(x)
        text = _plain(' '.join(w[4] for w in row))
        if text:
            levels.setdefault(text, len(stack) - 1)
            deepest = max(deepest, len(stack) - 1)
            wraps.setdefault(text, _wrapped(words, row))
    if not deepest:
        return content
    out, fenced, item, waiting = [], False, None, []  # the last list line, and the lines that wrap under it
    for line in content.split('\n'):
        fenced ^= line.startswith('```')
        if not fenced and BULLET.match(line) and _plain(line) in levels:
            item, waiting = len(out), list(wraps.get(_plain(line), []))
            line = '  ' * levels[_plain(line)] + '- ' + BULLET.sub('', line)
        elif waiting and ' '.join(line.split()) == waiting[0]:
            out[item] += ' ' + waiting.pop(0)
            del out[item + 1:]  # the blank lines between the two
            continue
        elif line.strip():
            waiting = []
        out.append(line)
    return '\n'.join(out)


def header_first(content, page):
    """A short line at the very top of the page, written further down among its text, is moved to the start."""
    height = page.rect.height
    rows = [(line['bbox'], ' '.join(''.join(span['text'] for span in line['spans']).split()))
            for block in page.get_text('dict')['blocks'] for line in block.get('lines', [])]
    lines = content.split('\n')
    for box, text in rows:
        if box[3] > .07 * height or not text or len(text.split()) > 4 or sum(t == text for _, t in rows) != 1:
            continue
        at = [i for i, line in enumerate(lines) if ' '.join(line.split()) == text]
        first = next((i for i, line in enumerate(lines) if line.strip()), 0)
        if len(at) != 1 or at[0] == first:
            continue
        below = {t for other, t in rows if other[1] >= box[3] and t}
        # only when lines that stand under it on the page are written above it
        if any(' '.join(line.split()) in below for line in lines[:at[0]]):
            del lines[at[0]]
            lines.insert(first, text)
    return '\n'.join(lines)

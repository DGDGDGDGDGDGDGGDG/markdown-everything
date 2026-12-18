"""score.py <truth.json> <folder of per-case Markdown: <name>.md> [label]"""
import json, re, sys
from collections import defaultdict
from pathlib import Path


def normalise(s):
    s = re.sub(r'<sup>(.*?)</sup>', r'^\1', s)
    s = re.sub(r'<sub>(.*?)</sub>', r'_\1', s)
    for _ in range(3):
        s = re.sub(r'\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}', r'(\1)/(\2)', s)
    s = re.sub(r'\\(?:mathrm|text|mathbf|mathit|operatorname)\s*', '', s)
    return re.sub(r'[{}$\\ \t*]', '', s).replace('()', '')


def found(expected, text):
    if '|' in expected:  # a table row: every cell on one line, in order
        pattern = '.*?'.join(re.escape(c) for c in expected.split('|'))
        return any(re.search(pattern, normalise(line)) for line in text.splitlines())
    return expected in normalise(text)


truth = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
tally = defaultdict(lambda: [0, 0])
for case in truth:
    f = Path(sys.argv[2]) / f"{case['name']}.md"
    text = f.read_text(encoding='utf-8') if f.exists() else ''
    for e in case['expected']:
        tally[case['category']][0] += found(e, text)
        tally[case['category']][1] += 1
label = sys.argv[3] if len(sys.argv) > 3 else ''
for category, (ok, n) in tally.items():
    print(f'{label} {category}: {ok}/{n} read correctly')
ok, n = map(sum, zip(*tally.values()))
print(f'{label} TOTAL: {ok}/{n} = {100 * ok / n:.0f}%')

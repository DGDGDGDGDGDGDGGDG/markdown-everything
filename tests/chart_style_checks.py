"""Pie charts, log scales, charts with no tick marks. PDFs were drawn with a plotting library (vector output); none is
a held-out page. Values are only written when the scale or the slice angles make them certain."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pdfengine  # noqa: E402
import structure  # noqa: E402
import vector_chart  # noqa: E402

DATA = ROOT / 'tests' / 'data'


def page(name):
    return pdfengine.open(DATA / f'chart_{name}.pdf')[0]


def drawn(name):
    return '\n'.join('\n'.join(block) for block in vector_chart.read(page(name)))


# A bar that reaches the top edge of the plot keeps its value (it is not taken for a bar standing on the top).
assert 'A = 30; B = 55; C = 12' in drawn('lin'), drawn('lin')

# Pie with names and percentages printed: the printed labels are kept, one per slice.
out = drawn('pie')
for line in ('Rent: 45%', 'Food: 30%', 'Travel: 15%', 'Other: 10%'):
    assert f'- {line}' in out, out
assert '% by angle' not in out and 'Budget' not in out, out
# Percentages printed, names only in a legend: names come from the legend swatches.
out = drawn('pie_pct_legend')
assert '- Rent: 45%' in out and '- Other: 10%' in out, out
# No printed values at all: shares are measured from the slice angles and say so.
out = drawn('pie_legend')
assert '- Rent: 45% by angle' in out and '- Travel: 15% by angle' in out, out
assert '- Tiny: 5% by angle' in drawn('pie2')
# Donuts and pulled-out slices are not read as pies: nothing is written.
assert drawn('donut') == '' and drawn('exploded') == ''

# Log scales: no value is invented from the tick labels (10 with a raised 1, 2, 3 is not 101, 102, 103).
for name in ('semilogy', 'log', 'logl'):
    assert drawn(name) == '', (name, drawn(name))
labels = '\n'.join('\n'.join(c) for c in structure.chart_labels(page('logl')))
assert '10^3, 10^2, 10^1' in labels and 'A: 3' in labels and 'B: 120' in labels and 'C: 4500' in labels, labels
labels = '\n'.join('\n'.join(c) for c in structure.chart_labels(page('log')))
assert '10^3, 10^2, 10^1' in labels and 'Value labels' not in labels, labels

# No tick marks: the printed value labels are kept with their categories, and no scale is made up.
assert drawn('noticks') == ''
labels = '\n'.join('\n'.join(c) for c in structure.chart_labels(page('noticks')))
assert 'A: 31' in labels and 'B: 57' in labels and 'C: 12' in labels, labels
print('chart style checks passed')

"""Formulas on slide pages are read in order in the page's own text, not as scattered pieces.

tests/data/slide_formula_probe.pdf is six made-up LaTeX slides: stacked fractions, sums and integrals with limits,
a long fraction across a narrow page, roots over fractions, and a fraction with a root below inside a sentence.
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import equation_layout  # noqa: E402
import pdfengine  # noqa: E402
from pdf_pipeline import extract_pdf  # noqa: E402

PROBE = ROOT / 'tests' / 'data' / 'slide_formula_probe.pdf'

IN_PLACE = [
    's^2=1/(n−1)∑_{i=1}^n(x_i−x̄)^2',
    'Standard error: SE = (s)/(√n) for the mean',
    'W=∫_0^5(3x^2+2x)dx=150',
    'f̄=1/(b−a)∫_a^bf(x)dx',
    'PV=∑_{t=1}^{10} C_t/(1+r)^t',
    'A=P·r(1+r)^n/((1+r)^n−1)',
    'P(D|+)=(P(+|D)P(D))/(P(+|D)P(D)+P(+|D^c)P(D^c))',
    '=(0.95×0.01)/(0.95×0.01+0.08×0.99)=0.0095/0.0887≈0.107',
    'f(x)=1/σ√2πexp(−(x−µ)^2/2σ^2)',
    'EOQ=√2DS/H=√(2×1200×50)/6=141.4',
    'x̄=∑_{i=1}^5x_i/5=(3+7+8+9+13)/5=8',
]


def body(markdown):
    """The text of each page, without the notes under it."""
    return '\n'.join(page.split('\n\n[')[0] for page in markdown.split('\n## Page '))


def main():
    with tempfile.TemporaryDirectory() as folder:
        extract_pdf(PROBE, Path(folder) / 'out')
        text = body((Path(folder) / 'out' / 'extracted.md').read_text(encoding='utf-8'))
    missing = [line for line in IN_PLACE if line not in text]
    assert not missing, f'not in the page text in order: {missing}'
    assert '| =' not in text, 'a chain of fractions was written as a table'
    # nothing is replaced unless the body lines hold exactly the equation's characters
    kept = 'x\n=\na\nb\nand a word'
    assert equation_layout.put_in_place(kept, ['x=a/c']) == kept
    assert equation_layout.put_in_place(kept, ['x=a/b']) == 'x=a/b\nand a word'
    with pdfengine.open(PROBE) as document:
        placed = []
        equation_layout.equation_text(document[0], placed)
    assert placed == [IN_PLACE[0]], placed
    print('slide formula checks passed')


if __name__ == '__main__':
    main()

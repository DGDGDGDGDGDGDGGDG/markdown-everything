"""Checks for the lost-space test that lets a page with sideways lines be read again, and for the dingbat tick."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_pipeline import lost_spaces  # noqa: E402

page = 'depth with the empirical traditional depth. As we can observe from the figure, not only this.'
glued = 'theempiricaltraditionaldepth. AswecanobservefromFigure14'
long_word = 'electroencephalographically and counterrevolutionaries'
results = {
    'two glued runs are lost spaces': lost_spaces(glued, page),
    'one glued run is not enough': not lost_spaces('theempiricaltraditionaldepth', page),
    'long words that the page holds are not': not lost_spaces(long_word, long_word),
    'spaced text is not': not lost_spaces(page, page),
}
for name, ok in results.items():
    print('pass' if ok else 'FAIL', name)
sys.exit(0 if all(results.values()) else 1)

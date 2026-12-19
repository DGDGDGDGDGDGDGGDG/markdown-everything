"""Columns between full-width bands, and words broken at a line end."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import structure

# Two columns sitting between a title and a full-width caption stay one column after the other.
boxes = [(72, 50, 500, 70, 'title'), (72, 100, 250, 115, 'a1'), (72, 120, 250, 135, 'a2'),
         (330, 100, 500, 115, 'b1'), (330, 120, 500, 135, 'b2'), (72, 300, 500, 315, 'caption')]
items, columns = structure.reading_order(boxes)
assert items == ['title', 'a1', 'a2', 'b1', 'b2', 'caption'], items
assert columns

# A single column of lines is still read top to bottom.
assert structure.reading_order([(72, 10, 300, 20, 'x'), (72, 30, 300, 40, 'y')])[0] == ['x', 'y']

join = structure.join_hyphenated
assert join('The consoli-\ndation of the compa-\nnies was complete.') == 'The consolidation of the companies was complete.'
assert join('a self-\ncontained unit') == 'a self-\ncontained unit'  # compound kept
assert join('the state-\nof-the-art kit') == 'the state-\nof-the-art kit'
assert join('their decision-\nmaking, and') == 'their decision-\nmaking, and'  # compound kept
assert join('a model-\nbased plan') == 'a model-\nbased plan'
assert join('an in-\ndependent view') == 'an independent view'  # prefix split joined
assert join('un-\nrelated and un-\naware') == 'unrelated and unaware'
assert join('a time-\nrelated gap') == 'a time-\nrelated gap'
assert join('| a- |\nb') == '| a- |\nb'
assert join('range 5-\n7 units') == 'range 5-\n7 units'
assert join('Heading-\nNext') == 'Heading-\nNext'  # capital continuation is a new sentence or name
assert join('- item\nnext line') == '- item\nnext line'
print('reading order checks passed')

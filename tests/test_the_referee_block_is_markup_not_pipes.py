"""The referee is in the page's markup, not in a pipe-delimited line that no longer exists.

2026-12-12: ysscores.com/ar/match/5868168 (Real Madrid x Osasuna) serves the referee as
`<div class="title">الحكم</div><div class="content match-info-referees__content">
<a class="match-info-referees__name">أليخاندرو كوينتيرو</a>`, with no `|` anywhere near it. `ys_channel_layer.extract`
only knew the pipe form (`الحكم | <name> |`), so it returned no referee for a page that prints one - and the details
lane counted that as "the source has no referee", which is a different fact and the one that stopped its publish.

The fixture below is the page this was measured on. Its stadium and round came back through the pipe path, so this
test pins the referee: the field the reader was blind to.
"""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import ys_channel_layer as Y

PAGE = '''<div class="match-info-item match-info-referees">
    <div class="title">الحكم</div>
    <div class="content match-info-referees__content">
        <a href="https://www.ysscores.com/ar/referee/1669144/Alejandro-Quintero" target="_blank"
           class="match-info-referees__name">
            أليخاندرو كوينتيرو
        </a>
    </div>
</div>'''


class TheMarkupBlockIsRead(unittest.TestCase):
    def test_the_referee_comes_out_of_the_markup(self):
        self.assertEqual(Y._html_block_value(PAGE, 'الحكم', 'referee'), 'أليخاندرو كوينتيرو')

    def test_a_page_with_no_block_returns_none(self):
        # a block that is not there is not a block that is empty: the caller keeps what it had.
        self.assertIsNone(Y._html_block_value('<div>nothing</div>', 'الحكم', 'referee'))

    def test_the_pipe_form_still_wins_when_it_is_there(self):
        page = '<div>الحكم | سيمون هوبر | ملعب المباراة | سيلهرست بارك |</div>'
        out = Y.extract(page)
        self.assertEqual(out.get('referee'), 'سيمون هوبر')


if __name__ == '__main__':
    unittest.main()

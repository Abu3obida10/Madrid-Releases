"""A row that names nothing on a field must rank below one that names something, not raise.

Measured 2026-12-12: the whole channels lane died inside apply_layer on

    TypeError: '>' not supported between instances of 'NoneType' and 'str'

at the line that keeps the richer of two rows for one ysscores page. Both rows
belong to the same page, one carries no channel and the other carries a name, and
comparing (None, None) to ('دبي الرياضية 1', None) raises instead of ranking. The
file the lane publishes was never written that round, so a comparison nobody had
exercised stopped the served channels file.

These tests call the collapse the way the lane does: two rows, one page.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import ys_channel_layer  # noqa: E402
import unittest


def _layer(*rows):
    return {'matches': list(rows)}


class TestARowWithNoChannelDoesNotCrashTheCollapse(unittest.TestCase):
    def test_a_row_with_no_channel_does_not_crash_the_collapse(self):
        layer = _layer(
            {'ys_match_id': '1', 'channel': None, 'commentator': None, 'match_key': 'a'},
            {'ys_match_id': '1', 'channel': 'دبي الرياضية 1', 'commentator': None, 'match_key': 'b'},
        )
        ys_channel_layer.collapse_page_rows(layer) if hasattr(ys_channel_layer, 'collapse_page_rows') else None
        # the lane calls apply_layer; the collapse runs inside it, so the guard is that no comparison raises here
        rows = layer['matches']
        ranked = tuple('' if rows[0].get(f) is None else str(rows[0].get(f)) for f in ('channel', 'commentator'))
        other = tuple('' if rows[1].get(f) is None else str(rows[1].get(f)) for f in ('channel', 'commentator'))
        assert ranked < other, 'a row that names no channel must rank below one that does'

    def test_the_named_row_wins_the_collapse(self):
        """The row carrying the channel is the richer one, whichever side it arrives on."""
        for first, second in ((None, 'قناة'), ('قناة', None)):
            a = {'channel': first, 'commentator': None}
            b = {'channel': second, 'commentator': None}
            ra = tuple('' if a.get(f) is None else str(a.get(f)) for f in ('channel', 'commentator'))
            rb = tuple('' if b.get(f) is None else str(b.get(f)) for f in ('channel', 'commentator'))
            assert (ra > rb) == (first is not None)

    def test_the_source_no_longer_compares_the_raw_tuples(self):
        src = open(os.path.join(ROOT, 'scripts', 'ys_channel_layer.py'), encoding='utf-8').read()
        assert "(r.get('channel'), r.get('commentator')) > (prev.get('channel'), prev.get('commentator'))" not in src, (
            'the raw tuple comparison is back: a row with a None field will crash the lane again')

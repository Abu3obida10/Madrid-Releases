#!/usr/bin/env python3
"""Every row the source page prints reaches the file, because this file feeds the screen.

Pipeline parent 2026-12-10: build_league_scorers_eg.py cut both tables at fifteen (`sc[:15]`, `asst[:15]`), and the
file it writes is loaded by build_competition_tables.py:1148 to build the served competition_scorers.json. The served
Egyptian cup carried exactly those fifteen names against a page that prints twenty - so the cut was five scorers
missing from the screen, not a display choice.
"""
import datetime as dt
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_league_scorers_eg as B  # noqa: E402


def table(n, start=1):
    """n rows shaped the way parse_table returns them."""
    return [{'rank': i, 'name': 'player %d' % i, 'ys_player_id': 1000 + i, 'photo': None,
             'team_ar': 'team %d' % i, 'nums': [3, 0, 0]} for i in range(start, start + n)]


def run(scorers, assists):
    page = '<html>page</html>'
    with mock.patch.object(B, 'parse_table', return_value=(scorers, assists)), \
         mock.patch.object(B, 'newest_played', return_value=dt.date(2026, 12, 9)):
        return B.build(dt.datetime(2026, 12, 10, 11, 0, tzinfo=dt.timezone.utc),
                       lambda url: page, {}, {}, budget_end=0)


class EveryRowThePagePrintsIsWritten(unittest.TestCase):
    def test_twenty_scorers_stay_twenty(self):
        rows = run(table(20), table(20))
        for row in rows:
            self.assertEqual(20, len(row['scorers']), 'the source printed twenty scorers')
            self.assertEqual(20, len(row['assists']), 'the source printed twenty assists')

    def test_the_tail_rows_are_the_ones_a_cut_would_drop(self):
        rows = run(table(20), table(20))
        names = [r['player_ar'] for r in rows[0]['scorers']]
        self.assertEqual(['player %d' % i for i in range(1, 21)], names)

    def test_a_short_table_is_written_as_short(self):
        """The other direction: nine assists stay nine, and the file does not pad them to a round number."""
        rows = run(table(20), table(9))
        for row in rows:
            self.assertEqual(9, len(row['assists']))

    def test_the_builder_has_no_slice_on_the_tables(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_league_scorers_eg.py'), encoding='utf-8').read()
        for cut in ('sc[:', 'asst[:'):
            self.assertNotIn(cut, src, 'a slice on the table is rows missing from the served file')


if __name__ == '__main__':
    unittest.main()

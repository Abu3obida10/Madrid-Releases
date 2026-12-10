#!/usr/bin/env python3
"""Every row the page prints reaches the file, whatever length the page prints.

A `[:15]` stood in build() from the file's first commit (`28f610555`, no reason recorded beside it). On the كأس مصر
page it dropped ranks 16-20 - five one-goal rows the parser had already read - while this lane's own rule is that a
row on the page and missing from our file is a reader bug, not a source gap. The count here is taken from the page
in the test, not written as a number, so a page that grows or shrinks is still held to the same rule.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_league_scorers_eg as b  # noqa: E402


def nums(*n):
    return ''.join('<div class="rank-col">%d</div>' % x for x in n)


def row(rank, name, pid, team, n):
    cell = '<div class="text"><span>%s</span><p>%s</p></div>' % (name, team)
    return ('<div class="rank-row"><div class="rank-group main"><div class="rank-col number">%d</div>'
            '<div class="rank-col name"><a title="%s" href="https://www.ysscores.com/ar/player/%d/X">'
            '<div class="team-name player-name"><div class="img"><img src="http://p/%d.png"></div>%s</div></a>'
            '</div></div><div class="rank-group matches mr-auto">%s</div></div>'
            % (rank, name, pid, pid, cell, nums(*n)))


def page(scorer_rows, assist_rows):
    """A page as the site prints it: one goals table and one assists table, each a run of rank-row blocks."""
    out = [row(i + 1, 'هداف %d' % (i + 1), 1000 + i, 'فريق %d' % (i + 1), (40 - i, 1, 0))
           for i in range(scorer_rows)]
    out += [row(i + 1, 'صانع %d' % (i + 1), 2000 + i, 'فريق %d' % (i + 1), (40 - i,))
            for i in range(assist_rows)]
    return ''.join(out) + '<span>05-12-2026</span>'


NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)


def build_with(html):
    return b.build(NOW, lambda u: html, {}, {})


def row_for(rows, name):
    return next(r for r in rows if r['competition_ar'] == name)


class EveryRowOnThePage(unittest.TestCase):
    def test_the_file_carries_the_number_of_rows_the_page_prints(self):
        html = page(23, 19)
        parsed_sc, parsed_as = b.parse_table(html)
        rec = row_for(build_with(html), 'كأس مصر')
        self.assertEqual(len(rec['scorers']), len(parsed_sc))
        self.assertEqual(len(rec['assists']), len(parsed_as))
        self.assertEqual((len(rec['scorers']), len(rec['assists'])), (23, 19))

    def test_no_row_the_page_prints_is_left_out(self):
        html = page(23, 19)
        parsed_sc, parsed_as = b.parse_table(html)
        rec = row_for(build_with(html), 'كأس مصر')
        self.assertEqual({r['player_ar'] for r in rec['scorers']}, {r['name'] for r in parsed_sc})
        self.assertEqual({r['player_ar'] for r in rec['assists']}, {r['name'] for r in parsed_as})

    def test_a_longer_page_is_not_capped(self):
        rec = row_for(build_with(page(31, 26)), 'كأس مصر')
        self.assertEqual((len(rec['scorers']), len(rec['assists'])), (31, 26))

    def test_a_shorter_page_is_not_padded(self):
        rec = row_for(build_with(page(4, 3)), 'كأس مصر')
        self.assertEqual((len(rec['scorers']), len(rec['assists'])), (4, 3))

    def test_the_rows_kept_are_the_ones_the_page_ranked(self):
        rec = row_for(build_with(page(23, 19)), 'كأس مصر')
        self.assertEqual([r['rank'] for r in rec['scorers']], list(range(1, 24)))
        self.assertEqual(rec['scorers'][-1]['player_ar'], 'هداف 23')
        self.assertEqual(rec['assists'][-1]['player_ar'], 'صانع 19')


if __name__ == '__main__':
    unittest.main()

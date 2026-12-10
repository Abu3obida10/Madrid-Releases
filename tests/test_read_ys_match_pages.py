"""The ysscores page reader: what it counts, what it skips, and what it does not invent.

The lane reads a page at a time and writes what the page states. Nothing tested it, so the two things that go wrong
quietly - a summary block carried over from an older read, and a field filled with a placeholder - had nothing
standing in their way.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import read_ys_match_pages as R


def ago(hours):
    return (dt.datetime.utcnow() - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


class TheSummaryIsCountedNotCarried(unittest.TestCase):
    def test_a_counts_block_from_an_older_read_is_replaced_by_the_pages_underneath(self):
        """The file arrived claiming 222 pages and 129 stadiums while the pages carried 219 and 154."""
        doc = {'pages': {'1': {'stadium': 'x'}, '2': {'stadium': 'y'}, '3': {'referee': 'z'}},
               'counts': {'pages': 222, 'with_stadium': 129, 'with_referee': 74, 'with_pairs': 146}}
        counts = R.recount(doc)
        self.assertEqual(counts, {'pages': 3, 'with_stadium': 2, 'with_referee': 1, 'with_pairs': 0})

    def test_an_empty_value_is_not_a_value(self):
        doc = {'pages': {'1': {'stadium': '', 'referee': [], 'pairs': {}}}}
        self.assertEqual(R.recount(doc)['with_stadium'], 0)
        self.assertEqual(R.recount(doc)['with_referee'], 0)
        self.assertEqual(R.recount(doc)['with_pairs'], 0)

    def test_a_page_that_is_not_a_document_does_not_count(self):
        doc = {'pages': {'1': None, '2': {'stadium': 'x'}}}
        counts = R.recount(doc)
        self.assertEqual(counts['pages'], 2)
        self.assertEqual(counts['with_stadium'], 1)


class WhatItReadsNext(unittest.TestCase):
    def test_a_page_read_an_hour_ago_is_skipped(self):
        pages = {'fresh': {'read_at_utc': ago(1)}, 'old': {'read_at_utc': ago(72)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['old'])

    def test_the_page_behind_more_drawn_cells_is_read_first(self):
        pages = {'quiet': {'read_at_utc': ago(72)}, 'busy': {'read_at_utc': ago(72)}}
        centre = [{'a_provenance': {'source_label': 'ys_match_page.json#busy'}},
                  {'b_provenance': {'source_label': 'ys_match_page.json#busy'}}]
        self.assertEqual(R.targets_in_order(pages, centre, 2.0), ['busy', 'quiet'])

    def test_between_two_pages_used_alike_the_older_read_goes_first(self):
        pages = {'newer': {'read_at_utc': ago(60)}, 'older': {'read_at_utc': ago(90)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['older', 'newer'])

    def test_a_page_with_no_read_time_is_not_treated_as_fresh(self):
        pages = {'never': {}, 'old': {'read_at_utc': ago(72)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['never', 'old'])


class ThePageSaysWhatItSays(unittest.TestCase):
    def test_the_four_fields_come_out_of_the_markup(self):
        html = ('<span class="mm-league-name">دوري أبطال أوروبا</span>'
                '<span class="mm-league-round">الجولة 5</span>'
                '<div class="title">ملعب المباراة</div><a href="/x">سانتياغو برنابيو</a>'
                '<a class="match-info-referees__name">أحمد الغندور</a>')
        got = R.parse_page(html)
        self.assertEqual(got['comp'], 'دوري أبطال أوروبا')
        self.assertEqual(got['round'], 'الجولة 5')
        self.assertEqual(got['stadium'], 'سانتياغو برنابيو')
        self.assertEqual(got['referee'], 'أحمد الغندور')

    def test_a_field_the_page_does_not_state_is_absent_not_empty(self):
        """An empty string would count as a stadium in every reader that only checks the key exists."""
        got = R.parse_page('<span class="mm-league-name">دوري</span>')
        self.assertEqual(got, {'comp': 'دوري'})


if __name__ == '__main__':
    unittest.main()

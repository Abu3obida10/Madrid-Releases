"""An entry that carries meetings says how many the source held.

The note promises that an entry without `matches_total` carries no rows. One path broke that promise: an entry
rekeyed out of the previous file was copied as it was, so `2026-12-20|16:00|ys:101745|ys:102049` served five
meetings with no total, and the file's own test read it as a lie about the file.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_h2h as h2h  # noqa: E402


class AnEntryWithRowsCarriesItsTotal(unittest.TestCase):
    def test_a_rekeyed_entry_gets_the_total_it_was_missing(self):
        fixtures = [{'match_key': 'k', 'matches': [{'utc': '2023-04-29'}] * 5}]
        out = h2h.entries_say_how_many(fixtures)
        self.assertEqual(out[0]['matches_total'], 5)

    def test_a_total_the_page_stated_is_not_overwritten(self):
        fixtures = [{'match_key': 'k', 'matches': [{'utc': 'x'}] * 10, 'matches_total': 24}]
        out = h2h.entries_say_how_many(fixtures)
        self.assertEqual(out[0]['matches_total'], 24)
        self.assertEqual(len(out[0]['matches']), 10)

    def test_ten_rows_are_carried(self):
        fixtures = [{'match_key': 'k', 'matches': [{'utc': 'x'}] * 14, 'matches_total': 14}]
        out = h2h.entries_say_how_many(fixtures)
        self.assertEqual(len(out[0]['matches']), 10)

    def test_an_entry_with_no_rows_is_left_alone(self):
        fixtures = [{'match_key': 'k', 'state': 'no_rows'}]
        out = h2h.entries_say_how_many(fixtures)
        self.assertNotIn('matches_total', out[0])


if __name__ == '__main__':
    unittest.main()

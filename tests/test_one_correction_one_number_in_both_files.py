#!/usr/bin/env python3
"""One proved correction must publish one number in both served files.

Owner 2026-12-17 (parent 22:11 Cairo): build_match_details_feed.py did not import score_corrections.json at all, so the
index took the number its own read left behind - Trabzonspor x Jablonec read 0-1 in match_center.json (before the
correction) and 0-1 in match_details/index.json while both pages say 2-0. The rule has to hold on both writers, and the
only way to know it does is to run the same correction through both.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as C
import build_match_details_feed as D

KEY = '2026-12-10|17:45|ys:9752|ys:7758'
CORR = {
    'match_key': KEY, 'home': 2, 'away': 0,
    'superseded': {'home': 0, 'away': 1, 'source': 'live-lane/365scores', 'as_of': '2026-12-16T08:21:09Z'},
    'source_url': 'https://www.bbc.com/sport/football/live/cmjwjzpdl724t',
    'read_at_utc': '2026-12-17T18:30:00Z', 'source': 'bbc.com',
}


class TheSameCorrectionTheSameNumber(unittest.TestCase):
    def test_the_centre_row_and_the_details_row_end_on_one_number(self):
        centre = {'match_key': KEY, 'score_home': 0, 'score_away': 1,
                  'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores',
                            'as_of': '2026-12-16T08:21:09Z'}}
        self.assertEqual(C.apply_score_corrections(centre, CORR), 1)
        details = {'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores',
                             'as_of': '2026-12-16T08:21:09Z',
                             'conflict_note': 'the two sources were left as they are'}}
        self.assertTrue(D.apply_a_proved_correction(details, CORR))
        self.assertEqual((centre['score_home'], centre['score_away']), (2, 0))
        self.assertEqual((details['score']['home'], details['score']['away']), (2, 0))
        self.assertEqual((centre['score']['home'], centre['score']['away']),
                         (details['score']['home'], details['score']['away']))

    def test_both_rows_name_the_same_page_and_the_same_superseded_values(self):
        centre = {'match_key': KEY, 'score_home': 0, 'score_away': 1, 'score': {'home': 0, 'away': 1}}
        C.apply_score_corrections(centre, CORR)
        details = {'score': {'home': 0, 'away': 1}}
        D.apply_a_proved_correction(details, CORR)
        for row in (centre, details):
            self.assertEqual(row['score']['verified_url'], CORR['source_url'])
            self.assertEqual(row['score']['superseded'], CORR['superseded'])
            self.assertEqual(row['score']['as_of'], CORR['read_at_utc'])

    def test_the_details_row_says_its_score_is_verified_and_drops_the_conflict_note(self):
        details = {'score': {'home': 0, 'away': 1, 'conflict_note': 'x'}}
        D.apply_a_proved_correction(details, CORR)
        self.assertIs(details['score_verified'], True)
        self.assertEqual(details['score_source_state'], 'sourced')
        self.assertNotIn('conflict_note', details['score'])

    def test_the_index_map_pass_returns_the_keys_it_wrote(self):
        rows = {KEY: {'score': {'home': 0, 'away': 1}}, 'other|key': {'score': {'home': 1, 'away': 1}}}
        done = D.apply_the_proved_corrections(rows, {KEY: CORR})
        self.assertEqual(done, [KEY])
        self.assertEqual(rows['other|key']['score'], {'home': 1, 'away': 1})

    def test_the_feed_reads_the_shared_file_and_not_its_own_copy(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                               'build_match_details_feed.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn('import score_corrections', src)


if __name__ == '__main__':
    unittest.main()

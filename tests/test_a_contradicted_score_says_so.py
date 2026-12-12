"""A score a source contradicts says `contradicted` and carries the other number, not `unverified`.

Owner 2026-12-12 (parent): a row published `score_absent: unverified` while 365scores said 2-0 and the row held 0-1.
`unverified` reads as "nobody knows"; the truth was "the source says something else", and a reader who is told the
first waits, while a reader who is told the second drops the number.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402


class AContradictedScoreIsNamed(unittest.TestCase):
    def test_a_disagreeing_page_is_contradicted_and_its_numbers_travel(self):
        rows = [{'match_key': 'k', 'score_home': 0, 'score_away': 1,
                 'score_verification': {'source': '365scores', 'source_url': 'https://x', 'agrees': False,
                                        'home': 2, 'away': 0}}]
        counts = B.annotate_score_source_state(rows)
        self.assertEqual('contradicted', rows[0]['score_source_state'])
        self.assertEqual({'home': 2, 'away': 0}, {k: rows[0]['score_contradicted_by'][k] for k in ('home', 'away')})
        self.assertEqual('365scores', rows[0]['score_contradicted_by']['source'])
        self.assertEqual(1, counts['contradicted'])

    def test_a_value_with_no_page_behind_it_is_still_unverified(self):
        rows = [{'match_key': 'k', 'score_home': 1, 'score_away': 1}]
        B.annotate_score_source_state(rows)
        self.assertEqual('unverified', rows[0]['score_source_state'])
        self.assertNotIn('score_contradicted_by', rows[0])

    def test_an_agreeing_page_is_sourced(self):
        rows = [{'match_key': 'k', 'score_home': 2, 'score_away': 0,
                 'score_verification': {'source': '365scores', 'agrees': True, 'home': 2, 'away': 0}}]
        B.annotate_score_source_state(rows)
        self.assertEqual('sourced', rows[0]['score_source_state'])

    def test_no_score_is_no_state(self):
        rows = [{'match_key': 'k', 'score_home': None, 'score_away': None}]
        B.annotate_score_source_state(rows)
        self.assertIsNone(rows[0]['score_source_state'])


if __name__ == '__main__':
    unittest.main()

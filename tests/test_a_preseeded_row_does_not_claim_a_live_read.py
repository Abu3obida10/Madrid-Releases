"""source describes the read that produced the value, not the read that should have produced it.

Measured on the served centre at 2026-12-11T14:38Z: 29 rows carried state preseeded_from_channels and a score
stamped live-lane/365scores, read 1,253 minutes after kickoff. The source said the live lane had read the score; the
row's own state and read time say it cannot have. A row that names the wrong source cannot be checked by anyone.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


def _row(state='preseeded_from_channels', source='live-lane/365scores', before_end=False):
    return {'match_key': 'k', 'state': state, 'status': 'finished', 'kickoff_utc': '2026-12-10T17:45:00Z',
            'score_home': 0, 'score_away': 1,
            'score': {'home': 0, 'away': 1, 'source': source, 'as_of': '2026-12-11T14:38:15Z'},
            '_force_before_end': before_end}


class PreseededSource(unittest.TestCase):
    def test_a_preseeded_row_loses_the_live_lane_label(self):
        rows = [_row()]
        b.annotate_score_read(rows)
        self.assertEqual(rows[0]['score']['source'], 'unverified')
        self.assertEqual(rows[0]['score']['source_was'], 'live-lane/365scores')

    def test_a_preseeded_row_read_before_the_end_keeps_it(self):
        rows = [_row()]
        rows[0]['score_read_minutes'] = 30
        # a live read: the row is not the shape this rule targets when it really was read live
        rows[0]['state'] = 'live'
        b.annotate_score_read(rows)
        self.assertEqual(rows[0]['score']['source'], 'live-lane/365scores')

    def test_a_row_with_another_source_is_untouched(self):
        rows = [_row(source='filgoal')]
        b.annotate_score_read(rows)
        self.assertEqual(rows[0]['score']['source'], 'filgoal')


if __name__ == '__main__':
    unittest.main()

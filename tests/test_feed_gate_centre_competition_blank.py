"""A centre row with no competition is counted where the gap is, not written onto every reader's row.

2026-12-10: `competition_absent` was a marker on the row meaning "the source says this match has no competition".
The centre has never published that case (0 of 699 rows blank), so the marker was dead: no reader, no live
instance, one synthetic test. It left the code, and the gap it described is counted here instead.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import validate_feeds as V  # noqa: E402

CTX = {'now': dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc), 'channels': ({},)}


def _row(key, competition):
    return (key, {'match_key': key, 'competition_ar': competition, 'channel_ar': None,
                  'status': 'scheduled', 'status_note': 'scheduled by the source',
                  'kickoff_utc': '2026-12-11T20:00:00Z'})


class TheCentrePublishingNoCompetitionIsCounted(unittest.TestCase):

    def _run(self, rows):
        res = {'errors': [], 'metrics': {}, 'warnings': []}
        V.check_match_center(res, rows, CTX)
        return res

    def test_a_blank_competition_is_counted_and_names_the_row(self):
        res = self._run([_row('a', 'الدوري المصري'), _row('b', '  ')])
        metric = res['metrics'].get('centre_competition_blank')
        self.assertIsNotNone(metric)
        self.assertEqual((metric['count'], metric['total']), (1, 2))
        self.assertEqual(metric['rows'], ['b'])
        warned = [w for w in res['warnings'] if w.get('check') == 'centre_competition_blank']
        self.assertEqual(len(warned), 1, 'a gap on the centre is reported once, with its key')

    def test_a_clean_centre_says_nothing(self):
        res = self._run([_row('a', 'الدوري المصري')])
        self.assertEqual(res['metrics']['centre_competition_blank']['count'], 0)
        self.assertEqual([w for w in res['warnings'] if w.get('check') == 'centre_competition_blank'], [])

    def test_the_check_is_classified_and_does_not_block(self):
        self.assertIn('centre_competition_blank', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('centre_competition_blank'),
                         'an empty label shows an empty line; it does not break or lie')


if __name__ == '__main__':
    unittest.main()

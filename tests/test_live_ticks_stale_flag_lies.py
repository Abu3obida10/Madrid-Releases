"""A row that says stale: false while its own fields say it may be wrong.

Owner 2026-12-09 (parent 16:01): "الفلاج الكدّاب يبان النهاردة، صفر تغيير في السلوك." The worker computes stale only
for rows in play, so a row frozen at a suspension carries stale: false by construction.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

FILE_TIME = '2026-12-09T12:00:00Z'
LIVE = '2026-12-09T11:30:00Z'
OLD = '2026-12-06T12:30:32.825Z'


def run(rows):
    res = {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'status': 'ok'}
    ctx = {'doc': {'generated_utc': FILE_TIME}, 'now': V.parse_iso(FILE_TIME)}
    V.check_stale_flag_honesty(res, rows, V.SPECS['live_ticks.json'], ctx)
    return res


class StaleFlagLies(unittest.TestCase):
    def test_a_stopped_row_claiming_fresh_blocks_while_live(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended', 'stale': False, 'minute_at': LIVE})])
        e = res['errors'][0]
        self.assertEqual((e['check'], e['count'], e['sample']), ('stale_flag_lies', 1, ['a']))
        self.assertTrue(e['blocking'])

    def test_a_disputed_row_claiming_fresh_is_named(self):
        res = run([('a', {'status': 'FT', 'stale': False, 'minute_at': OLD,
                          'confidence': {'score': 'disputed'}})])
        self.assertEqual(res['errors'][0]['check'], 'stale_flag_lies')
        self.assertFalse(res['errors'][0]['blocking'])

    def test_an_honest_row_is_silent(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Ended', 'stale': False, 'minute_at': OLD,
                          'confidence': {'score': 'single'}})])
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['stale_flag_lies']['count'], 0)

    def test_a_row_that_makes_no_claim_is_not_asked(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended', 'minute_at': LIVE})])
        self.assertEqual(res['errors'], [])

    def test_an_honest_postponed_row_is_not_the_lie(self):
        res = run([('p', {'status': 'POSTPONED', 'status_text': 'Postponed', 'stale': False,
                          'home_goals': None, 'away_goals': None, 'minute_at': LIVE})])
        self.assertEqual(res['errors'], [])

    def test_a_row_already_marked_stale_is_not_the_lie(self):
        res = run([('a', {'status': 'FT', 'status_text': 'Suspended', 'stale': True, 'minute_at': LIVE})])
        self.assertEqual(res['errors'], [])

    def test_the_name_is_classified(self):
        self.assertIn('stale_flag_lies', V.REPORTING_CHECKS)
        self.assertNotIn('stale_flag_lies', V.BLOCKING_CHECKS)


if __name__ == '__main__':
    unittest.main()

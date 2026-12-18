"""A row that failed to be read stays failed until a read succeeds.

Owner 2026-12-18 (parent 06:31 EET): run 50220890995 rebuilt data/row_page_reads.json while ysscores answered 500
site-wide. Nine rows main carried under `failed` - every one of them a fixture of the day - were not attempted at
all, the rebuild wrote `failed: []`, and the content guard refused the push with "9 removal(s) that no `removed:`
line declares". The nine had not been fixed; they had stopped being mentioned. A row leaves `failed` when it is
read and the read succeeds, and for no other reason.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import read_row_pages as R  # noqa: E402


class TheCarryForward(unittest.TestCase):
    def test_a_row_nobody_tried_this_cycle_stays_and_says_so(self):
        previous = [{'match_key': 'k1', 'source_url': 'u', 'error': 'HTTP Error 500', 'read_at_utc': '2026-12-18T03:00:00Z'}]
        kept = R.carry_failed_forward(previous, set(), [])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]['match_key'], 'k1')
        self.assertTrue(kept[0]['not_retried_this_cycle'])
        self.assertEqual(kept[0]['last_attempt_at'], '2026-12-18T03:00:00Z')

    def test_a_row_that_was_tried_and_read_is_gone(self):
        previous = [{'match_key': 'k1', 'source_url': 'u', 'error': 'HTTP Error 500', 'read_at_utc': '2026-12-18T03:00:00Z'}]
        kept = R.carry_failed_forward(previous, {'k1'}, [])
        self.assertEqual(kept, [], 'a row that was read and succeeded is still listed as failed')

    def test_a_row_that_failed_again_is_the_new_row_only(self):
        previous = [{'match_key': 'k1', 'error': 'old', 'read_at_utc': '2026-12-18T03:00:00Z'}]
        fresh = [{'match_key': 'k1', 'error': 'HTTP Error 500', 'read_at_utc': '2026-12-18T06:00:00Z'}]
        kept = R.carry_failed_forward(previous, {'k1'}, fresh)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]['read_at_utc'], '2026-12-18T06:00:00Z')
        self.assertNotIn('not_retried_this_cycle', kept[0])


class TheBuildKeepsTheRow(unittest.TestCase):
    """The case the guard caught: the reader answers 500, and the row that was already failed must survive."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(self.dir, ignore_errors=True))
        os.makedirs(os.path.join(self.dir, 'data'), exist_ok=True)
        # 48 hours out, and the cycle looks 24 hours ahead: this row is not attempted at all, which is exactly what
        # happened to the nine on 2026-12-18 when the source answered 500 and the pass never reached them.
        kickoff = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=48)).strftime('%Y-%m-%dT%H:%M:%SZ')
        centre = {'matches': [{'match_key': '2026-12-18|13:00|ys:1|ys:2', 'kickoff_utc': kickoff,
                               'candidate_url': 'https://www.ysscores.com/ar/match/1/a-vs-b'}]}
        with open(os.path.join(self.dir, 'match_center.json'), 'w', encoding='utf-8') as fh:
            json.dump(centre, fh)
        self.out = os.path.join(self.dir, 'data', 'row_page_reads.json')
        with open(self.out, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'row-page-reads/1',
                       'failed': [{'match_key': '2026-12-18|13:00|ys:1|ys:2', 'source_url': 'u',
                                   'error': 'HTTP Error 500: Internal Server Error',
                                   'read_at_utc': '2026-12-18T03:00:00Z'}],
                       'reads': {}}, fh)
        self.saved = (R.ROOT, R.OUT)

    def tearDown(self):
        R.ROOT, R.OUT = self.saved

    def test_a_failed_row_survives_a_cycle_where_the_page_could_not_be_reached(self):
        R.ROOT, R.OUT = self.dir, self.out

        def boom(url, timeout=None):
            raise urllib.error.HTTPError(url, 500, 'Internal Server Error', None, None)

        real_get = R._get
        R._get = boom
        try:
            R.main(['--pause', '0', '--max-pages', '5', '--hours', '24'])
        finally:
            R._get = real_get
        doc = json.load(open(self.out, encoding='utf-8'))
        keys = [r.get('match_key') for r in doc['failed']]
        self.assertIn('2026-12-18|13:00|ys:1|ys:2', keys, 'a row that was already failed disappeared from the file')
        row = [r for r in doc['failed'] if r.get('match_key') == '2026-12-18|13:00|ys:1|ys:2'][0]
        self.assertTrue(row.get('not_retried_this_cycle'), 'the carried row does not say it was not tried')
        self.assertEqual(row.get('last_attempt_at'), '2026-12-18T03:00:00Z', 'the old attempt time was lost')
        self.assertNotIn('2026-12-18|13:00|ys:1|ys:2', doc['reads'], 'a page that answered 500 was recorded as read')


if __name__ == '__main__':
    unittest.main()

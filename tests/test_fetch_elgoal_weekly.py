"""The half that was missing: something has to go and read the page.

Owner 2026-12-10 (parent): elgoal_weekly.py parses, matches and applies, and build_match_center.py calls it on
every build - and nothing fetched the page, so the snapshot stood at 2026-12-09T22:16:00Z while the centre reported
success. The writer is tested here: a fetch that cannot happen marks the snapshot with its own attempt count
instead of leaving yesterday's read looking like today's.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fetch_elgoal_weekly as F  # noqa: E402

PAGE = '\n'.join([
    '# معلقين مباريات اليوم 2026-12-10',
    '| المباراة | القناة | المعلق | القاهرة |',
    '| أندرلخت × هوفنهايم | beIN Xtra 2 | منتصر الأزهري | 19:45 |',
])


ROWS = [{'date': '2026-12-10', 'cairo_time': '19:45', 'competition_ar': 'الدوري الأوروبي',
         'home_ar': 'أندرلخت', 'away_ar': 'هوفنهايم', 'channel_ar': 'beIN Xtra 2',
         'commentator_ar': 'منتصر الأزهري'}]


class AFetchThatHappens(unittest.TestCase):
    def test_the_rows_the_page_states_are_written_with_the_time_they_were_read(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=list(ROWS)):
            doc = F.build_doc(PAGE, {'rule': 'the rule the file already carried'}, at='2026-12-10T12:00:00Z')
        self.assertEqual('2026-12-10T12:00:00Z', doc['read_at_utc'])
        self.assertEqual(['2026-12-10'], doc['covers_dates'])
        self.assertTrue(doc['rows'])
        self.assertEqual('the rule the file already carried', doc['rule'])
        self.assertNotIn('fetch_failed', doc)

    def test_a_successful_fetch_clears_an_older_failure(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=list(ROWS)):
            doc = F.build_doc(PAGE, {'fetch_failed': {'at': '2026-12-09T00:00:00Z', 'attempts': 4}},
                              at='2026-12-10T12:00:00Z')
        self.assertNotIn('fetch_failed', doc)


class AFetchThatDoesNotHappen(unittest.TestCase):
    def test_the_snapshot_keeps_its_rows_and_says_how_old_they_are(self):
        prev = {'read_at_utc': '2026-12-09T22:16:00Z', 'rows': [{'home_ar': 'أ'}]}
        doc = F.fail(prev, RuntimeError('timed out'), at='2026-12-10T12:00:00Z')
        self.assertEqual('2026-12-09T22:16:00Z', doc['read_at_utc'])
        self.assertEqual(1, len(doc['rows']))
        self.assertEqual(1, doc['fetch_failed']['attempts'])
        self.assertIn('timed out', doc['fetch_failed']['error'])
        self.assertTrue(doc['fetch_failed']['note'])

    def test_every_attempt_is_counted(self):
        prev = {'read_at_utc': '2026-12-09T22:16:00Z', 'fetch_failed': {'attempts': 2}}
        doc = F.fail(prev, RuntimeError('403'), at='2026-12-10T12:00:00Z')
        self.assertEqual(3, doc['fetch_failed']['attempts'])

    def test_a_page_that_parsed_to_nothing_is_a_failure_not_an_empty_week(self):
        with mock.patch.object(F.elgoal_weekly, 'parse_page', return_value=[]):
            with mock.patch.object(F, 'get', return_value='<html>nothing</html>'):
                with mock.patch.object(F, 'SNAPSHOT', os.path.join(tempfile.mkdtemp(), 'e.json')):
                    self.assertEqual(1, F.main([]))


if __name__ == '__main__':
    unittest.main()

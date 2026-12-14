"""The channel filgoal's own match page printed is a row of its own, and a page outside the window says so.

Owner 2026-12-10 (parent 14:03): the filgoal lane was a name on SOURCES with no reader, so the health line
said `reader not built yet` on every run while the page store already carried a channel for 163 fixtures.
Three things had to be true at once for a row to be honest: it is attributed to the lane that read it
(`filgoal:aux.channel`), it is placed only for a fixture the centre carries, and a page for a fixture the
centre does not carry is counted with its own kickoff instead of being dropped and forgotten.

The rule here is the centre's window, not a date computed in this file: a fixture the centre carries is a row
whatever its date, and one it does not carry is `out_of_scope` whatever its date. A test that pinned a date
would go red every midnight; this one pins the rule.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as CM  # noqa: E402


def page(channel='beIN SPORTS 1', commentator='عصام الشوالي', kickoff='2026-12-10T17:00:00'):
    return {'source_url': 'https://www.filgoal.com/matches/375953', 'read_at_utc': '2026-12-10T06:49:46Z',
            'aux': {'channel': channel, 'commentator': commentator, 'datetime': '10 ديسمبر 2026 17:00'},
            'matched_on': {'kickoff_cairo': kickoff, 'slug': 'مباراة'}, 'filgoal_match_id': '375953'}


class FilgoalLane(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'filgoal_match_pages.json')
        self._saved = CM.FILGOAL_PAGES
        CM.FILGOAL_PAGES = self.path

    def tearDown(self):
        CM.FILGOAL_PAGES = self._saved

    def store(self, matches):
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump({'generated_at': '2026-12-10T11:40:16Z', 'matches': matches}, f, ensure_ascii=False)

    def test_the_lane_is_a_source_with_a_reader(self):
        self.assertIn('filgoal:aux.channel', CM.SOURCES)
        self.assertNotIn('filgoal', CM.SOURCES)

    def test_a_page_for_a_fixture_the_centre_carries_is_a_row(self):
        self.store({'2026-12-10|17:00|a|b': page()})
        out, health = CM.read_filgoal([{'match_key': '2026-12-10|17:00|a|b'}])
        self.assertEqual(health['rows_contributed'], 1)
        rec = out['2026-12-10|17:00|a|b'][0]
        self.assertEqual(rec['channel'], 'beIN SPORTS 1')
        self.assertEqual(rec['commentator'], 'عصام الشوالي')
        self.assertEqual(rec['lane'], 'filgoal:aux.channel')

    def test_the_row_reaches_the_file_carrying_this_lane_as_its_source(self):
        rec = {'platform': None, 'channel': 'beIN SPORTS 1', 'commentator': 'عصام الشوالي',
               'lane': 'filgoal:aux.channel'}
        merged = CM.merge_match({'filgoal:aux.channel': [rec]}, {'beinsports1': 'beIN SPORTS 1'})
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]['_attr']['sources'], ['filgoal:aux.channel'])
        self.assertEqual(merged[0]['channel'], 'beIN SPORTS 1')

    def test_a_page_outside_the_window_is_counted_with_its_date_not_dropped(self):
        self.store({'2026-11-29|16:00|c|d': page(channel='On Sport', kickoff='2026-11-29T16:00:00')})
        out, health = CM.read_filgoal([{'match_key': '2026-12-10|17:00|a|b'}])
        self.assertEqual(out, {})
        self.assertEqual(health['out_of_scope'], 1)
        self.assertEqual(health['out_of_scope_newest'], '2026-11-29T16:00:00')
        self.assertEqual(health['out_of_scope_sample'][0]['channel'], 'On Sport')
        self.assertEqual(health['out_of_scope_sample'][0]['match_key'], '2026-11-29|16:00|c|d')

    def test_a_page_that_failed_is_not_an_out_of_scope_row(self):
        self.store({'2026-11-29|16:00|c|d': {'error': 'no_candidate_page_verified', 'tried': ['1', '2']}})
        out, health = CM.read_filgoal([{'match_key': '2026-12-10|17:00|a|b'}])
        self.assertEqual(out, {})
        self.assertEqual(health['out_of_scope'], 0)
        self.assertEqual(health['pages_with_channel'], 0)

    def test_a_page_with_no_channel_contributes_nothing(self):
        self.store({'2026-12-10|17:00|a|b': {'aux': {'stadium': 'استاد السويس'}, 'read_at_utc': '2026-12-10T06:49:46Z'}})
        out, health = CM.read_filgoal([{'match_key': '2026-12-10|17:00|a|b'}])
        self.assertEqual(out, {})
        self.assertEqual(health['rows_contributed'], 0)
        self.assertEqual(health['pages_read'], 1)

    def test_a_missing_store_is_a_refusal_not_an_empty_run(self):
        out, health = CM.read_filgoal([{'match_key': 'x'}])
        self.assertFalse(health['ok'])
        self.assertEqual(out, {})


if __name__ == '__main__':
    unittest.main()

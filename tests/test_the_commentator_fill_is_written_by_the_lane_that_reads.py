"""The commentator fill is written by the lane that opens the page.

2026-12-10: pipeline/commentator_fill.json was generated_at 2026-12-07T19:18:32Z with window_hours 6, and nothing
in the repo wrote it. The channels writer reads it every cycle as if it were today's, so the commentator half of
that writer had an input that stopped two days earlier and nobody could see it from the file. These tests pin the
two things that make the fix real: the file is written from the read the lane just made, and the reader reads what
the writer writes without either side changing shape.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import commentator_job as J  # noqa: E402
import merge_channel_fill as M  # noqa: E402

STAMP = '2026-12-10T10:00:00Z'

CENTRE = {'updated_at': '2026-12-10T09:59:00Z', 'matches': [
    {'match_key': '2026-12-10|18:00|ys:1|ys:2', 'competition_ar': 'الدوري المصري', 'home_ar': 'غزل المحلة',
     'away_ar': 'الأهلي المصري', 'kickoff_utc': '2026-12-10T18:00:00Z', 'channel_state': 'announced',
     'commentator_ar': 'بلال علام', 'commentator_read_at_utc': '2026-12-09T20:04:26Z',
     'source_url': 'https://www.ysscores.com/ar/match/1/x',
     'commentators': [{'channel_ar': 'أون سبورت', 'commentator_ar': 'بلال علام'}]},
    {'match_key': '2026-12-10|17:45|ys:3|ys:4', 'competition_ar': 'الدوري الأوروبي', 'home_ar': 'سيليي',
     'away_ar': 'أولمبياكوس', 'kickoff_utc': '2026-12-10T17:45:00Z', 'channel_state': 'announced',
     'commentator_ar': None, 'commentator_read_at_utc': '2026-12-09T18:12:51Z',
     'source_url': 'https://www.ysscores.com/ar/match/3/x',
     'commentators': [{'channel_ar': 'beIN Xtra 5', 'commentator_ar': None}]},
]}
LIVE = {'rows': []}
KEYS = {'2026-12-10|18:00|ys:1|ys:2', '2026-12-10|17:45|ys:3|ys:4', '2026-12-10|19:00|ys:5|ys:6'}


class TheFill(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self._root = J.ROOT
        J.ROOT = self.d
        self._cf = M.COMMENTATOR_FILL
        M.COMMENTATOR_FILL = os.path.join(self.d, 'pipeline', 'commentator_fill.json')

    def tearDown(self):
        J.ROOT = self._root
        M.COMMENTATOR_FILL = self._cf

    def write(self, failed=(), stamp=STAMP):
        doc = J.fill_doc(CENTRE, LIVE, KEYS, set(failed), stamp, 30, prev=J.read_fill())
        J.write_fill(doc)
        return doc, json.load(open(M.COMMENTATOR_FILL, encoding='utf-8'))

    def test_the_reader_reads_what_the_writer_writes(self):
        _, on_disk = self.write()
        notes = M.load_commentator_notes()
        self.assertEqual(sorted(notes), sorted(['2026-12-10|18:00|ys:1|ys:2', '2026-12-10|17:45|ys:3|ys:4']))
        self.assertEqual(notes['2026-12-10|18:00|ys:1|ys:2']['note_state'], 'announced')
        self.assertEqual(notes['2026-12-10|18:00|ys:1|ys:2']['commentator_ar'], 'بلال علام')
        # the reader takes display (or note_ar) as the sentence the row carries
        self.assertTrue(notes['2026-12-10|17:45|ys:3|ys:4']['display'])

    def test_a_row_with_no_name_says_it_in_the_agreed_words(self):
        doc, _ = self.write()
        row = [r for r in doc['rows'] if r['match_key'] == '2026-12-10|17:45|ys:3|ys:4'][0]
        self.assertEqual(row['state'], 'not_published_yet')
        self.assertEqual(row['note_state'], 'not_published_yet')
        self.assertEqual(row['note_ar'], 'لسه ما اتعلنوش')
        self.assertEqual(row['display'], 'القناة والمعلق لسه ما اتعلنوش')
        self.assertIsNone(row['commentator_ar'])

    def test_a_page_nobody_could_open_is_not_a_page_that_said_nothing(self):
        doc, _ = self.write(failed={'2026-12-10|17:45|ys:3|ys:4'})
        row = [r for r in doc['rows'] if r['match_key'] == '2026-12-10|17:45|ys:3|ys:4'][0]
        self.assertEqual(row['state'], 'lookup_failed')
        self.assertIsNone(row['note_ar'])
        self.assertIsNone(row['display'])
        self.assertEqual(doc['summary']['failed'], 1)

    def test_a_fixture_with_no_row_anywhere_is_not_invented(self):
        doc, _ = self.write()
        self.assertNotIn('2026-12-10|19:00|ys:5|ys:6', [r['match_key'] for r in doc['rows']])

    def test_the_file_says_what_it_covers(self):
        _, on_disk = self.write()
        self.assertEqual(on_disk['ahead_hours'], 30)
        self.assertNotIn('window_hours', on_disk)
        self.assertEqual(on_disk['center_updated_at'], '2026-12-10T09:59:00Z')
        self.assertEqual(on_disk['summary']['rows'], 2)
        self.assertEqual(on_disk['summary']['named'], 1)

    def test_the_two_clocks_say_two_different_things(self):
        # this cycle read no page: both rows were read on 2026-12-09, so generated_at is that read, not the write
        _, first = self.write()
        self.assertEqual(first['generated_at'], '2026-12-09T20:04:26Z')
        self.assertEqual(first['written_at'], STAMP)
        # a later cycle that also read nothing moves written_at and leaves generated_at exactly where it was
        _, second = self.write(stamp='2026-12-10T11:00:00Z')
        self.assertEqual(second['generated_at'], '2026-12-09T20:04:26Z')
        self.assertEqual(second['written_at'], '2026-12-10T11:00:00Z')

    def test_a_cycle_that_opened_a_page_moves_the_read_clock(self):
        centre = json.loads(json.dumps(CENTRE))
        centre['matches'][0]['commentator_read_at_utc'] = STAMP
        J.write_fill(J.fill_doc(centre, LIVE, KEYS, set(), STAMP, 30, prev=J.read_fill()))
        on_disk = json.load(open(M.COMMENTATOR_FILL, encoding='utf-8'))
        self.assertEqual(on_disk['generated_at'], STAMP)
        self.assertEqual(on_disk['written_at'], STAMP)

    def test_every_row_says_when_its_own_page_was_read(self):
        doc, _ = self.write()
        self.assertEqual([r['read_at'] for r in doc['rows']],
                         ['2026-12-09T18:12:51Z', '2026-12-09T20:04:26Z'])

    def test_the_row_carries_the_page_and_the_read_time_it_came_from(self):
        doc, _ = self.write()
        row = [r for r in doc['rows'] if r['match_key'] == '2026-12-10|18:00|ys:1|ys:2'][0]
        self.assertEqual(row['page_url'], 'https://www.ysscores.com/ar/match/1/x')
        self.assertEqual(row['sources'][0]['read_at'], '2026-12-09T20:04:26Z')
        self.assertEqual(row['kickoff_cairo'], '2026-12-10 20:00')

    def test_one_page_read_twice_is_still_one_source(self):
        doc, _ = self.write()
        row = [r for r in doc['rows'] if r['match_key'] == '2026-12-10|18:00|ys:1|ys:2'][0]
        self.assertFalse(row['confirmed_by_two_independent'])


if __name__ == '__main__':
    unittest.main()

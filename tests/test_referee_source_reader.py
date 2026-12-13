"""The referee the centre draws comes from data/referee_source.json, and from nowhere else.

2026-12-13 (parent 03:23): the referee lane had a writer and no reader. 210 fixtures carried a referee in that file
while the screen drew an empty cell, and nothing in the suite would have noticed - the file was written, the tests
were green, the field was blank. So these tests hold the two directions that matter: a name in the file reaches the
row with the page and the read time behind it, and a row that says there is no referee is not turned into one.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as C


def write_file(rows):
    fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump({'schema': 'referee-source/1', 'rows': rows}, fh, ensure_ascii=False)
    fh.close()
    return fh.name


class TheCentreReadsTheNameFromTheRefereeFile(unittest.TestCase):
    def test_a_present_row_puts_the_name_on_the_row_with_its_page_and_read_time(self):
        path = write_file([{
            'match_key': '2026-12-13|16:30|ys:8226|ys:9823', 'state': 'present',
            'referee': 'طارق مجدي', 'referee_source': 'ysscores',
            'source_url': 'https://www.ysscores.com/ar/match/5996781/x',
            'read_at_utc': '2026-12-13T01:13:26Z'}])
        try:
            index = C.load_referee_source(path)
            rec = {'match_key': '2026-12-13|16:30|ys:8226|ys:9823'}
            filled = C.apply_referee_source(rec, index.get(rec['match_key']))
        finally:
            os.unlink(path)
        self.assertEqual(1, filled)
        self.assertEqual('طارق مجدي', rec['referee_ar'])
        prov = rec.get('referee_ar_provenance') or {}
        self.assertEqual('ysscores', prov.get('source'))
        self.assertEqual('data/referee_source.json', prov.get('source_label'))
        self.assertEqual('https://www.ysscores.com/ar/match/5996781/x', prov.get('source_url'))
        self.assertEqual('2026-12-13T01:13:26Z', prov.get('read_at_utc'))

    def test_a_row_that_says_there_is_no_referee_is_not_turned_into_one(self):
        path = write_file([{
            'match_key': '2026-12-14|18:00|ys:101745|ys:139526', 'state': 'absent',
            'reason': 'page_has_no_referee',
            'source_url': 'https://www.ysscores.com/ar/match/5996785/x',
            'read_at_utc': '2026-12-11T15:36:31Z'}])
        try:
            index = C.load_referee_source(path)
            rec = {'match_key': '2026-12-14|18:00|ys:101745|ys:139526', 'referee_ar': None}
            filled = C.apply_referee_source(rec, index.get(rec['match_key']))
        finally:
            os.unlink(path)
        self.assertEqual(0, filled)
        self.assertIsNone(rec.get('referee_ar'))
        self.assertEqual('page_has_no_referee', rec.get('referee_source_absent'))

    def test_a_name_with_no_page_and_no_read_time_never_reaches_the_row(self):
        """The one thing the file itself refuses: a name nobody can re-check is not a sourced name."""
        path = write_file([{
            'match_key': 'k', 'state': 'present', 'referee': 'طارق مجدي',
            'referee_source': 'ysscores', 'source_url': '', 'read_at_utc': ''}])
        try:
            rec = {'match_key': 'k'}
            filled = C.apply_referee_source(rec, C.load_referee_source(path).get('k'))
        finally:
            os.unlink(path)
        self.assertEqual(0, filled)
        self.assertIsNone(rec.get('referee_ar'))

    def test_a_name_from_another_source_is_not_this_lane_s(self):
        path = write_file([{
            'match_key': 'k', 'state': 'present', 'referee': 'طارق مجدي',
            'referee_source': 'fotmob', 'source_url': 'https://example.invalid/x',
            'read_at_utc': '2026-12-13T01:13:26Z'}])
        try:
            rec = {'match_key': 'k'}
            filled = C.apply_referee_source(rec, C.load_referee_source(path).get('k'))
        finally:
            os.unlink(path)
        self.assertEqual(0, filled)
        self.assertIsNone(rec.get('referee_ar'))

    def test_a_page_read_outranks_a_name_our_own_lane_inferred(self):
        """2026-12-13 (parent 03:26): a page with both teams, the kickoff and a read time beats an inference."""
        path = write_file([{
            'match_key': 'k', 'state': 'present', 'referee': 'طارق مجدي', 'referee_source': 'ysscores',
            'source_url': 'https://www.ysscores.com/ar/match/5996781/x',
            'read_at_utc': '2026-12-13T01:13:26Z'}])
        try:
            rec = {'match_key': 'k', 'referee_ar': 'اسم من لينة',
                   'referee_ar_provenance': {'source': 'live_lane'}}
            filled = C.apply_referee_source(rec, C.load_referee_source(path).get('k'))
        finally:
            os.unlink(path)
        self.assertEqual(1, filled)
        self.assertEqual('طارق مجدي', rec['referee_ar'])
        self.assertEqual('اسم من لينة', rec.get('referee_ar_previous'))
        self.assertEqual('ysscores', (rec.get('referee_ar_provenance') or {}).get('source'))
        self.assertNotIn('referee_conflicts', rec)

    def test_two_reads_that_disagree_are_recorded_and_neither_is_erased(self):
        """A conflict written down is a fact; a conflict overwritten is a lie."""
        path = write_file([{
            'match_key': 'k', 'state': 'present', 'referee': 'طارق مجدي', 'referee_source': 'ysscores',
            'source_url': 'https://www.ysscores.com/ar/match/5996781/x',
            'read_at_utc': '2026-12-13T01:13:26Z'}])
        try:
            rec = {'match_key': 'k', 'referee_ar': 'اسم تاني',
                   'referee_ar_provenance': {'source': 'match_details',
                                             'source_url': 'https://example.invalid/page',
                                             'read_at_utc': '2026-12-12T20:00:00Z'}}
            filled = C.apply_referee_source(rec, C.load_referee_source(path).get('k'))
        finally:
            os.unlink(path)
        self.assertEqual(0, filled)
        self.assertEqual('اسم تاني', rec['referee_ar'])
        conflict = (rec.get('referee_conflicts') or [])[0]
        self.assertEqual('اسم تاني', conflict['kept']['referee'])
        self.assertEqual('طارق مجدي', conflict['ysscores']['referee'])
        self.assertEqual('2026-12-12T20:00:00Z', conflict['kept']['read_at_utc'])
        self.assertEqual('2026-12-13T01:13:26Z', conflict['ysscores']['read_at_utc'])

    def test_an_absent_file_is_an_empty_index_and_not_a_crash(self):
        self.assertEqual({}, C.load_referee_source('/nonexistent/referee_source.json'))


if __name__ == '__main__':
    unittest.main()

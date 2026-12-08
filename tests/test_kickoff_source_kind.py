"""A source field carries a page, and a kind that says "read" carries one too."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import kickoff_policy as K  # noqa: E402


class ProseInSource(unittest.TestCase):
    def test_prose_moves_to_note_and_the_page_stays(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z',
               'kickoff_source': 'Al Tai official site + ysscores 19378686 + 365scores 4795534',
               'kickoff_source_note': '365scores',
               'source_url': 'https://www.365scores.com/ar/football/game/4795534',
               'read_at_utc': '2026-12-06T00:57:05Z'}
        self.assertEqual(K.record_source(rec), K.KIND_OWN_READ)
        self.assertEqual(rec['kickoff_source'], 'https://www.365scores.com/ar/football/game/4795534')
        self.assertIn('Al Tai official site', rec['kickoff_source_note'])
        self.assertEqual(rec['kickoff_source_read_at'], '2026-12-06T00:57:05Z')
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_prose_with_no_page_is_not_a_source(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z', 'kickoff_source': 'official site + ysscores 1 + 365scores 2'}
        self.assertEqual(K.record_source(rec), K.KIND_UNRECORDED)
        self.assertIsNone(rec['kickoff_source'])
        self.assertEqual(rec['kickoff_source_note'], 'official site + ysscores 1 + 365scores 2')
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_a_page_is_left_alone(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z', 'kickoff_source': 'https://example.test/m/1',
               'source_url': 'https://example.test/m/2', 'read_at_utc': '2026-12-06T00:57:05Z'}
        K.record_source(rec)
        self.assertEqual(rec['kickoff_source'], 'https://example.test/m/1')
        self.assertNotIn('kickoff_source_note', rec)


class TheCounter(unittest.TestCase):
    def test_own_read_without_a_page_is_counted(self):
        rows = [{'match_key': 'a', 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': None},
                {'match_key': 'b', 'kickoff_source_kind': K.KIND_UNRECORDED,
                 'kickoff_source': 'https://example.test/m/1'},
                {'match_key': 'c', 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': 'prose'},
                {'match_key': 'd', 'kickoff_source_kind': K.KIND_OWN_READ,
                 'kickoff_source': 'https://example.test/m/2'},
                {'match_key': 'e', 'kickoff_source_kind': None, 'kickoff_source': 'prose from a settled row'}]
        got = [c['match_key'] for c in K.source_kind_conflicts(rows)]
        self.assertEqual(got, ['a', 'b', 'c'])
        self.assertEqual(len(K.source_kind_conflicts([])), 0)

    def test_the_first_five_are_the_ones_reported(self):
        rows = [{'match_key': 'k%d' % i, 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': None}
                for i in range(7)]
        self.assertEqual(len(K.source_kind_conflicts(rows)), 7)


if __name__ == '__main__':
    unittest.main()

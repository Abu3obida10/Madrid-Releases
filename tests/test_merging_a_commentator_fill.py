#!/usr/bin/env python3
"""A fill merges by match_key: newer reads win, a null never erases, an unknown row is appended."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    'merge_fill', os.path.join(HERE, '..', 'scripts', 'merge_a_commentator_fill.py'))
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _doc(rows):
    return {'schema': 'commentator-fill/2', 'summary': {'rows': len(rows), 'named': 0}, 'rows': rows}


class Merging(unittest.TestCase):

    def test_a_newer_read_replaces_the_name(self):
        cur = _doc([{'match_key': 'k1', 'commentator_ar': None, 'read_at': '2026-12-13T10:00:00Z'}])
        new = _doc([{'match_key': 'k1', 'commentator_ar': 'أحمد', 'read_at': '2026-12-13T20:00:00Z'}])
        doc, counts = m.merge(cur, new, '2026-12-13T21:00:00Z')
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'أحمد')
        self.assertEqual(counts['updated'], 1)
        self.assertEqual(doc['summary']['named'], 1)

    def test_an_older_read_does_not_overwrite(self):
        cur = _doc([{'match_key': 'k1', 'commentator_ar': 'حسن', 'read_at': '2026-12-13T20:00:00Z'}])
        new = _doc([{'match_key': 'k1', 'commentator_ar': None, 'read_at': '2026-12-13T10:00:00Z'}])
        doc, counts = m.merge(cur, new, '2026-12-13T21:00:00Z')
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'حسن')
        self.assertEqual(counts['kept'], 1)

    def test_a_null_in_a_newer_read_does_not_erase_a_name(self):
        cur = _doc([{'match_key': 'k1', 'commentator_ar': 'حسن', 'read_at': '2026-12-13T10:00:00Z'}])
        new = _doc([{'match_key': 'k1', 'commentator_ar': None, 'state': 'announced',
                     'read_at': '2026-12-13T20:00:00Z'}])
        doc, _ = m.merge(cur, new, '2026-12-13T21:00:00Z')
        self.assertEqual(doc['rows'][0]['commentator_ar'], 'حسن')
        self.assertEqual(doc['rows'][0]['state'], 'announced')

    def test_an_unknown_row_is_appended(self):
        cur = _doc([{'match_key': 'k1', 'commentator_ar': 'حسن', 'read_at': '2026-12-13T10:00:00Z'}])
        new = _doc([{'match_key': 'k2', 'commentator_ar': 'نور', 'read_at': '2026-12-13T20:00:00Z'}])
        doc, counts = m.merge(cur, new, '2026-12-13T21:00:00Z')
        self.assertEqual(counts['added'], 1)
        self.assertEqual(len(doc['rows']), 2)
        self.assertEqual(doc['summary']['rows'], 2)

    def test_the_merge_is_recorded_on_the_document(self):
        cur = _doc([])
        new = _doc([{'match_key': 'k2', 'commentator_ar': 'نور', 'read_at': '2026-12-13T20:00:00Z'}])
        doc, _ = m.merge(cur, new, '2026-12-13T21:00:00Z')
        self.assertEqual(doc['merged_fills'][0]['added'], 1)
        self.assertEqual(doc['merged_at_utc'], '2026-12-13T21:00:00Z')


if __name__ == '__main__':
    unittest.main()

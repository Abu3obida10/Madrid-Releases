"""A lane that owns one field writes that field, on the file as it is now - never its own stale snapshot.

Owner 2026-12-09 (parent): commit a0eeae4f5 wrote match_center.json with an older updated_at than the copy
already published, and twelve fixtures went from finished back to live. These cases pin the two rules that
stop it: the stale-write refusal, and the field-merge that leaves the rest of the file alone.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import publish_guard as G  # noqa: E402


def write(path, doc):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False)


def read(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


class StaleWriteGuard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'match_center.json')
        write(self.path, {'updated_at': '2026-12-08T22:19:12Z', 'matches': []})

    def test_older_document_is_refused(self):
        with self.assertRaises(G.StaleWrite):
            G.write_json(self.path, {'updated_at': '2026-12-08T21:40:15Z', 'matches': []})
        self.assertEqual(read(self.path)['updated_at'], '2026-12-08T22:19:12Z')

    def test_newer_document_is_written(self):
        G.write_json(self.path, {'updated_at': '2026-12-08T22:30:00Z', 'matches': []})
        self.assertEqual(read(self.path)['updated_at'], '2026-12-08T22:30:00Z')

    def test_equal_stamp_is_allowed(self):
        G.write_json(self.path, {'updated_at': '2026-12-08T22:19:12Z', 'matches': [{'match_key': 'K'}]})
        self.assertEqual(len(read(self.path)['matches']), 1)

    def test_missing_file_is_not_stale(self):
        G.write_json(os.path.join(self.dir, 'nope.json'), {'updated_at': '2020-01-01T00:00:00Z'})


class MergeOnlyOwnFields(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'match_center.json')
        write(self.path, {'updated_at': '2026-12-08T22:19:12Z', 'matches': [
            {'match_key': 'K', 'state': 'finished', 'goals_state': 'recorded', 'commentator_ar': None},
            {'match_key': 'OTHER', 'state': 'live', 'commentator_ar': 'سامي'},
        ]})

    def test_own_field_lands_and_the_rest_of_the_file_survives(self):
        stale = {'matches': [{'match_key': 'K', 'state': 'live', 'goals_state': None, 'commentator_ar': 'عصام الشوالي'}]}
        changed = G.merge_rows(self.path, stale['matches'], ('commentator_ar', 'commentators'),
                               top={'commentators_checked_at': '2026-12-08T22:22:37Z'})
        doc = read(self.path)
        row = doc['matches'][0]
        self.assertEqual(changed, 1)
        self.assertEqual(row['commentator_ar'], 'عصام الشوالي')
        # the newer file's own state survives the merge: that is the regression a0eeae4f5 caused
        self.assertEqual(row['state'], 'finished')
        self.assertEqual(row['goals_state'], 'recorded')
        self.assertEqual(doc['updated_at'], '2026-12-08T22:19:12Z')
        self.assertEqual(doc['commentators_checked_at'], '2026-12-08T22:22:37Z')

    def test_rows_the_file_does_not_have_are_dropped(self):
        changed = G.merge_rows(self.path, [{'match_key': 'GONE', 'commentator_ar': 'x'}], ('commentator_ar',))
        self.assertEqual(changed, 0)
        self.assertEqual(len(read(self.path)['matches']), 2)

    def test_none_is_not_written(self):
        G.merge_rows(self.path, [{'match_key': 'OTHER', 'commentator_ar': None}], ('commentator_ar',))
        self.assertEqual(read(self.path)['matches'][1]['commentator_ar'], 'سامي')


if __name__ == '__main__':
    unittest.main()

"""A stale derived value publishes with its mark; only a value the record does not know stops the build.

Owner 2026-12-13 (parent 21:37 Cairo): "المركز واقف ٦٣ دقيقة ... ٤٠ صف مشتقة قديمة مش سبب يوقف ٧٦٦ صف سليم ...
حارس بيوقف اللينة كلها على عدد صفوف = عيب في الحارس مش في البيانات." The decision (أ):

  1. the 40 rows publish with `derived_stale: true` and `derived_stale_fields`
  2. they are recorded in `data/derived_stale_rows.json` - key, fields, age in hours
  3. the count stays measured, but the build is stopped only by a value that is NEW against the record
  4. the baseline does not move

The assertions below are the four rules, plus the two shapes that would make the guard either decorative or a false
alarm: the first run on a fresh checkout records and publishes instead of stopping on its own backlog, and a row with
two stale fields where one was fixed is not failed again for the one that is still stale.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import derived_fields as D  # noqa: E402


def rows(*triples):
    return [(k, f, 'stamp', 'value', 'why') for k, f in triples]


def doc(*recs):
    return {'matches': list(recs)}


class AStaleRowPublishesWithItsMark(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='derived-stale-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, 'derived_stale_rows.json')

    def test_the_row_is_marked_with_the_field_names_that_are_stale(self):
        d = doc({'match_key': 'a', 'commentator_state': 'announced'}, {'match_key': 'b'})
        marked = D.mark(d, rows(('a', 'commentator_state'), ('a', 'commentators')))
        self.assertEqual(marked, 1)
        self.assertTrue(d['matches'][0]['derived_stale'])
        self.assertEqual(d['matches'][0]['derived_stale_fields'], ['commentator_state', 'commentators'])
        self.assertNotIn('derived_stale', d['matches'][1])

    def test_a_mark_does_not_outlive_the_condition_it_names(self):
        d = doc({'match_key': 'a', 'derived_stale': True, 'derived_stale_fields': ['commentator_state']})
        D.mark(d, [])
        self.assertNotIn('derived_stale', d['matches'][0])
        self.assertNotIn('derived_stale_fields', d['matches'][0])

    def test_the_first_run_records_the_backlog_and_does_not_stop_on_it(self):
        # no record at all: a fresh checkout. Stopping here would stop the lane on data it inherited.
        self.assertIsNone(D.read_record(self.path))
        self.assertEqual(D.stop_on_new(rows(('a', 'commentator_state')), None, path=self.path), [])

    def test_a_known_value_publishes_and_a_new_one_stops(self):
        d = doc({'match_key': 'a', 'kickoff_utc': '2026-12-01T10:00:00Z'})
        D.record(d, rows(('a', 'commentator_state')), path=self.path)
        recorded = D.read_record(self.path)
        self.assertEqual(D.stop_on_new(rows(('a', 'commentator_state')), recorded, path=self.path), [])
        with self.assertRaises(SystemExit) as ctx:
            D.stop_on_new(rows(('a', 'commentator_state'), ('b', 'commentators')), recorded, path=self.path)
        # the decision is per field: `commentators` was never carried, so this stops - and it names the field, not
        # the row, because the field is what a person acts on.
        self.assertIn('commentators', str(ctx.exception))
        self.assertIn('b commentators', str(ctx.exception))
        self.assertNotIn('a commentator_state', str(ctx.exception))

    def test_a_new_row_on_a_known_field_is_a_case_not_a_new_kind(self):
        # parent 2026-12-13 21:58 Cairo: `channel_state` is a field the record already carries five times over. A
        # sixth row on it is a case, and holding 806 rows for a case is the defect this guard was changed to stop
        # committing. A field the record has never carried is a new KIND and does stop the build.
        d = doc({'match_key': 'a'})
        D.record(d, rows(('a', 'channel_state')), path=self.path)
        recorded = D.read_record(self.path)
        self.assertEqual(D.stop_on_new(rows(('z', 'channel_state')), recorded, path=self.path), [])
        with self.assertRaises(SystemExit) as ctx:
            D.stop_on_new(rows(('z', 'xg')), recorded, path=self.path)
        self.assertIn('xg', str(ctx.exception))

    def test_a_partial_fix_is_not_a_false_alarm(self):
        # the parent's point: the pair is (row, field). One field fixed, one still stale, is a row that is still
        # stale - and a guard that failed it again would fail on every run after every partial fix.
        d = doc({'match_key': 'a'})
        D.record(d, rows(('a', 'commentator_state'), ('a', 'commentators')), path=self.path)
        recorded = D.read_record(self.path)
        self.assertEqual(D.stop_on_new(rows(('a', 'commentator_state')), recorded, path=self.path), [])

    def test_the_record_carries_the_key_the_fields_and_the_age(self):
        d = doc({'match_key': 'a', 'commentator_read_at_utc': '2026-12-13T18:00:00Z',
                 'kickoff_utc': '2026-12-13T20:00:00Z'})
        now = __import__('datetime').datetime(2026, 12, 13, 19, 0, tzinfo=__import__('datetime').timezone.utc)
        out = D.record(d, rows(('a', 'commentator_state')), path=self.path, now=now)
        self.assertEqual(out['count'], 1)
        entry = json.load(io.open(self.path, encoding='utf-8'))['rows']['a']
        self.assertEqual(entry['fields'], ['commentator_state'])
        self.assertEqual(entry['age_hours'], 1.0)
        self.assertEqual(entry['kickoff_utc'], '2026-12-13T20:00:00Z')

    def test_a_record_that_exists_and_cannot_be_read_is_not_an_absent_record(self):
        # "no record" is a first run; "a record I cannot parse" is a broken guard, and reading it as absent would
        # hand the guard a fresh start every time the file got damaged.
        with io.open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('{not json')
        with self.assertRaises(ValueError):
            D.read_record(self.path)

    def test_the_recorded_file_is_the_one_the_workflow_commits(self):
        # refresh-centre.yml stages `health` and `data` with `git add -A`; a record outside those two would be
        # written and left in the tree, and push.sh refuses a dirty tree - the lane would stop for a different reason.
        self.assertTrue(D.STALE_PATH.endswith(os.path.join('data', 'derived_stale_rows.json')))


if __name__ == '__main__':
    unittest.main()

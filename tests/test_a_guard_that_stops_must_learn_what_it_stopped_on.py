"""A guard that stops the build on a new field has to remember it, or it stops every build forever.

Owner 2026-12-15 (parent 18:19 Cairo): the record was written AFTER `stop_on_new`, and a stopped build commits
nothing - so the same two rows stopped every centre build from 15:27Z. The guard still refuses a FIELD it has never
carried; a new ROW on a field the record already carries is a case, not a new kind, which is what the function's own
docstring has said since 2026-12-13. The backlog is counted (`rows_on_a_known_defect`) so a growing defect is visible
without anyone re-reading the row list.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import derived_fields as d  # noqa: E402


def _doc(keys):
    return {'matches': [{'match_key': k, 'kickoff_utc': '2026-12-15T18:00:00Z'} for k in keys]}


class AStopIsRemembered(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'derived_stale_rows.json')

    def test_a_field_the_record_has_never_carried_stops_the_build(self):
        rows = [('k1', 'commentator_state', 'commentator_ar', 'not_listed', 'why')]
        with self.assertRaises(SystemExit) as caught:
            d.stop_on_new(rows, {'known': {'channel_state': {'rows': ['k9']}}})
        self.assertIn('never carried', str(caught.exception))

    def test_a_new_row_on_a_known_field_does_not_stop_the_build(self):
        recorded = {'known': {'commentator_state': {'rows': ['other']}}}
        rows = [('k1', 'commentator_state', 'commentator_ar', 'not_listed', 'why'),
                ('k2', 'commentator_state', 'commentator_ar', 'not_listed', 'why')]
        self.assertEqual(d.stop_on_new(rows, recorded), [])

    def test_the_run_that_stops_leaves_the_record_that_lets_the_next_run_publish(self):
        rows = [('k1', 'commentator_state', 'commentator_ar', 'not_listed', 'why')]
        before = {'known': {'channel_state': {'rows': ['k9']}}}
        written = d.record(_doc(['k1']), rows, path=self.path, recorded=before)
        self.assertIn('commentator_state', written['known'])
        with self.assertRaises(SystemExit):
            d.stop_on_new(rows, before)          # the decision reads the record as it was

        self.assertEqual(d.stop_on_new(rows, d.read_record(self.path)), [])

    def test_the_backlog_on_a_known_defect_is_counted(self):
        rows = [('k1', 'commentator_state', 'commentator_ar', 'not_listed', 'why'),
                ('k2', 'commentator_state', 'commentator_ar', 'not_listed', 'why')]
        written = d.record(_doc(['k1', 'k2']), rows, path=self.path, recorded={'known': {}})
        self.assertEqual(written['rows_on_a_known_defect'], 2)
        on_disk = json.load(open(self.path, encoding='utf-8'))
        self.assertEqual(on_disk['rows_on_a_known_defect'], 2)


if __name__ == '__main__':
    unittest.main()

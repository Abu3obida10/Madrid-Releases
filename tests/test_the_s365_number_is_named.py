#!/usr/bin/env python3
"""The 365 number is named for what it is, and the name is written in one place.

Measured 2026-12-17 on the served files: 487 rows carried `ys_match_id` holding a 365 match number, and none of them
was the ys id in the row's own `match_key`. These tests pin the two properties that make the new field trustworthy -
it carries the same value, and it says where the value came from - and the one that keeps it idempotent.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import name_the_s365_id as s365  # noqa: E402


class T(unittest.TestCase):
    def test_the_number_is_copied_and_named(self):
        rows = [{'match_key': '2026-12-02|18:00|ys:8560|ys:8633', 'ys_match_id': '5868239',
                 'ys_match_id_source': 'live_ticks'}]
        self.assertEqual(s365.stamp(rows), 1)
        self.assertEqual(rows[0]['s365_match_id'], '5868239')
        self.assertEqual(rows[0]['s365_match_id_source'], 'live_ticks')

    def test_a_row_with_no_number_gets_no_field(self):
        rows = [{'match_key': 'k'}]
        self.assertEqual(s365.stamp(rows), 0)
        self.assertNotIn('s365_match_id', rows[0])

    def test_it_does_not_invent_a_source(self):
        rows = [{'ys_match_id': '123'}]
        s365.stamp(rows)
        self.assertEqual(rows[0]['s365_match_id'], '123')
        self.assertNotIn('s365_match_id_source', rows[0])

    def test_a_default_source_is_recorded_when_the_row_carries_none(self):
        rows = [{'ys_match_id': '123'}]
        s365.stamp(rows, default_source='ysscores')
        self.assertEqual(rows[0]['s365_match_id_source'], 'ysscores')

    def test_running_twice_changes_nothing_the_second_time(self):
        rows = [{'ys_match_id': '123', 'ys_match_id_source': 's'}]
        self.assertEqual(s365.stamp(rows), 1)
        self.assertEqual(s365.stamp(rows), 0)

    def test_the_ys_field_is_left_in_place_for_its_readers(self):
        rows = [{'ys_match_id': '123'}]
        s365.stamp(rows)
        self.assertEqual(rows[0]['ys_match_id'], '123')

    def test_a_null_written_over_the_number_does_not_erase_it(self):
        # live_from_lane.py:1725 writes `after or None` - the one site of the nine that can empty the field.
        # The stamp runs after it and skips a row with no ys_match_id, so the number already known survives.
        rows = [{'ys_match_id': '123', 'ys_match_id_source': 'live'}]
        s365.stamp(rows, default_source='live_from_lane')
        rows[0]['ys_match_id'] = None
        s365.stamp(rows, default_source='live_from_lane')
        self.assertEqual(rows[0]['s365_match_id'], '123')
        self.assertEqual(rows[0]['s365_match_id_source'], 'live')

    def test_the_live_paths_stamp_every_row_they_write(self):
        # the two files that feed the live path are the risk first, not the easy first: a row that leaves
        # live_job or live_from_lane without the field is a row the served file answers with nothing.
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ('live_job.py', 'live_from_lane.py'):
            src = open(os.path.join(here, 'scripts', name), encoding='utf-8').read()
            self.assertIn('import name_the_s365_id', src, name)
            self.assertIn('name_the_s365_id.stamp(', src, name)

    def test_the_events_file_names_where_the_number_was_copied_from(self):
        # measured on the served match_events.json at 2026-12-17T09:52Z: 189 rows carried the value and not one
        # carried a source. That file carries `ys_match_id` off the centre row, so the source says exactly that.
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(here, 'scripts', 'build_match_events.py'), encoding='utf-8').read()
        self.assertIn("default_source='match_center.ys_match_id'", src)
        rows = [{'ys_match_id': '5868239'}]
        s365.stamp(rows, default_source='match_center.ys_match_id')
        self.assertEqual(rows[0]['s365_match_id_source'], 'match_center.ys_match_id')

    def test_a_source_the_row_states_under_its_older_key_is_used(self):
        # 229 of the 298 served match_scorers rows named their origin under `ys_id_source` and were published with
        # no `s365_match_id_source`. The source is read where the row keeps it.
        rows = [{'ys_match_id': '5868239', 'ys_id_source': 'verified_team_pages'}]
        s365.stamp(rows)
        self.assertEqual(rows[0]['s365_match_id_source'], 'verified_team_pages')

    def test_the_named_key_wins_over_the_older_one(self):
        rows = [{'ys_match_id': '1', 'ys_match_id_source': 'resolver', 'ys_id_source': 'verified_team_pages'}]
        s365.stamp(rows)
        self.assertEqual(rows[0]['s365_match_id_source'], 'resolver')


if __name__ == '__main__':
    unittest.main()

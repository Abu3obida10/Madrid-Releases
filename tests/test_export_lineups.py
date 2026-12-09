"""The export says which fixtures changed since the last one - and says "unknown" when it cannot know.

Owner 2026-12-09 05:53 Cairo (parent): on the 05:52 cycle eight fixtures came back into the export under their
restored keys, their sheets unchanged since the day before, and the line printed `changed since previous export: 0`.
The count compared only a sheet timestamp against the previous run's clock, so a fixture that ENTERED the file was
invisible, and a missing state file printed a confident zero. A counter must tell zero from not measured: `unread`
against `refused`, "failed" against "nothing new" in the centre runs, and this.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import export_lineups as E  # noqa: E402

KEY = '2026-12-10|17:45|ys:4622|ys:8638'
OTHER = '2026-12-10|20:00|ys:1|ys:2'


def doc(keys=None, sheet='2026-12-08T13:03:23Z', name='سيليي', generated='2026-12-09T06:00:00Z'):
    keys = keys or [KEY]
    return {'generated_at_utc': generated,
            'matches': {k: {'sides': {'home': {'sheet_changed_at': sheet, 'team_name_ar': name},
                                      'away': {'sheet_changed_at': sheet, 'team_name_ar': 'أولمبياكوس'}}}
                        for k in keys}}


class AKeyThatEntersIsAChange(unittest.TestCase):
    def test_a_fixture_the_previous_export_never_had_counts_even_with_an_old_sheet(self):
        prev = {'generated_at_utc': '2026-12-09T03:22:00Z', 'names': {}, 'keys': []}
        changed, unknown = E.changed_since_previous(doc(), prev)
        self.assertEqual(changed, [KEY])
        self.assertFalse(unknown)

    def test_the_other_way_round_a_clean_run_is_zero_with_no_false_positives(self):
        d = doc()
        changed, unknown = E.changed_since_previous(d, E.state_of(d))
        self.assertEqual(changed, [])
        self.assertFalse(unknown)

    def test_a_new_key_beside_a_known_one_is_the_only_change(self):
        d = doc(keys=[KEY, OTHER])
        prev = E.state_of(doc(keys=[KEY]))
        changed, _ = E.changed_since_previous(d, prev)
        self.assertEqual(changed, [OTHER])


class AMissingStateIsUnknown(unittest.TestCase):
    def test_no_state_file_is_unknown_and_never_zero(self):
        for prev in ({}, None):
            changed, unknown = E.changed_since_previous(doc(), prev)
            self.assertEqual(changed, [])
            self.assertTrue(unknown)

    def test_a_state_without_a_time_is_unknown_too(self):
        changed, unknown = E.changed_since_previous(doc(), {'names': {}, 'keys': [KEY]})
        self.assertEqual(changed, [])
        self.assertTrue(unknown)


class WhatStillCountsAsAChange(unittest.TestCase):
    def test_a_sheet_read_after_the_previous_export(self):
        prev = {'generated_at_utc': '2026-12-09T03:22:00Z', 'names': {}, 'keys': [KEY]}
        changed, _ = E.changed_since_previous(doc(sheet='2026-12-09T05:00:00Z'), prev)
        self.assertEqual(changed, [KEY])

    def test_a_renamed_club(self):
        prev = E.state_of(doc(name='سيليي'))
        changed, _ = E.changed_since_previous(doc(name='نادي سيليي'), prev)
        self.assertEqual(changed, [KEY])


class TheStateItLeaves(unittest.TestCase):
    def test_the_state_carries_the_time_the_names_and_the_keys(self):
        s = E.state_of(doc(keys=[KEY, OTHER]))
        self.assertEqual(s['generated_at_utc'], '2026-12-09T06:00:00Z')
        self.assertEqual(s['keys'], sorted([KEY, OTHER]))
        self.assertEqual(s['names']['%s|home' % KEY], 'سيليي')


if __name__ == '__main__':
    unittest.main()

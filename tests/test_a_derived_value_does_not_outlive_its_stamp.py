#!/usr/bin/env python3
"""A value derived from a stamp may not outlive the stamp. One registry, one rule, three ways it must hold.

2026-12-13: seven derived values stayed behind their stamp in one day - `announced` with no name,
`never_attempted` after a read, `beyond_source_horizon` inside the horizon - and every one was found by a person.
`derived_fields.DERIVED_FIELDS` is the list; `stuck()` is the rule.
"""
import contextlib
import datetime as dt
import importlib.util
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import derived_fields as D  # noqa: E402


def doc(*rows):
    return {'matches': list(rows)}


def in_hours(h):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%SZ')


class TheDerivedValueFollowsItsStamp(unittest.TestCase):
    def test_a_name_that_appeared_must_move_the_state(self):
        before = doc({'match_key': 'k', 'commentator_state': 'not_announced_yet'})
        after = doc({'match_key': 'k', 'commentator_ar': 'محمد بركات', 'commentator_state': 'not_announced_yet'})
        self.assertEqual(sorted(f for _, f, _, _, _ in D.stuck(before, after)), ['commentator_state', 'commentators'])
        after['matches'][0]['commentator_state'] = 'announced'
        after['matches'][0]['commentators'] = [{'commentator_ar': 'محمد بركات'}]
        self.assertEqual(D.stuck(before, after), [])

    def test_a_kickoff_that_came_inside_the_horizon_must_drop_the_horizon_word(self):
        before = doc({'match_key': 'k', 'kickoff_utc': in_hours(200), 'commentator_state': 'beyond_source_horizon'})
        after = doc({'match_key': 'k', 'kickoff_utc': in_hours(150), 'commentator_state': 'beyond_source_horizon'})
        self.assertEqual(len(D.stuck(before, after)), 1)
        after['matches'][0]['commentator_state'] = 'not_announced_yet'
        self.assertEqual(D.stuck(before, after), [])

    def test_a_read_must_move_a_page_nobody_opened(self):
        before = doc({'match_key': 'k', 'commentator_page_state': 'never_attempted'})
        after = doc({'match_key': 'k', 'commentator_page_state': 'never_attempted',
                     'commentator_read_at_utc': '2026-12-13T14:45:22Z'})
        self.assertEqual(len(D.stuck(before, after)), 1)

    def test_a_stamp_that_did_not_move_is_not_a_failure(self):
        same = doc({'match_key': 'k', 'commentator_ar': 'محمد بركات', 'commentator_state': 'announced',
                    'kickoff_utc': in_hours(30), 'commentator_page_state': 'page_printed_the_name',
                    'commentator_read_at_utc': '2026-12-13T14:45:22Z',
                    'channel_ar': 'بي إن سبورت 1', 'channel_state': 'announced'})
        self.assertEqual(D.stuck(same, same), [])

    def test_the_registry_is_readable_and_not_empty(self):
        self.assertEqual(D.unreadable(), [])
        self.assertGreaterEqual(len(D.DERIVED_FIELDS), 5)

    def test_an_unreadable_registry_fails_instead_of_passing(self):
        self.assertEqual(D.unreadable([{'field': 'x'}]), [0])

    def test_check_reports_a_bad_registry_as_an_error(self):
        # 2026-12-13 (parent 21:37 Cairo): this used to assert a return value of -1, which was a number nothing read:
        # the build went on and wrote the file. An unreadable registry now stops the build where it stands, so the
        # assertion is on the stop, not on a sentinel.
        original = D.DERIVED_FIELDS
        D.DERIVED_FIELDS = ({'field': '', 'stamp': '', 'rule': ''},)
        try:
            with self.assertRaises(SystemExit) as ctx:
                D.check(doc(), doc())
        finally:
            D.DERIVED_FIELDS = original
        self.assertIn('unreadable', str(ctx.exception))
        self.assertIn('::error::', str(ctx.exception))

    def test_the_credit_must_match_the_pair_that_named_the_source(self):
        ch = {'k': {'pairs': [{'commentator': 'محمد بركات', 'commentator_source': 'btolat'}]}}
        bad = doc({'match_key': 'k', 'commentator_provenance': {'said_by': ''}})
        self.assertEqual(len(D.stuck(bad, bad, channels=ch)), 1)
        good = doc({'match_key': 'k', 'commentator_provenance': {'said_by': 'btolat'}})
        self.assertEqual(D.stuck(good, good, channels=ch), [])

    def test_a_pair_with_no_named_source_is_not_a_failure(self):
        ch = {'k': {'pairs': [{'commentator': 'محمد بركات'}]}}
        rec = doc({'match_key': 'k', 'commentator_provenance': {'said_by': ''}})
        self.assertEqual(D.stuck(rec, rec, channels=ch), [])


if __name__ == '__main__':
    unittest.main()

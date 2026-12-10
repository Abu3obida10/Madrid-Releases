"""A state that is still valid must say when it was derived.

Pipeline parent 2026-12-11: measured on the served match_center.json at 22:10:57Z, 21 rows carried
state_valid_until and 19 carried state_as_of, so 2 rows said how long their state was good for and not when
it was derived. Both were fixtures that had not kicked off. `expire_commentator_state` wrote state_valid_until
before the early return for a future kickoff, and state_as_of only after it, so the two stamps were written on
different paths. This pins the shape: a row in a moment state carries both, whether or not the moment passed.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as bmc  # noqa: E402


class AValidStateSaysWhenItWasDerived(unittest.TestCase):
    def test_a_fixture_that_has_not_kicked_off_carries_both_stamps(self):
        rec = {'kickoff_utc': '2099-01-01T19:45:00Z', 'commentator_state': 'not_announced_yet'}
        bmc.expire_commentator_state(rec, now='2026-12-11T00:11:00Z')
        self.assertEqual(rec.get('state_valid_until'), '2099-01-01T19:45:00Z')
        self.assertEqual(rec.get('state_as_of'), '2026-12-11T00:11:00Z',
                         'a state that is still valid must say when it was derived')

    def test_the_moment_state_is_kept_while_the_moment_is_ahead(self):
        rec = {'kickoff_utc': '2099-01-01T19:45:00Z', 'commentator_state': 'not_listed'}
        bmc.expire_commentator_state(rec, now='2026-12-11T00:11:00Z')
        self.assertEqual(rec.get('commentator_state'), 'not_listed')
        self.assertNotIn('state_expired', rec)

    def test_a_passed_moment_still_expires_the_same_way(self):
        rec = {'kickoff_utc': '2026-12-01T19:45:00Z', 'commentator_state': 'not_announced_yet'}
        bmc.expire_commentator_state(rec, now='2026-12-11T00:11:00Z')
        self.assertNotIn('commentator_state', rec)
        self.assertEqual(rec.get('state_expired'), 'not_announced_yet')
        self.assertEqual(rec.get('state_as_of'), '2026-12-11T00:11:00Z')

    def test_a_row_that_is_not_in_a_moment_state_is_untouched(self):
        rec = {'kickoff_utc': '2099-01-01T19:45:00Z', 'commentator_state': 'announced'}
        before = dict(rec)
        bmc.expire_commentator_state(rec, now='2026-12-11T00:11:00Z')
        self.assertEqual(rec, before)


if __name__ == '__main__':
    unittest.main()

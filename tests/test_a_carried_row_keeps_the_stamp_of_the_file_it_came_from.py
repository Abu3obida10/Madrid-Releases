"""A carried row says when it was last verified, not when this build ran.

Owner 2026-12-19 (parent 16:35 Cairo): `last_verified_utc` exists to show how old a verification is. Measured on the
published `match_satellite_verified.json` of 14:28:56Z: the previous published file was built at 14:23:28Z, and the
four carried rows carried `last_verified_utc: 2026-12-19T14:28:24Z` with `last_verified_age_minutes: 0` - the build's
own stamp, published as a verification. The field was hiding the five minutes it exists to show.

`test_the_stamp_is_the_one_the_replaced_file_carried` is the regression. The rest pin the two halves of the rule: a
row may not claim a stamp at or after the build, and a stamp older than the build is kept as it is.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_module():
    scripts = os.path.join(ROOT, 'scripts')
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    path = os.path.join(scripts, 'derive_match_satellite.py')
    spec = importlib.util.spec_from_file_location('derive_match_satellite', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class A_Carried_Row_Keeps_The_Stamp_Of_The_File_It_Came_From(unittest.TestCase):
    def setUp(self):
        self.m = load_module()
        self.previous_stamp = '2026-12-19T14:23:28+00:00'
        self.build_stamp = '2026-12-19T14:28:24+00:00'
        self.published = {
            'generated_at': self.previous_stamp,
            'matches': [{
                'match_key': '2026-12-19|12:30|ys:10003|ys:8411',
                'kickoff_utc': '2026-12-19T12:30:00+00:00',
                'broadcasts': [],
                'carried_while_in_play': True,
                'last_verified_utc': self.previous_stamp,
            }],
        }

    def _now(self):
        from datetime import datetime, timezone
        return datetime(2026, 12, 19, 14, 28, 24, tzinfo=timezone.utc)

    def test_the_stamp_is_the_one_the_replaced_file_carried(self):
        carried, _left = self.m.carry_in_play_rows(
            ['2026-12-19|12:30|ys:10003|ys:8411'], self.published, self._now(),
            published_stamp=self.previous_stamp)
        self.assertEqual(len(carried), 1)
        self.assertEqual(carried[0]['last_verified_utc'], self.previous_stamp)
        self.assertNotEqual(carried[0]['last_verified_utc'], self.build_stamp)

    def test_a_stamp_equal_to_the_build_is_refused(self):
        rows = [{'match_key': 'k', 'last_verified_utc': self.build_stamp}]
        with self.assertRaises(SystemExit) as caught:
            self.m.refuse_a_carried_row_that_claims_now(rows, self.build_stamp)
        self.assertIn('not a verified row', str(caught.exception))

    def test_a_stamp_older_than_the_build_is_kept(self):
        rows = [{'match_key': 'k', 'last_verified_utc': self.previous_stamp}]
        self.assertIsNone(self.m.refuse_a_carried_row_that_claims_now(rows, self.build_stamp))


if __name__ == '__main__':
    unittest.main()

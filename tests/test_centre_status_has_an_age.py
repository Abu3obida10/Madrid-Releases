"""The centre's status carries when it was read, and says so when nothing stamped it.

2026-12-14 (parent 14:12 Cairo): the served centre carried `status_as_of` on 0 of 859 rows while `score.as_of` was
populated - the score knew its age and the status did not, so a screen could not tell a status read a minute ago from
one read five days ago. The stamp is the read that produced the status, in the same ISO shape as `score.as_of`; a row
with no read behind it publishes null AND a written reason, never the build clock.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as C  # noqa: E402


class StatusHasAnAge(unittest.TestCase):
    def test_the_channels_read_that_stated_the_status_is_the_stamp(self):
        rows = [{'status': 'finished', 'channel_state_read_at': '2026-12-13T02:33:48Z',
                 'read_at_utc': '2026-12-05T23:06:52Z'}]
        C.stamp_status_age(rows)
        self.assertEqual(rows[0]['status_as_of'], '2026-12-13T02:33:48Z')
        self.assertEqual(rows[0]['status_as_of_source'], 'channel_state_read_at')

    def test_a_row_with_no_channel_read_falls_to_its_own_read(self):
        rows = [{'status': 'finished', 'read_at_utc': '2026-12-05T23:06:52Z'}]
        C.stamp_status_age(rows)
        self.assertEqual(rows[0]['status_as_of'], '2026-12-05T23:06:52Z')
        self.assertEqual(rows[0]['status_as_of_source'], 'read_at_utc')

    def test_a_row_with_no_read_says_why_instead_of_borrowing_the_build_clock(self):
        rows = [{'status': 'finished'}]
        rep = C.stamp_status_age(rows)
        self.assertIsNone(rows[0]['status_as_of'])
        self.assertEqual(rep['absent'], 1)
        self.assertIn('no_read_stamped_this_row', rows[0]['status_as_of_absent'])
        self.assertNotIn('generated_utc', rows[0])

    def test_the_shape_is_the_shape_score_as_of_already_uses(self):
        rows = [{'status': 'live', 'score': {'as_of': '2026-12-14T11:00:00Z'},
                 'channel_state_read_at': '2026-12-14T11:59:33Z'}]
        C.stamp_status_age(rows)
        self.assertRegex(rows[0]['status_as_of'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')

    def test_the_slim_file_carries_the_stamp_it_projects(self):
        path = os.path.join(ROOT, 'scripts', 'build_center_slim.py')
        body = open(path, encoding='utf-8').read()
        self.assertIn("'status_as_of': m.get('status_as_of')", body,
                      'the slim projects status_as_of, so the builder has to write it')


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""A lane that stops is a lane that stops writing its health file, and its age is the only trace.

Owner 2026-12-15 01:45 Cairo: `refresh-match-scorers` has `cron: '23 */2 * * *'`, its workflow state is `active`,
and it did not run between 2026-12-14T08:09Z and 2026-12-15T01:45Z - about eight missed cycles. Nothing failed,
because nothing ran. `health/lanes/match_scorers.json` was 15.6 hours old and no guard read it.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import lane_health_age_guard as G  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 1, 45, tzinfo=dt.timezone.utc)


class TheIntervalACronNames(unittest.TestCase):
    def test_the_forms_this_repo_uses(self):
        self.assertEqual(G.interval_minutes('23 */2 * * *'), 120)
        self.assertEqual(G.interval_minutes('*/30 * * * *'), 30)
        self.assertEqual(G.interval_minutes('*/5 * * * *'), 5)
        self.assertEqual(G.interval_minutes('7,37 * * * *'), 30)
        self.assertEqual(G.interval_minutes('53 */3 * * *'), 180)
        self.assertEqual(G.interval_minutes('20 3 * * *'), 1440)
        self.assertEqual(G.interval_minutes('0 0 * * 1'), 1440)

    def test_an_expression_it_cannot_read_is_not_given_an_interval(self):
        self.assertIsNone(G.interval_minutes(''))
        self.assertIsNone(G.interval_minutes('nonsense'))
        self.assertIsNone(G.interval_minutes('61 * * * *'))


class ALaneThatStoppedIsRed(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.root, '.github', 'workflows'))
        os.makedirs(os.path.join(self.root, 'health', 'lanes'))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def workflow(self, cron="23 */2 * * *", lane='match_scorers'):
        open(os.path.join(self.root, '.github', 'workflows', 'refresh-%s.yml' % lane), 'w', encoding='utf-8').write(
            "on:\n  schedule:\n    - cron: '%s'\nsteps:\n  - run: python3 scripts/write_lane_health.py %s "
            "--conclusion success\n" % (cron, lane))

    def health(self, at, lane='match_scorers'):
        json.dump({'at': at, 'lane': lane, 'schema': 'lane-health/1'},
                  open(os.path.join(self.root, 'health', 'lanes', '%s.json' % lane), 'w', encoding='utf-8'))

    def test_a_lane_inside_twice_its_interval_passes(self):
        self.workflow()
        self.health('2026-12-14T22:00:00Z')
        rows, failures = G.audit(NOW, self.root)
        self.assertEqual(failures, [])
        self.assertEqual(rows[0]['limit_minutes'], 240)

    def test_a_lane_older_than_twice_its_interval_fails_and_names_its_numbers(self):
        self.workflow()
        self.health('2026-12-14T08:09:35Z')
        rows, failures = G.audit(NOW, self.root)
        self.assertEqual(len(failures), 1)
        f = failures[0]
        self.assertEqual(f['lane'], 'match_scorers')
        self.assertEqual(f['interval_minutes'], 120)
        self.assertEqual(f['limit_minutes'], 240)
        self.assertGreater(f['age_minutes'], 240)

    def test_one_missed_cycle_is_not_red_and_two_is(self):
        self.workflow()
        self.health('2026-12-14T22:50:00Z')   # 175 min: inside 240
        self.assertEqual(G.audit(NOW, self.root)[1], [])
        self.health('2026-12-14T21:40:00Z')   # 245 min: over 240
        self.assertEqual(len(G.audit(NOW, self.root)[1]), 1)

    def test_a_lane_that_never_wrote_a_health_file_fails_instead_of_being_skipped(self):
        self.workflow()
        rows, failures = G.audit(NOW, self.root)
        self.assertEqual(len(failures), 1)
        self.assertIn('no health file exists', failures[0]['why'])

    def test_a_health_file_with_no_readable_stamp_fails(self):
        self.workflow()
        json.dump({'lane': 'match_scorers'}, open(os.path.join(self.root, 'health', 'lanes',
                                                              'match_scorers.json'), 'w', encoding='utf-8'))
        self.assertEqual(len(G.audit(NOW, self.root)[1]), 1)

    def test_a_workflow_that_does_not_write_lane_health_is_not_judged(self):
        open(os.path.join(self.root, '.github', 'workflows', 'other.yml'), 'w', encoding='utf-8').write(
            "on:\n  schedule:\n    - cron: '*/5 * * * *'\n")
        rows, failures = G.audit(NOW, self.root)
        self.assertEqual((rows, failures), ([], []))

    def test_a_lane_with_no_cron_is_printed_but_not_condemned(self):
        open(os.path.join(self.root, '.github', 'workflows', 'manual.yml'), 'w', encoding='utf-8').write(
            "on:\n  workflow_dispatch:\nsteps:\n  - run: python3 scripts/write_lane_health.py manual_lane\n")
        self.health('2020-01-01T00:00:00Z', lane='manual_lane')
        rows, failures = G.audit(NOW, self.root)
        self.assertEqual(failures, [])
        self.assertIsNone(rows[0]['limit_minutes'])


if __name__ == '__main__':
    unittest.main()

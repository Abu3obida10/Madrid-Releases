"""A lane that stops has to turn something red, from outside the lane.

Owner 2026-12-10 (parent): the guard that lived inside refresh-channels-live.yml could not catch the lane not
running - a stopped lane takes its own guard with it, which is how 2026-12-09T15:53Z to 2026-12-10T11:07Z passed
without one red run. This guard is called by a different workflow and reads the published files, so their age is
the evidence.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channels_age_guard as G  # noqa: E402

NOW = '2026-12-10T12:00:00Z'


def write(dirname, name, doc):
    path = os.path.join(dirname, name)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)
    return path


class TheFileItsLanePublishes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def run_guard(self, channels, elgoal=None, extra=()):
        elgoal = elgoal or write(self.dir, 'e.json', {'read_at_utc': NOW, 'rows': [{'date': '2026-12-10'}]})
        return G.main(['--now', NOW, '--channels', channels, '--elgoal', elgoal] + list(extra))

    def test_a_file_its_lane_keeps_current_passes(self):
        path = write(self.dir, 'm.json', {'updated': '2026-12-10T11:41:55Z#196012bb'})
        self.assertEqual(0, self.run_guard(path))

    def test_six_missed_cycles_is_a_failure_not_a_slow_run(self):
        path = write(self.dir, 'm.json', {'updated': '2026-12-10T08:00:00Z'})
        self.assertEqual(1, self.run_guard(path))

    def test_the_version_marker_is_not_part_of_the_time(self):
        path = write(self.dir, 'm.json', {'updated': '2026-12-10T11:41:55Z#196012bb'})
        self.assertEqual(0, self.run_guard(path))

    def test_a_file_with_no_stamp_is_a_failure(self):
        path = write(self.dir, 'm.json', {'matches': []})
        self.assertEqual(1, self.run_guard(path))

    def test_a_missing_file_is_a_failure(self):
        self.assertEqual(1, self.run_guard(os.path.join(self.dir, 'nope.json')))

    def test_the_threshold_is_a_number_in_the_call_not_a_judgement(self):
        # exactly at the limit is current: the limit is where the count starts, not where it stops being one
        path = write(self.dir, 'm.json', {'updated': '2026-12-10T08:00:00Z'})
        self.assertEqual(1, self.run_guard(path))
        self.assertEqual(0, self.run_guard(path, extra=('--max-hours', '4.5')))


class TheSnapshotNobodyRefreshed(unittest.TestCase):
    """The elgoal table the centre applies was frozen at 2026-12-09T22:16:00Z while every build was green."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.channels = write(self.dir, 'm.json', {'updated': '2026-12-10T11:41:55Z'})

    def test_a_snapshot_past_its_cadence_fails_the_run(self):
        elgoal = write(self.dir, 'e.json', {'read_at_utc': '2026-12-09T22:16:00Z', 'rows': [{}]})
        self.assertEqual(1, G.main(['--now', NOW, '--channels', self.channels, '--elgoal', elgoal]))

    def test_a_snapshot_inside_its_cadence_passes(self):
        elgoal = write(self.dir, 'e.json', {'read_at_utc': '2026-12-10T09:30:00Z', 'rows': [{}]})
        self.assertEqual(0, G.main(['--now', NOW, '--channels', self.channels, '--elgoal', elgoal]))


if __name__ == '__main__':
    unittest.main()

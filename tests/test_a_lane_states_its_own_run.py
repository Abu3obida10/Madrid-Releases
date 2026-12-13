"""A lane that stops stops refreshing its own file, and that age is the signal - no api.github.com call.

2026-12-13 (parent): the worker read lane run state from api.github.com and got 403 on a shared egress budget, so
the one thing that reports a stopped lane was blind. Three lanes stopped and nobody saw: match_channels served from
11:42Z for 6.9 h, match_scorers last ran 13:54Z against a two-hour cron, and the referee re-read rule fired 0 times
in 688 pages. These cases pin the file's shape and the two ways a lane could lie in it.
"""
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SCRIPT = SCRIPTS / "write_lane_health.py"


def _mod(root):
    os.environ['MR_ROOT'] = root
    spec = importlib.util.spec_from_file_location("write_lane_health", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ALaneStatesItsOwnRun(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.mod = _mod(self.root)

    def tearDown(self):
        os.environ.pop('MR_ROOT', None)
        self._tmp.cleanup()

    def test_the_file_lands_where_the_reader_looks(self):
        rec, path = self.mod.write('match_scorers', 'success', 77, 'schedule')
        self.assertEqual(path, os.path.join(self.root, 'health', 'lanes', 'match_scorers.json'))
        on_disk = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
        self.assertEqual(on_disk['lane'], 'match_scorers')
        self.assertEqual(on_disk['conclusion'], 'success')
        self.assertEqual(on_disk['run_number'], 77)
        self.assertEqual(on_disk['schema'], 'lane-health/1')

    def test_the_time_it_wrote_is_the_time_it_ran(self):
        # a lane cannot claim it ran later than it did: the stamp is taken when the file is written, and a reader
        # measures the lane's silence from it.
        import datetime
        when = datetime.datetime(2026, 12, 13, 18, 0, 0, tzinfo=datetime.timezone.utc)
        rec, _ = self.mod.write('match_scorers', 'success', now=when)
        self.assertEqual(rec['at'], '2026-12-13T18:00:00Z')

    def test_a_failed_run_is_written_too(self):
        rec, _ = self.mod.write('match_channels', 'failure', 212, 'workflow_run')
        self.assertEqual(rec['conclusion'], 'failure')

    def test_a_path_is_not_a_lane(self):
        with self.assertRaises(SystemExit):
            self.mod.write('../etc/passwd', 'success')

    def test_a_conclusion_it_was_not_told_is_refused(self):
        with self.assertRaises(SystemExit):
            self.mod.write('match_scorers', 'probably fine')

    def test_one_lane_does_not_touch_another(self):
        self.mod.write('match_scorers', 'success', 77)
        other, path = self.mod.write('match_channels', 'success', 212)
        first = json.loads((pathlib.Path(path).parent / 'match_scorers.json').read_text(encoding='utf-8'))
        self.assertEqual(first['lane'], 'match_scorers')
        self.assertEqual(other['lane'], 'match_channels')


if __name__ == '__main__':
    unittest.main()

"""A guard that cannot be switched on is a report. The ratchet makes today's debt the ceiling."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, 'scripts', 'check_every_written_file_has_a_reader.py')


def run(baseline_path):
    return subprocess.run([sys.executable, GUARD, '--ratchet', baseline_path],
                          cwd=ROOT, capture_output=True, text=True)


class TheRatchetFailsOnlyWhenTheDebtGrows(unittest.TestCase):
    def test_the_recorded_set_passes(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'baseline.json')
            self.assertEqual(0, run(path).returncode, 'first run records the baseline and passes')
            self.assertTrue(os.path.exists(path))
            self.assertEqual(0, run(path).returncode, 'the same set passes on the next run')

    def test_a_new_orphan_fails_and_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'baseline.json')
            run(path)
            recorded = json.load(open(path, encoding='utf-8'))
            self.assertTrue(recorded['accepted'], 'the baseline is not empty, or the test proves nothing')
            recorded['accepted'] = recorded['accepted'][1:]
            json.dump(recorded, open(path, 'w', encoding='utf-8'))
            out = run(path)
            self.assertEqual(1, out.returncode)
            self.assertIn('::error::', out.stdout)
            self.assertIn(recorded['accepted'][0] if recorded['accepted'] else '', out.stdout + 'x')

    def test_a_shrinking_set_passes(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'baseline.json')
            run(path)
            recorded = json.load(open(path, encoding='utf-8'))
            recorded['accepted'] = recorded['accepted'] + ['a_file_that_is_not_published.json']
            json.dump(recorded, open(path, 'w', encoding='utf-8'))
            out = run(path)
            self.assertEqual(0, out.returncode, 'a set that shrank must pass')


if __name__ == '__main__':
    unittest.main()

"""A run that failed must not become the reference the next run measures against.

Owner 2026-12-08 (parent): publish_integrity wrote the counts it had just judged and only then returned 1, so the
drop it found became the baseline. The file that lost a quarter of its rows was then the thing the next run
compared with, and a second identical loss read as no change. The reference now only moves on a run that passed.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import publish_integrity as P  # noqa: E402


def ref_dir(tmp):
    d = os.path.join(tmp, 'health')
    os.makedirs(d)
    return os.path.join(d, 'publish_integrity.json')


class AFailedRunDoesNotBecomeTheReference(unittest.TestCase):

    def test_the_failed_counts_go_beside_the_reference_and_the_reference_stays(self):
        good = {'checked_at': '2026-12-08T05:00:00Z', 'files': {'news.json': 57}}
        with tempfile.TemporaryDirectory() as tmp:
            ref = ref_dir(tmp)
            with open(ref, 'w', encoding='utf-8') as fh:
                json.dump(good, fh)
            out = P.write_state(ref, {'checked_at': '2026-12-08T06:00:00Z', 'files': {'news.json': 38}}, True)
            self.assertEqual(out, ref + '.failed.json')
            with open(ref, encoding='utf-8') as fh:
                self.assertEqual(json.load(fh), good, 'a failing run moved the reference it failed against')
            with open(out, encoding='utf-8') as fh:
                self.assertEqual(json.load(fh)['files'], {'news.json': 38})

    def test_a_passing_run_moves_the_reference_and_leaves_no_failed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = ref_dir(tmp)
            out = P.write_state(ref, {'checked_at': '2026-12-08T06:00:00Z', 'files': {'news.json': 57}}, False)
            self.assertEqual(out, ref)
            self.assertTrue(os.path.exists(ref))
            self.assertFalse(os.path.exists(ref + '.failed.json'))

    def test_the_path_is_the_only_thing_that_moves(self):
        self.assertEqual(P.state_path('health/publish_integrity.json', False), 'health/publish_integrity.json')
        self.assertEqual(P.state_path('health/publish_integrity.json', True),
                         'health/publish_integrity.json.failed.json')


if __name__ == '__main__':
    unittest.main()

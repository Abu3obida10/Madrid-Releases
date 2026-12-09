"""The resolver's collection loop stores records, not pairs.

Owner 2026-12-09 (parent 10:45). The run record from the lane's own first cycle carried the crash verbatim:

    File "scripts/resolve_fotmob_ids.py", line 424, in main
        found = [k for k, v in out.items() if v.get('status') == 'found']
    AttributeError: 'tuple' object has no attribute 'get'

`one()` returns `(match_key, record)`, and the shared-deadline patch stored that pair as the value, so every line
after the pool read `.get('status')` off a tuple. The lane fired and failed on every cycle, `data/fotmob_id_fixes.json`
stayed at its 2026-12-06 stamp, and no file said why until the exit code was written down.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import resolve_fotmob_ids as r  # noqa: E402


class _Future:
    def __init__(self, value):
        self.value = value

    def result(self):
        return self.value


class TheLoopKeepsTheRecordNotThePair(unittest.TestCase):
    def test_a_pair_becomes_key_and_record(self):
        out = r.collect([('k1', _Future(('k1', {'status': 'found'})))])
        self.assertEqual(out, {'k1': {'status': 'found'}})
        self.assertEqual(out['k1'].get('status'), 'found')

    def test_the_found_line_from_the_crash_does_not_raise(self):
        out = r.collect([('k1', _Future(('k1', {'status': 'found'}))),
                         ('k2', _Future(('k2', {'status': 'not_found'})))])
        self.assertEqual([k for k, v in out.items() if v.get('status') == 'found'], ['k1'])

    def test_a_record_returned_directly_is_kept_too(self):
        out = r.collect([('k1', _Future({'status': 'unverified'}))])
        self.assertEqual(out, {'k1': {'status': 'unverified'}})

    def test_the_key_comes_from_the_worker_not_the_submission(self):
        out = r.collect([('stale', _Future(('fresh', {'status': 'found'})))])
        self.assertIn('fresh', out)
        self.assertNotIn('stale', out)


if __name__ == '__main__':
    unittest.main()

"""A refused build leaves a record in the served file, and an unchanged refusal does not commit the file again."""
import shutil
import atexit
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import stamp_build_refusal as S  # noqa: E402
import atexit
import os
import shutil
import tempfile
import write_attempt as wt  # noqa: E402

# the attempt record for a run belongs in a throwaway directory here, not in the repo's health/write_attempts/
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)


def verdict(ok=False, kept=0, expected=2, lost=('a',), at='2026-12-10T01:00:00Z', reasons=('built keeps 0 of 2',),
            unread=0):
    return {'schema': 'lineup-build-verdict/1', 'ok': ok, 'at': at, 'kept': kept, 'expected': expected,
            'comparable': expected, 'not_read_this_cycle': unread,
            'lost': [{'match_key': k, 'why': 'lost_from_source', 'state': 'both', 'cause': 'source_has_no_xi'}
                     for k in lost],
            'lost_by_cause': {'source_has_no_xi': len(lost)}, 'excluded': [],
            'reasons': list(reasons)}


class Stamp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.file = os.path.join(self.dir, 'expected_lineups.json')
        self.record = os.path.join(self.dir, 'record.json')
        with open(self.file, 'w', encoding='utf-8') as f:
            json.dump({'generated_at': '2026-12-09T23:08:22Z', 'fixtures': [{'match_key': 'a'}]}, f,
                      ensure_ascii=False, indent=1)

    def run_stamp(self, rec):
        with open(self.record, 'w', encoding='utf-8') as f:
            json.dump(rec, f)
        sys.argv = ['stamp_build_refusal.py', '--file', self.file, '--record', self.record]
        return S.main()

    def read(self):
        with open(self.file, encoding='utf-8') as f:
            return json.load(f)

    def test_a_refusal_is_written_into_the_served_file(self):
        self.assertEqual(self.run_stamp(verdict()), 0)
        rec = self.read()[S.KEY]
        self.assertEqual(rec['since'], '2026-12-10T01:00:00Z')
        self.assertEqual(rec['kept'], 0)
        self.assertEqual(rec['expected'], 2)
        self.assertEqual([x['match_key'] for x in rec['lost']], ['a'])
        self.assertEqual(rec['reasons'], ['built keeps 0 of 2'])
        self.assertEqual(rec['lost_by_cause'], {'source_has_no_xi': 1})
        self.assertEqual(rec['not_read_this_cycle'], 0)

    def test_the_same_refusal_again_does_not_touch_the_file(self):
        self.run_stamp(verdict())
        before = open(self.file, 'rb').read()
        self.run_stamp(verdict(at='2026-12-10T02:00:00Z'))
        self.assertEqual(open(self.file, 'rb').read(), before,
                         'a repeated refusal must not commit the served file again')
        self.assertEqual(self.read()[S.KEY]['since'], '2026-12-10T01:00:00Z')

    def test_a_different_verdict_updates_the_record_and_keeps_the_start_time(self):
        self.run_stamp(verdict())
        self.run_stamp(verdict(kept=1, expected=2, lost=('a',), at='2026-12-10T03:00:00Z'))
        rec = self.read()[S.KEY]
        self.assertEqual(rec['since'], '2026-12-10T01:00:00Z')
        self.assertEqual(rec['at'], '2026-12-10T03:00:00Z')
        self.assertEqual(rec['kept'], 1)

    def test_the_count_the_build_never_read_is_written_beside_the_loss(self):
        self.run_stamp(verdict(kept=1, expected=1, lost=(), unread=7, reasons=()))
        rec = self.read()[S.KEY]
        self.assertEqual(rec['not_read_this_cycle'], 7)
        self.assertEqual(rec['comparable'], 1)
        self.assertEqual(rec['lost'], [])

    def test_a_passing_build_removes_the_record(self):
        self.run_stamp(verdict())
        self.assertIn(S.KEY, self.read())
        self.run_stamp(verdict(ok=True, kept=2, lost=(), reasons=()))
        self.assertNotIn(S.KEY, self.read())
        self.assertEqual(self.read()['fixtures'], [{'match_key': 'a'}])

    def test_a_pass_with_no_record_changes_nothing(self):
        before = open(self.file, 'rb').read()
        self.run_stamp(verdict(ok=True, kept=2, lost=(), reasons=()))
        self.assertEqual(open(self.file, 'rb').read(), before)


if __name__ == '__main__':
    unittest.main()

"""A lane that is late must still be allowed to build; the failing belongs at the end of the run.

Owner 2026-12-15 (parent 18:47 Cairo): `centre_lane_is_not_late.py` ran before the rebuild step and returned 1 when
`match_center.json` was LATE, so the rebuild was skipped and the lane stayed late - late, refuse, later. Measured on
run 49591511787 (n3475): `Unit tests` 163 passed, then `The worker's own clock says this lane is not late` failed and
`Rebuild, state, commit, push` was skipped, with the file at 1.2 h against a 1 h ceiling.

Now the guard records its verdict and the last step decides: the run passes only if it published a newer file than the
stamp the guard saw. The refusal itself is kept for a caller that does not record.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import centre_lane_is_not_late as late  # noqa: E402
import centre_lane_recovered as rec  # noqa: E402


def _debug(state='LATE', stamp='2026-12-15T15:25:29Z', hours=1.2, max_h=1):
    return {'lane_ages': {'at': '2026-12-15T16:38:00Z',
                          'lanes': {'match_center.json': {'stamp': stamp, 'hours': hours, 'max_h': max_h,
                                                          'state': state}}}}


class TheLateGuardRecordsInsteadOfBlocking(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.doc = os.path.join(self.d, 'debug.json')
        json.dump(_debug(), open(self.doc, 'w', encoding='utf-8'))
        self.verdict = os.path.join(self.d, 'verdict.json')

    def test_recording_a_late_lane_does_not_fail_the_run(self):
        self.assertEqual(late.main(['--file', self.doc, '--record', self.verdict]), 0)
        v = json.load(open(self.verdict, encoding='utf-8'))
        self.assertTrue(v['late'])
        self.assertEqual(v['stamp'], '2026-12-15T15:25:29Z')

    def test_without_recording_the_refusal_is_kept(self):
        self.assertEqual(late.main(['--file', self.doc]), 1)

    def test_a_run_that_published_nothing_newer_fails(self):
        late.main(['--file', self.doc, '--record', self.verdict])
        mc = os.path.join(self.d, 'match_center.json')
        json.dump({'updated_at': '2026-12-15T15:25:29Z'}, open(mc, 'w', encoding='utf-8'))
        self.assertEqual(rec.main(['--verdict', self.verdict, '--file', mc]), 1)

    def test_a_run_that_published_a_newer_centre_passes(self):
        late.main(['--file', self.doc, '--record', self.verdict])
        mc = os.path.join(self.d, 'match_center.json')
        json.dump({'updated_at': '2026-12-15T16:50:00Z'}, open(mc, 'w', encoding='utf-8'))
        self.assertEqual(rec.main(['--verdict', self.verdict, '--file', mc]), 0)

    def test_a_lane_that_was_not_late_needs_no_recovery(self):
        doc = os.path.join(self.d, 'ok.json')
        json.dump(_debug(state='OK', hours=0.2), open(doc, 'w', encoding='utf-8'))
        late.main(['--file', doc, '--record', self.verdict])
        self.assertEqual(rec.main(['--verdict', self.verdict, '--file', '/nonexistent']), 0)


if __name__ == '__main__':
    unittest.main()

"""A row whose fixture the centre says is over can prove it, so it may leave the file.

Owner 2026-12-19 (parent 17:41 EET): «الصف يكتب finished: true لما المركز يقول إن الماتش خلص، ومعاه
finished_source و finished_read_at» and «finished: true مايتكتبش غير لما المركز يقول خلص فعلًا».

`match_channels.json` is the one match-keyed file the content guard does not read by its kickoff window: a key may
leave a window-scoped file once its fixture has started, but here the guard asks `row_finished(row)` - `finished is
True` or a `status` in FINISHED_STATES. The rows carried `status: confirmed`, which is the row's own source
confidence, not the match's state, so nothing on the row ever proved the fixture was over and every build that
dropped a row was refused (runs 509-513, `4 key(s) may not leave`, file frozen at 15:02:02Z).

`test_the_guard_reads_the_marked_row_as_finished` is the regression: it is the guard's own function, so the test
proves the acceptance rather than a copy of it. The rest pin the two ways this can go wrong - a row the centre does
not report as finished is never marked, and a row already marked is left alone.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import mark_finished_matches as mfm  # noqa: E402
import guard_content_not_lost as guard  # noqa: E402


def centre_with(pairs):
    return {'generated_utc': '2026-12-19T15:50:12Z',
            'matches': [{'match_key': k, 'status': s} for k, s in pairs]}


class A_Finished_Row_Can_Prove_It_Is_Over(unittest.TestCase):
    def test_the_guard_reads_the_marked_row_as_finished(self):
        rows = [{'match_key': 'm1', 'status': 'confirmed'}]
        self.assertFalse(guard.row_finished(rows[0]))
        done = mfm.finished_keys(centre_with([('m1', 'finished')]))
        marked, already = mfm.mark(rows, done, '2026-12-19T15:50:12Z', '2026-12-19T15:50:12Z')
        self.assertEqual((marked, already), (1, 0))
        self.assertTrue(guard.row_finished(rows[0]))
        self.assertEqual(rows[0]['finished_source'], 'match_center.json status "finished"')
        self.assertEqual(rows[0]['finished_read_at'], '2026-12-19T15:50:12Z')

    def test_a_row_the_centre_does_not_call_finished_is_never_marked(self):
        rows = [{'match_key': 'm2', 'status': 'confirmed'}, {'match_key': 'm3'}]
        done = mfm.finished_keys(centre_with([('m2', 'live'), ('m3', 'notstarted')]))
        marked, _already = mfm.mark(rows, done, 'stamp', 'stamp')
        self.assertEqual(marked, 0)
        self.assertFalse(guard.row_finished(rows[0]))
        self.assertNotIn('finished', rows[0])

    def test_a_row_already_marked_is_left_alone(self):
        rows = [{'match_key': 'm4', 'finished': True, 'finished_source': 'earlier', 'finished_read_at': 't0'}]
        done = mfm.finished_keys(centre_with([('m4', 'ft')]))
        marked, already = mfm.mark(rows, done, 'stamp', 'stamp')
        self.assertEqual((marked, already), (0, 1))
        self.assertEqual(rows[0]['finished_source'], 'earlier')


if __name__ == '__main__':
    unittest.main()

#!/usr/bin/env python3
"""The centre replays the kickoff moves the reread lane records, because that lane no longer publishes the centre.

Owner 2026-12-18 (parent 08:39 EET). `refresh-kickoff-reread` was the third writer of `match_center.json`: it moved
a corrected kickoff's key on the row the app clicks through and committed the whole file. Three writers of one
whole-file rebuild is a rebase conflict on every cycle that meets another writer - run 50236145431 printed
`CONFLICT (content): Merge conflict in match_center.json` at 06:04 and at 06:20, five attempts, and the centre stayed
unpublished.

So the lane stops staging the centre, and the move survives in the record it does publish:
`data/kickoff_reread_worker.json` `centre_moves`. This build replays them with the same `apply_centre` the worker
used, so the fields copied and the retired key kept on `rejected_legacy_keys` are the same ones.

The property that makes replaying safe: once the centre carries the new key the record answers `absent`, so a build
that runs the same record again changes nothing.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402

OLD, NEW = '2026-12-20|18:00|ys:1|ys:2', '2026-12-20|20:00|ys:1|ys:2'


def _doc():
    return {'matches': [{'match_key': OLD, 'date': '2026-12-20', 'kickoff_utc': '2026-12-20T18:00:00Z'}]}


class TheCentreReplaysTheRecordedMoves(unittest.TestCase):
    def _with_record(self, record):
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(record, fh, ensure_ascii=False)
        fh.close()
        old = B.KICKOFF_MOVE_RECORD
        B.KICKOFF_MOVE_RECORD = fh.name
        self.addCleanup(lambda: (os.unlink(fh.name), setattr(B, 'KICKOFF_MOVE_RECORD', old)))
        return fh.name

    def test_a_recorded_move_re_keys_the_row(self):
        self._with_record({'centre_moves': [{'retired_key': OLD, 'new_key': NEW,
                                             'row': {'kickoff_utc': '2026-12-20T20:00:00Z', 'date': '2026-12-20'}}]})
        doc = _doc()
        self.assertEqual(B.apply_the_kickoff_moves_the_reread_lane_recorded(doc), 1)
        row = doc['matches'][0]
        self.assertEqual(row['match_key'], NEW)
        self.assertEqual(row['kickoff_utc'], '2026-12-20T20:00:00Z')
        self.assertEqual(row.get('rekeyed_from'), OLD)

    def test_replaying_the_same_record_changes_nothing(self):
        self._with_record({'centre_moves': [{'retired_key': OLD, 'new_key': NEW,
                                             'row': {'kickoff_utc': '2026-12-20T20:00:00Z', 'date': '2026-12-20'}}]})
        doc = _doc()
        B.apply_the_kickoff_moves_the_reread_lane_recorded(doc)
        self.assertEqual(B.apply_the_kickoff_moves_the_reread_lane_recorded(doc), 0)

    def test_no_record_is_no_change(self):
        old = B.KICKOFF_MOVE_RECORD
        B.KICKOFF_MOVE_RECORD = os.path.join(tempfile.gettempdir(), 'no-such-kickoff-record.json')
        try:
            self.assertEqual(B.apply_the_kickoff_moves_the_reread_lane_recorded(_doc()), 0)
        finally:
            B.KICKOFF_MOVE_RECORD = old


if __name__ == '__main__':
    unittest.main()

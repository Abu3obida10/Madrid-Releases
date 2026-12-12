"""A kickoff that published wrong is restored from a repair entry, and the key moves with it.

On 2026-12-12 three fixtures moved eleven hours earlier because a stored clock was re-read in another zone:
raw_clock stayed "10:00 ص" while source_display_zone went America/Los_Angeles to Asia/Riyadh. The value they
published before that move is in match_center.json at commit e2ea4151.

The applier refused every entry whose value differs from the row, by design - a repair attaches a record to a row
whose time it already explains. `restore_time` is the one kind that moves a time, and it moves only the row still
sitting on the exact value the entry names as wrong.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as mc


def repair(**over):
    e = {'match_key': '2026-12-14|07:00|ys:517894|ys:687954', 'kind': 'restore_time',
         'wrong_value_utc': '2026-12-14T07:00:00Z', 'value_utc': '2026-12-14T18:00:00Z',
         'url': 'https://www.ysscores.com/ar/match_date_to?December 14,2026',
         'read_at_utc': '2026-12-08T12:32:25Z', 'source': 'ysscores', 'restored_from_commit': 'e2ea4151'}
    e.update(over)
    return e


class RestoreTime(unittest.TestCase):
    def test_the_value_and_the_key_move_together(self):
        rows = [{'match_key': '2026-12-14|07:00|ys:517894|ys:687954', 'kickoff_utc': '2026-12-14T07:00:00Z'}]
        counts = mc.apply_kickoff_record_repairs(rows, {r['match_key']: r for r in [repair()]})
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-14T18:00:00Z')
        self.assertEqual(rows[0]['match_key'], '2026-12-14|18:00|ys:517894|ys:687954')
        self.assertEqual(counts['restored'], 1)
        self.assertEqual(rows[0]['kickoff_sources'][0]['value_utc'], '2026-12-14T18:00:00Z')
        # the time and its source move together: a restored value is not a listing read, and the row says which
        # file and commit it came from. Measured 2026-12-12: kickoff_source_conflicts.rule_breaks went 0 -> 3 on
        # exactly these rows while the time was right and the kind still said listing_read.
        self.assertEqual(rows[0]['kickoff_source_kind'], 'restored_from_published')
        self.assertEqual(rows[0]['restored_from_commit'], 'e2ea4151')

    def test_a_row_that_moved_on_its_own_is_left_alone(self):
        # the entry names one wrong value; a row sitting on anything else is not the row it describes
        rows = [{'match_key': '2026-12-14|07:00|ys:517894|ys:687954', 'kickoff_utc': '2026-12-14T09:30:00Z'}]
        counts = mc.apply_kickoff_record_repairs(rows, {r['match_key']: r for r in [repair()]})
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-14T09:30:00Z')
        self.assertEqual(counts['restored'], 0)
        self.assertEqual(counts['skipped_value_differs'], 1)

    def test_an_entry_with_no_wrong_value_never_moves_a_time(self):
        e = repair()
        e.pop('wrong_value_utc')
        rows = [{'match_key': '2026-12-14|07:00|ys:517894|ys:687954', 'kickoff_utc': '2026-12-14T07:00:00Z'}]
        counts = mc.apply_kickoff_record_repairs(rows, {e['match_key']: e})
        self.assertEqual(rows[0]['kickoff_utc'], '2026-12-14T07:00:00Z')
        self.assertEqual(counts['restored'], 0)


if __name__ == '__main__':
    unittest.main()

"""A stats row for a fixture the centre dropped as out_of_scope_34 does not ship.

2026-12-12 (publisher, parent 05:10Z): the stats lane stopped committing at 03:45Z. Three runs failed in a row
(48929465599 04:13Z, 48931210618 04:31Z, 48932650389 04:47Z) on the same line:

    COMPETITION labels from the centre: 401 | rows the centre does not carry, left as they are: 65
    GREW  stats_guard: no_centre 65, recorded 0 in scripts/stats_guard.baseline

The build itself succeeded (`STATS_DONE rows 461 | with stats 322 | changed True`); the guard refused the commit
because 65 rows named fixtures outside the 34 followed competitions, all 65 recorded in
`data/scope_dropped.json` as out_of_scope_34. The builder took its key space from `match_channels.json` (1051
keys) while the centre carries 806 and refuses 430, so every out-of-scope fixture that entered the coverage window
became a row the app cannot key.

The fix is in the builder, not the guard: a row whose key the centre recorded as out_of_scope_34 is dropped, and
the drop is accounted the way a withdrawn row is, so the no-shrink guard reads it as a row that left on purpose.
`no_centre` stays 0 in the baseline; nothing is added to `known_failures.txt`.

These tests fail before the change (there is no drop at all) and pass after it.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_stats as bms  # noqa: E402


def row(key, stats=None, fid=None):
    m = {'match_key': key}
    if stats:
        m['stats'] = stats
    if fid:
        m['fotmob_match_id'] = fid
    return m


class TheDropItself(unittest.TestCase):
    def test_a_fenced_row_the_centre_does_not_carry_is_dropped(self):
        kept = {'2026-12-12|05:00|ys:4426|ys:4688': row('2026-12-12|05:00|ys:4426|ys:4688', stats=[{'home': 1}]),
                '2026-12-12|12:30|ys:8411|ys:8549': row('2026-12-12|12:30|ys:8411|ys:8549')}
        gone = bms.drop_out_of_scope(kept, {'2026-12-12|05:00|ys:4426|ys:4688'}, set())
        self.assertEqual(['2026-12-12|05:00|ys:4426|ys:4688'], gone)
        self.assertEqual(['2026-12-12|12:30|ys:8411|ys:8549'], sorted(kept))

    def test_a_row_the_centre_carries_is_never_dropped(self):
        """The centre decides what the app can show, and it is read at the same moment as the record."""
        k = '2026-12-12|12:30|ys:8411|ys:8549'
        kept = {k: row(k)}
        self.assertEqual([], bms.drop_out_of_scope(kept, {k}, {k}))
        self.assertEqual([k], sorted(kept))

    def test_a_row_outside_the_record_is_left_alone(self):
        k = '2026-12-12|15:00|ys:9879|ys:9937'
        kept = {k: row(k)}
        self.assertEqual([], bms.drop_out_of_scope(kept, {'another|key|ys:1|ys:2'}, set()))
        self.assertEqual([k], sorted(kept))


class TheRecordItReads(unittest.TestCase):
    def _write(self, doc):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, 'data'))
        with open(os.path.join(tmp, 'data', 'scope_dropped.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        return tmp

    def test_only_out_of_scope_34_rows_are_keys(self):
        tmp = self._write({'rows': [
            {'match_key': 'a|1|ys:1|ys:2', 'reason': 'out_of_scope_34'},
            {'match_key': 'b|2|ys:3|ys:4', 'reason': 'something_else'},
            {'match_key': '', 'reason': 'out_of_scope_34'},
            'not a row',
        ]})
        keys, rows_read, note = bms.load_scope_dropped(tmp)
        self.assertEqual({'a|1|ys:1|ys:2'}, keys)
        self.assertEqual(4, rows_read, 'the counter has to say how many rows it read, not how many it kept')
        self.assertEqual('ok', note)

    def test_a_missing_file_drops_nothing_and_says_so(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        keys, rows_read, note = bms.load_scope_dropped(tmp)
        self.assertEqual(set(), keys)
        self.assertEqual(0, rows_read)
        self.assertIn('missing', note, 'a fence that read nothing must not read as a clean fence')


class TheDropIsAccounted(unittest.TestCase):
    """A fenced row that leaves with its numbers is a row that left on purpose, not a file that shrank."""

    def test_a_scope_drop_does_not_read_as_a_loss(self):
        # the previous file carried one row with stats and one id; this build dropped it as out of scope
        self.assertTrue(bms.guard_allows(1, 0, 1, 0, 0, 1, 0, 0,
                                         scope_ids=1, scope_stats=1, scope_count=1))
        self.assertFalse(bms.guard_allows(1, 0, 1, 0, 0, 1, 0, 0),
                         'without the accounting the same drop must still refuse')

    def test_an_unaccounted_loss_still_refuses(self):
        self.assertFalse(bms.guard_allows(3, 1, 3, 1, 0, 3, 1, 0,
                                          scope_ids=1, scope_stats=1, scope_count=1))


if __name__ == '__main__':
    unittest.main()

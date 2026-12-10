"""A detected stats disagreement stays on the file until a fresh read settles it.

On 2026-12-10 between 01:16:45Z and 01:34:33Z `stats_conflicts` disappeared from 36 rows and 55 fields: the built
row no longer named the field (those readings had left `stats` a cycle earlier), and the merge pops every field the
built row does not carry (`set(was) - set(row)`). None of the 55 came back as a value either, so the screen lost the
number, the reason and both readings at once.

Absent in a merged row means one of three things - removed, not asked this cycle, or the cycle failed to read it -
and the merge treated all three as the first. `carry` separates them for the fields a run never re-derives.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_stats as B  # noqa: E402
import lineup_index_merge as M  # noqa: E402

# the reference case: the four rows that survived 2026-12-10, and the 36 that did not, differ only in whether the
# cycle touched them. A disk row holding the field, and a built row that does not mention it.
CONFLICT = [{'key': 'shots', 'home': 13, 'away': 11, 'status': 'conflict',
             'sources': [{'source': 'FotMob', 'home': 13}, {'source': 'YSscores', 'home': 7}]}]


def disk_row(**extra):
    row = {'match_key': '2026-12-01|10:00|ys:4688|ys:6454', 'state': 'finished',
           'stats': [{'key': 'possession', 'home': 55, 'away': 45}],
           'stats_conflicts': CONFLICT}
    row.update(extra)
    return row


def built_row(**extra):
    row = {'match_key': '2026-12-01|10:00|ys:4688|ys:6454', 'state': 'finished',
           'stats': [{'key': 'possession', 'home': 55, 'away': 45}]}
    row.update(extra)
    return row


class TheFieldSurvivesARebuildThatDoesNotSpeakAboutIt(unittest.TestCase):
    def merge(self, run, disk=None):
        return M.merge_rows([disk if disk is not None else disk_row()], [disk_row()], [run],
                            carry=('stats_conflicts',))[0]

    def test_a_built_row_without_the_field_does_not_wipe_it(self):
        out = self.merge(built_row())
        self.assertEqual(out['stats_conflicts'], CONFLICT)

    def test_the_same_row_without_carry_still_wipes_it(self):
        # the behaviour that lost the 55 fields, held here so the carry is what makes the difference
        out = M.merge_rows([disk_row()], [disk_row()], [built_row()])[0]
        self.assertNotIn('stats_conflicts', out)

    def test_an_explicit_empty_list_clears_it(self):
        out = self.merge(built_row(stats_conflicts=[]))
        self.assertEqual(out['stats_conflicts'], [])

    def test_a_new_list_replaces_it(self):
        fresh = [{'key': 'possession', 'status': 'conflict'}]
        out = self.merge(built_row(stats_conflicts=fresh))
        self.assertEqual(out['stats_conflicts'], fresh)

    def test_a_row_the_run_failed_to_read_keeps_the_disk_field(self):
        # a failed read rebuilds the row with no numbers at all; that is not a statement that the disagreement
        # was settled
        out = self.merge(built_row(stats=[]))
        self.assertEqual(out['stats_conflicts'], CONFLICT)
        self.assertEqual(out['stats'], [])

    def test_other_fields_still_leave_when_the_build_drops_them(self):
        # the field was on the row this run read, and the row it built does not have it: still popped, as before
        was = disk_row(stats_unverified={'shots': 1})
        out = M.merge_rows([was], [was], [built_row()], carry=('stats_conflicts',))[0]
        self.assertNotIn('stats_unverified', out)
        self.assertEqual(out['stats_conflicts'], CONFLICT)


class TheCounterCountsTheFileNotTheRun(unittest.TestCase):
    def test_the_population_is_the_rows_that_hold_the_field(self):
        rows = [disk_row(), built_row(), {'match_key': 'k3', 'stats_conflicts': CONFLICT + CONFLICT}]
        self.assertEqual(B.conflict_population(rows), (2, 3))

    def test_an_empty_list_is_not_a_row_that_holds_one(self):
        self.assertEqual(B.conflict_population([built_row(stats_conflicts=[])]), (0, 0))
        self.assertEqual(B.conflict_population([]), (0, 0))
        self.assertEqual(B.conflict_population(None), (0, 0))

    def test_the_counts_are_written_from_the_population(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_stats.py'), encoding='utf-8') as f:
            source = f.read()
        call = source.index("_conf_pop_rows, _conf_pop_fields = conflict_population(doc['matches'])")
        tail = source[call:call + 600]
        self.assertIn("'stats_conflict_rows': _conf_pop_rows", tail)
        self.assertIn("'stats_conflict_fields': _conf_pop_fields", tail)
        self.assertIn("'stats_conflict_rows_this_run': _conf['rows']", tail)

    def test_the_merge_is_called_with_the_field_carried(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_stats.py'), encoding='utf-8') as f:
            source = f.read()
        self.assertIn("carry=('stats_conflicts',)", source)


if __name__ == '__main__':
    unittest.main()

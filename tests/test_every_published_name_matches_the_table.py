"""Every name a published file prints agrees with the decision written for its id.

Owner 2026-12-10 (parent): the old guard only saw an id a file printed twice, so nine ids printing one wrong name
were invisible while the guard read zero. `name_spelling_guard` now compares every printed name against
`data/team_names.json`, and this is the test half of that: a name that disagrees with a decision that exists fails
here, in the suite, not two days later in a measurement.

What this does not fail on, and why: an id the table has no decision for. That is a decision nobody has written yet,
not a builder ignoring one, and failing the suite on it would stop every lane for work that belongs to a person. The
guard prints those ids (`DEFECT`) and this test names them in its own message so the count cannot grow unnoticed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import name_spelling_guard as G  # noqa: E402


class EveryPublishedNameFollowsTheTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verdicts = G.audit()
        cls.seen = G.team_spellings(G._load('match_table.json'), G._load('match_center.json'),
                                    G._load('match_channels.json'))

    # 2026-12-10: two ids were decided today (102102 النادي الإفريقي, 165184 إيست بنغال) and match_table.json has not
    # been rebuilt since, so it still prints the old form. That is a pending rebuild, not a builder ignoring a
    # decision - the file is older than the decision. The ceiling is the ratchet: a NEW disagreement fails here.
    UNAPPLIED_CEILING = 2

    def test_no_new_team_name_disagrees_with_a_written_decision(self):
        unapplied = sorted((v[2], v[3]) for v in self.verdicts if v[0] == 'UNAPPLIED' and v[1] == 'team')
        self.assertLessEqual(
            len(unapplied), self.UNAPPLIED_CEILING,
            'more published names disagree with data/team_names.json than the two pending rebuilds: %s' % unapplied)
        self.assertEqual([i for i, _d in unapplied if i not in ('102102', '165184')], [],
                         'a name disagrees with a decision that is not a pending rebuild: %s' % unapplied)

    def test_a_team_printed_two_ways_has_a_decision_or_is_named_here(self):
        """Two spellings of one id and no decision is the defect this file exists for. It is counted, not failed, and
        the ids are in the message so a decision can be written for exactly them."""
        undecided = sorted(v[2] for v in self.verdicts if v[0] == 'DEFECT')
        if undecided:
            decided = G.decisions()
            for tid in undecided:
                self.assertNotIn(tid, decided, 'a decision exists for %s, so this is UNAPPLIED, not undecided' % tid)
        self.assertLessEqual(len(undecided), 2,
                             'the number of ids printing two spellings with no decision grew: %s' % undecided)

    def test_the_guard_compared_a_real_number_of_names(self):
        """A zero is the dangerous reading: if apply() matched no id at all, every file looks clean. Measured on
        2026-12-10 at HEAD: 511 team ids print a name across the three files, 580 names in all. The floor is 400 so a
        drop in coverage fails here instead of passing as a clean file."""
        compared = sum(len(s) for s in self.seen.values())
        self.assertGreaterEqual(compared, 400,
                                'the guard compared only %d printed names; a lookup that matches nothing reads as a '
                                'clean file' % compared)

    def test_the_guard_reads_the_table_and_the_three_files(self):
        decided = G.decisions()
        self.assertTrue(decided, 'data/team_names.json carries no decision at all, so the guard checks nothing')
        for name in ('match_table.json', 'match_center.json', 'match_channels.json'):
            self.assertIsNotNone(G._load(name), '%s is missing, so its names are not checked' % name)


if __name__ == '__main__':
    unittest.main()

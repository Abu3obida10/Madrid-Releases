"""One scorers entry per competition: the same list is not drawn four times.

Owner 2026-12-08 (main): competition_scorers.json carried c365:627 under four keys, each with the same 20 scorer and
20 assist rows, so the scorers screen could draw one competition four times - the duplicate the user keeps
reporting. The other spellings stay in the file so a search still finds them, and the rows are folded into the one
entry that is published. A fold is only made where every row is that entry's own row, and the thinning guard lets a
fold through only when it can show exactly that.
"""
import shutil
import atexit
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402
import write_attempt as wt  # noqa: E402

# a refused document is evidence the test asks about; it belongs in a throwaway directory, not
# in the repo's health/refused/ where the next run finds it
wt.REFUSED_DIR = tempfile.mkdtemp(prefix='gate_refused_')
atexit.register(shutil.rmtree, wt.REFUSED_DIR, True)

# the attempt record lives beside the published file now; a test keeps it in a throwaway directory so the repo's
# health/write_attempts/ is not what the run writes into
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)

PIPE = 'الدوري الإنجليزي | الدرجة الأولى'
PLAIN = 'دوري الدرجة الأولى الإنجليزي'
OLD = 'تشامبيونز شيب'


def rows(n=2, prefix='لاعب'):
    return [{'player_ar': '%s %d' % (prefix, i), 'team_ar': 'فريق', 'value': 10 - i, 'rank': i + 1}
            for i in range(n)]


def entry(scorers, assists=None):
    return {'status': 'ok', 'scorers': scorers, 'assists': assists if assists is not None else copy.deepcopy(scorers)}


def doc(comps):
    return {'block': 'competition_scorers', 'competitions': comps}


def folded_pair():
    """A file as it is before the fold and after it, both already carrying the annotated fields."""
    base = entry(rows())
    raw = doc({PLAIN: copy.deepcopy(base), OLD: copy.deepcopy(base)})
    B.annotate([raw], prefer={'c365:1': PLAIN})
    before = copy.deepcopy(raw)
    before['competitions'][OLD]['scorers'] = copy.deepcopy(base['scorers'])
    before['competitions'][OLD]['assists'] = copy.deepcopy(base['assists'])
    before['competitions'][OLD].pop('folded', None)
    return before, copy.deepcopy(raw)


class T(unittest.TestCase):
    def test_a_duplicate_entry_with_the_same_rows_is_folded(self):
        base = entry(rows())
        d = doc({PLAIN: copy.deepcopy(base), OLD: copy.deepcopy(base), PIPE: copy.deepcopy(base)})
        B.annotate([d], prefer={'c365:1': PLAIN})
        comps = d['competitions']
        self.assertEqual(len(comps[PLAIN]['scorers']), 2)
        for k in (OLD, PIPE):
            self.assertEqual(comps[k]['scorers'], [])
            self.assertEqual(comps[k]['assists'], [])
            self.assertEqual(comps[k]['alias_of'], PLAIN)
            self.assertEqual(comps[k]['folded']['identical_to'], PLAIN)
            self.assertEqual(comps[k]['folded']['scorers'], 2)

    def test_a_duplicate_with_a_different_list_merges_the_rows_it_can(self):
        base = entry(rows())
        other = entry(rows() + [{'player_ar': 'لاعب جديد', 'team_ar': 'فريق', 'value': 7, 'rank': 3},
                                {'player_ar': 'بلا فريق', 'team_ar': None, 'value': 6, 'rank': 4}])
        d = doc({PLAIN: copy.deepcopy(base), OLD: other})
        B.annotate([d], prefer={'c365:1': PLAIN})
        comps = d['competitions']
        # the two rows it already had stay once, the new row with a team is merged, the one with no team is parked
        self.assertEqual(len(comps[PLAIN]['scorers']), 3)
        self.assertEqual(comps[OLD]['scorers'], [])
        self.assertEqual(comps[OLD]['merged'], {'added': 2, 'already_in_published': 4, 'no_team': 2, 'into': PLAIN})
        self.assertEqual(len(comps[OLD]['dropped_rows']['scorers']), 3)
        reasons = [r['dropped_reason'] for r in comps[OLD]['dropped_rows']['scorers']]
        self.assertTrue(any('no team' in r for r in reasons))

    def test_a_row_with_no_team_is_parked_and_never_deleted(self):
        base = entry(rows())
        other = entry([{'player_ar': 'بلا فريق', 'team_ar': '', 'value': 6, 'rank': 1}])
        d = doc({PLAIN: copy.deepcopy(base), OLD: other})
        B.annotate([d], prefer={'c365:1': PLAIN})
        parked = d['competitions'][OLD]['dropped_rows']['scorers']
        self.assertEqual(len(parked), 1)
        self.assertEqual(parked[0]['player_ar'], 'بلا فريق')
        self.assertEqual(parked[0]['value'], 6)
        self.assertEqual(len(d['competitions'][PLAIN]['scorers']), 2)

    def test_a_duplicate_is_merged_into_an_entry_that_carries_nothing_yet(self):
        d = doc({PLAIN: entry([]), OLD: entry(rows())})
        B.annotate([d], prefer={'c365:1': PLAIN})
        self.assertEqual(len(d['competitions'][PLAIN]['scorers']), 2)
        self.assertEqual(d['competitions'][OLD]['scorers'], [])
        self.assertEqual(d['competitions'][OLD]['merged']['added'], 4)

    def test_the_guard_lets_an_identical_fold_through(self):
        before, after = folded_pair()
        self.assertLess(B.nonnull(after), B.nonnull(before))
        tmp = os.path.join(tempfile.mkdtemp(), 'competition_scorers.json')
        json.dump(before, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertTrue(B.write(tmp, after))
        written = json.load(open(tmp, encoding='utf-8'))
        self.assertEqual(written['competitions'][OLD]['scorers'], [])

    def test_the_guard_still_refuses_a_real_thinning(self):
        before, after = folded_pair()
        # the published entry lost a row and the other spelling did not carry it either: nothing can be folded
        after['competitions'][PLAIN]['scorers'] = after['competitions'][PLAIN]['scorers'][:1]
        tmp = os.path.join(tempfile.mkdtemp(), 'competition_scorers.json')
        json.dump(before, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertFalse(B.write(tmp, after))
        written = json.load(open(tmp, encoding='utf-8'))
        self.assertEqual(len(written['competitions'][PLAIN]['scorers']), 2)
        with open(wt.attempt_path(tmp), encoding='utf-8') as f:
            self.assertTrue(json.load(f)['refused'], 'the refusal is recorded beside the file, not in it')
        self.assertNotIn('write_attempt', written, 'the published file is data only')

    def test_a_fold_whose_rows_are_not_identical_is_not_forgiven(self):
        before, after = folded_pair()
        # the same fold, but one row on disk was not the survivor's: the guard must not take the fold's word for it
        before['competitions'][OLD]['scorers'].append({'player_ar': 'زائد', 'team_ar': 'فريق', 'value': 1, 'rank': 9})
        tmp = os.path.join(tempfile.mkdtemp(), 'competition_scorers.json')
        json.dump(before, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertFalse(B.write(tmp, after))


if __name__ == '__main__':
    unittest.main()

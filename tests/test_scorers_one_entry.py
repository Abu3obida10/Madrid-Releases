"""One scorers entry per competition: the same list is not drawn four times.

Owner 2026-12-08 (main): competition_scorers.json carried c365:627 under four keys, each with the same 20 scorer and
20 assist rows, so the scorers screen could draw one competition four times - the duplicate the user keeps
reporting. The other spellings stay in the file so a search still finds them, and the rows are folded into the one
entry that is published. A fold is only made where every row is that entry's own row, and the thinning guard lets a
fold through only when it can show exactly that.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402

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

    def test_rows_that_are_not_the_published_entrys_own_are_kept(self):
        base = entry(rows())
        other = entry(rows(3, 'تاني'))
        d = doc({PLAIN: copy.deepcopy(base), OLD: other})
        B.annotate([d], prefer={'c365:1': PLAIN})
        self.assertEqual(len(d['competitions'][OLD]['scorers']), 3)
        self.assertTrue(d['competitions'][OLD]['alias_rows_kept'])
        self.assertNotIn('folded', d['competitions'][OLD])

    def test_nothing_is_folded_into_an_entry_that_does_not_carry_the_rows(self):
        d = doc({PLAIN: entry([]), OLD: entry(rows())})
        B.annotate([d], prefer={'c365:1': PLAIN})
        self.assertEqual(len(d['competitions'][OLD]['scorers']), 2)
        self.assertNotIn('folded', d['competitions'][OLD])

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
        self.assertTrue(written['write_attempt']['refused'])

    def test_a_fold_whose_rows_are_not_identical_is_not_forgiven(self):
        before, after = folded_pair()
        # the same fold, but one row on disk was not the survivor's: the guard must not take the fold's word for it
        before['competitions'][OLD]['scorers'].append({'player_ar': 'زائد', 'team_ar': 'فريق', 'value': 1, 'rank': 9})
        tmp = os.path.join(tempfile.mkdtemp(), 'competition_scorers.json')
        json.dump(before, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertFalse(B.write(tmp, after))


if __name__ == '__main__':
    unittest.main()

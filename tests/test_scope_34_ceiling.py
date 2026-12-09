"""The 34 competitions are the ceiling, and his three clubs are the one exception.

Owner 2026-12-10 (user via parent): "الـ34 بطولة والـ30 نادي هم السقف. مفيش أي محتوى برّه... أي حاجة برّه الـ34
تتحذف من المخرجات مش تتوسّع." And: a match of Al Ahly, Real Madrid or Manchester United is shown in any competition.
The deletion is declared by key so the shrink guard still catches a real loss.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as C  # noqa: E402

SHOWN = 'الدوري المصري'
HIDDEN = 'الدوري الهولندي'


def row(key, comp):
    return {'match_key': key, 'competition_ar': comp}


class ScopeCeiling(unittest.TestCase):
    def test_a_competition_outside_the_34_is_dropped_with_its_reason(self):
        rows = [row('2026-12-09|20:00|ys:1|ys:2', SHOWN), row('2026-12-09|20:00|ys:3|ys:4', HIDDEN)]
        kept, dropped = C.drop_out_of_scope(rows, {SHOWN}, set())
        self.assertEqual([r['match_key'] for r in kept], ['2026-12-09|20:00|ys:1|ys:2'])
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')
        self.assertEqual(dropped[0]['competition_ar'], HIDDEN)

    def test_his_three_clubs_are_kept_in_any_competition(self):
        rows = [row('2026-12-09|20:00|ys:8633|ys:4', HIDDEN)]      # real madrid's team id in the key
        kept, dropped = C.drop_out_of_scope(rows, {SHOWN}, {'ys:8633'})
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])

    def test_the_saudi_al_ahly_is_not_the_egyptian_one(self):
        rows = [row('2026-12-19|17:00|ys:7001|ys:7002', HIDDEN)]   # not the id in favorites_fixtures.json
        kept, dropped = C.drop_out_of_scope(rows, {SHOWN}, {'ys:101745'})
        self.assertEqual(kept, [])
        self.assertEqual(len(dropped), 1)

    def test_an_unreadable_table_drops_nothing(self):
        rows = [row('2026-12-09|20:00|ys:3|ys:4', HIDDEN)]
        kept, dropped = C.drop_out_of_scope(rows, None, set())
        self.assertEqual(kept, rows)
        self.assertEqual(dropped, [])


class TheGuardStillCatchesARealLoss(unittest.TestCase):
    def test_a_declared_scope_drop_passes(self):
        prev = [row('k1', SHOWN), row('k2', HIDDEN)]
        out = [row('k1', SHOWN)]
        C.guard_rows(out, prev, out_of_scope=['k2'])          # no raise

    def test_an_undeclared_missing_row_stops_the_publish(self):
        prev = [row('k1', SHOWN), row('k2', HIDDEN), row('k3', HIDDEN)]
        out = [row('k1', SHOWN)]
        with self.assertRaises(ValueError):
            C.guard_rows(out, prev, out_of_scope=['k2'])

    def test_nothing_dropped_is_still_fine(self):
        prev = [row('k1', SHOWN)]
        C.guard_rows(prev, prev)


class ScopeIsReadFromTheFilesNotGuessed(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.table = os.path.join(self.root, 'competition_alias_table.json')
        self.fav = os.path.join(self.root, 'favorites_fixtures.json')
        with open(self.table, 'w', encoding='utf-8') as f:
            json.dump({'entries': [{'centre_string': SHOWN, 'render': 'show'},
                                   {'centre_string': HIDDEN, 'render': 'hide'}]}, f, ensure_ascii=False)
        with open(self.fav, 'w', encoding='utf-8') as f:
            json.dump({'team_ids': {'real_madrid': 'ys:8633', 'al_ahly': 'ys:101745'}}, f)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_shown_and_favourites_come_from_the_files(self):
        shown, fav = C.load_scope(self.table, self.fav)
        self.assertEqual(shown, {SHOWN})
        self.assertEqual(fav, {'ys:8633', 'ys:101745'})


if __name__ == '__main__':
    unittest.main()


class TheGoalFileHasTheSameCeiling(unittest.TestCase):
    def setUp(self):
        import build_match_scorers as S
        self.S = S
        self.path = os.path.join(tempfile.mkdtemp(), 'dropped.json')

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)

    def test_an_out_of_scope_goal_row_is_deleted_and_recorded(self):
        doc = {'rows': [{'match_key': 'k1', 'competition': SHOWN},
                        {'match_key': 'k2', 'competition': HIDDEN}]}
        dropped = self.S.drop_out_of_scope_rows(doc, {SHOWN}, set(), path=self.path)
        self.assertEqual([r['match_key'] for r in doc['rows']], ['k1'])
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')
        with open(self.path, encoding='utf-8') as f:
            rec = json.load(f)
        self.assertEqual(rec['rows'][0]['match_key'], 'k2')

    def test_a_favourite_goal_row_survives_in_any_competition(self):
        doc = {'rows': [{'match_key': '2026-12-09|20:00|ys:8633|ys:9', 'competition': HIDDEN}]}
        dropped = self.S.drop_out_of_scope_rows(doc, {SHOWN}, {'ys:8633'}, path=self.path)
        self.assertEqual(dropped, [])
        self.assertEqual(len(doc['rows']), 1)

    def test_an_unreadable_table_deletes_nothing_here_either(self):
        doc = {'rows': [{'match_key': 'k2', 'competition': HIDDEN}]}
        self.assertEqual(self.S.drop_out_of_scope_rows(doc, None, set(), path=self.path), [])
        self.assertEqual(len(doc['rows']), 1)

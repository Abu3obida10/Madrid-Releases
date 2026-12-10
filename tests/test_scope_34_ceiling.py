"""The 34 competitions are the ceiling, and a string the table never classified is a question, not a verdict.

"الـ34 بطولة والـ30 نادي هم السقف... أي حاجة برّه الـ34 تتحذف من المخرجات",
"ماتشات الأهلي وريال مدريد ومانشستر يونايتد تفضل تظهر في أي بطولة", and after four rows inside the ceiling were
deleted by silence: "النص اللي مش متحلّ ميتحذفش وميتعرضش كأنه محسوم — يفضل في الملف وعليه علامة scope_unresolved".

Three states, three written outcomes: hidden -> deleted, resolved -> shown, unresolved -> kept and flagged.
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
import build_match_scorers as S  # noqa: E402
import channel_merge as M  # noqa: E402

SHOWN = 'الدوري المصري'
HIDDEN = 'الدوري الهولندي'
UNKNOWN = 'كأس السوبر الإيطالي'


def row(key, comp):
    return {'match_key': key, 'competition_ar': comp}


class ThreeStates(unittest.TestCase):
    def test_a_hidden_competition_is_deleted_with_its_reason(self):
        rows = [row('k1', SHOWN), row('k2', HIDDEN)]
        kept, dropped, unknown = C.drop_out_of_scope(rows, {SHOWN}, set(), {HIDDEN})
        self.assertEqual([r['match_key'] for r in kept], ['k1'])
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')
        self.assertEqual(unknown, [])

    def test_an_unclassified_string_is_kept_and_flagged_not_deleted(self):
        rows = [row('k3', UNKNOWN)]
        kept, dropped, unknown = C.drop_out_of_scope(rows, {SHOWN}, set(), {HIDDEN})
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])
        self.assertEqual(unknown, [UNKNOWN])
        self.assertIn('scope_unresolved', kept[0])
        self.assertIn('never classified', kept[0]['scope_unresolved'])

    def test_his_three_clubs_are_kept_in_a_hidden_competition(self):
        rows = [row('2026-12-09|20:00|ys:8633|ys:4', HIDDEN)]
        kept, dropped, _ = C.drop_out_of_scope(rows, {SHOWN}, {'ys:8633'}, {HIDDEN})
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])

    def test_the_saudi_al_ahly_is_not_the_egyptian_one(self):
        rows = [row('2026-12-19|17:00|ys:7001|ys:7002', HIDDEN)]
        kept, dropped, _ = C.drop_out_of_scope(rows, {SHOWN}, {'ys:101745'}, {HIDDEN})
        self.assertEqual(kept, [])
        self.assertEqual(len(dropped), 1)

    def test_an_unreadable_table_drops_nothing(self):
        rows = [row('k2', HIDDEN)]
        kept, dropped, _ = C.drop_out_of_scope(rows, None, set(), set())
        self.assertEqual(kept, rows)
        self.assertEqual(dropped, [])


class TheGuardStillCatchesARealLoss(unittest.TestCase):
    def test_a_declared_scope_drop_passes(self):
        C.guard_rows([row('k1', SHOWN)], [row('k1', SHOWN), row('k2', HIDDEN)], out_of_scope=['k2'])

    def test_an_undeclared_missing_row_stops_the_publish(self):
        with self.assertRaises(ValueError):
            C.guard_rows([row('k1', SHOWN)], [row('k1', SHOWN), row('k2', HIDDEN), row('k3', HIDDEN)],
                         out_of_scope=['k2'])


class ScopeIsReadFromTheFilesNotGuessed(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.table = os.path.join(self.root, 'competition_alias_table.json')
        self.fav = os.path.join(self.root, 'favorites_fixtures.json')
        with open(self.table, 'w', encoding='utf-8') as f:
            json.dump({'followed': [SHOWN, UNKNOWN],
                       'entries': [{'centre_string': SHOWN, 'render': 'show'},
                                   {'centre_string': HIDDEN, 'render': 'hide'},
                                   {'centre_string': UNKNOWN, 'render': 'hide'}]}, f, ensure_ascii=False)
        with open(self.fav, 'w', encoding='utf-8') as f:
            json.dump({'team_ids': {'real_madrid': 'ys:8633', 'al_ahly': 'ys:101745'}}, f)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_a_name_in_his_own_list_is_never_hidden_by_the_index(self):
        in_scope, hidden, fav = C.load_scope(self.table, self.fav)
        self.assertIn(SHOWN, in_scope)
        self.assertIn(UNKNOWN, in_scope)       # followed wins over the index
        self.assertNotIn(UNKNOWN, hidden)
        self.assertEqual(hidden, {HIDDEN})
        self.assertEqual(fav, {'ys:8633', 'ys:101745'})


class TheGoalFileHasTheSameRule(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'dropped.json')

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)

    def test_hidden_is_deleted_and_recorded(self):
        doc = {'rows': [{'match_key': 'k1', 'competition': SHOWN}, {'match_key': 'k2', 'competition': HIDDEN}]}
        dropped = S.drop_out_of_scope_rows(doc, {SHOWN}, set(), {HIDDEN}, path=self.path)
        self.assertEqual([r['match_key'] for r in doc['rows']], ['k1'])
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')

    def test_unclassified_is_kept_and_flagged(self):
        doc = {'rows': [{'match_key': 'k3', 'competition': UNKNOWN}]}
        dropped = S.drop_out_of_scope_rows(doc, {SHOWN}, set(), {HIDDEN}, path=self.path)
        self.assertEqual(dropped, [])
        self.assertIn('scope_unresolved', doc['rows'][0])


class TheChannelFileFollowsTheCentre(unittest.TestCase):

    def setUp(self):
        # 2026-12-10: scope_filter writes the dropped rows it found to `path`, and with no path it writes the
        # published record - which is how a test row landed in data/scope_dropped_channels.json on main.
        self.path = os.path.join(tempfile.mkdtemp(), 'dropped.json')

    def tearDown(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)

    def test_a_row_the_centre_still_carries_is_kept_whatever_it_says(self):
        rows = [{'match_key': 'k1', 'competition': HIDDEN}]
        kept, dropped = M.scope_filter(rows, centre_keys={'k1'}, shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])

    def test_a_hidden_row_the_centre_dropped_is_dropped_here_too(self):
        rows = [{'match_key': 'k2', 'competition': HIDDEN}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        self.assertEqual(kept, [])
        self.assertEqual(len(dropped), 1)

    def test_the_dropped_row_is_recorded_in_the_file_it_was_given(self):
        # the redirection must not be a way of not recording at all: the row still lands, in the test's own file
        rows = [{'match_key': 'k2', 'competition': HIDDEN}]
        M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        doc = json.load(open(self.path, encoding='utf-8'))
        self.assertEqual([r['match_key'] for r in doc['rows']], ['k2'])

    def test_an_unclassified_row_is_kept_and_flagged(self):
        rows = [{'match_key': 'k3', 'competition': UNKNOWN}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        self.assertEqual(dropped, [])
        self.assertIn('scope_unresolved', kept[0])

    def test_a_competition_the_table_shows_is_never_called_unclassified(self):
        """كأس العالم تحت 17 سنة: in his 34, render show, and the centre carries none of it.

        The row was kept (right) and flagged "not in his 34 and the alias table has never classified it" (wrong):
        the filter only asked whether the string was hidden, and `show` is not hidden. A flag that describes the
        filter's own gap as the row's is the same defect as a refusal that names the wrong reason.
        """
        rows = [{'match_key': '2026-12-10|13:30|ys:6585|ys:1068865', 'competition': SHOWN}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        self.assertEqual([r['match_key'] for r in kept], ['2026-12-10|13:30|ys:6585|ys:1068865'])
        self.assertEqual(dropped, [])
        self.assertNotIn('scope_unresolved', kept[0])

    def test_a_name_his_list_carries_is_shown_even_when_the_index_says_hide(self):
        rows = [{'match_key': 'k5', 'competition': SHOWN}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(),
                                       hidden={SHOWN, HIDDEN}, path=self.path)
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, [])
        self.assertNotIn('scope_unresolved', kept[0])

    def test_the_three_states_are_three_outcomes(self):
        rows = [{'match_key': 'a', 'competition': SHOWN}, {'match_key': 'b', 'competition': HIDDEN},
                {'match_key': 'c', 'competition': UNKNOWN}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN}, path=self.path)
        self.assertEqual([r['match_key'] for r in kept], ['a', 'c'])
        self.assertEqual([r['match_key'] for r in dropped], ['b'])
        self.assertNotIn('scope_unresolved', kept[0])
        self.assertIn('scope_unresolved', kept[1])


if __name__ == '__main__':
    unittest.main()

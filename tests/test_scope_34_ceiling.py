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
import centre_guard as G  # noqa: E402
import kickoff_reread_queue as Q  # noqa: E402
import match_identity  # noqa: E402
import datetime as dt  # noqa: E402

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
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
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

    def test_a_hidden_row_the_centre_does_not_carry_is_kept_and_marked(self):
        """2026-12-10: the row is no longer deleted. Hiding and deleting were the same act here, and the file was
        paying for the hiding with the data - 365 rows a cycle, each one a source read again if that competition were
        followed later. The screen joins on the centre, so a marked row cannot reach it either way."""
        rows = [{'match_key': 'k2', 'competition': HIDDEN, 'channel': 'قناة'}]
        kept, dropped = M.scope_filter(rows, centre_keys=set(), shown={SHOWN}, fav_ids=set(), hidden={HIDDEN},
                                       path=self.path)
        self.assertEqual([r['match_key'] for r in kept], ['k2'])
        self.assertEqual(kept[0]['scope'], 'hidden')
        self.assertIn('outside the 34 competitions', kept[0]['scope_reason'])
        self.assertEqual(kept[0]['channel'], 'قناة', 'the row is marked, not emptied')
        self.assertEqual(len(dropped), 1)
        self.assertEqual(dropped[0]['reason'], 'out_of_scope_34')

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
        self.assertEqual([r['match_key'] for r in kept], ['a', 'b', 'c'], 'every row stays in the file')
        self.assertEqual([r['match_key'] for r in dropped], ['b'], 'and the record names the one that is hidden')
        self.assertNotIn('scope', kept[0])
        self.assertNotIn('scope_unresolved', kept[0])
        self.assertEqual(kept[1]['scope'], 'hidden')
        self.assertNotIn('scope', kept[2])
        self.assertIn('scope_unresolved', kept[2])


class TheMarkedRowsStayAndTheReadersSkipThem(unittest.TestCase):
    """One rule, asked by every lane that walks fixtures: match_identity.scope_hidden.

    Deleting the rows was doing two jobs - keeping them off the screen and keeping them out of the counts. The screen
    never walked them (it joins the centre on match_key), so only the second job was real, and it was being paid for
    with the data. The mark keeps the second job and gives the rows back.
    """

    def test_the_rule_lives_in_one_place(self):
        self.assertTrue(match_identity.scope_hidden({'scope': 'hidden'}))
        self.assertFalse(match_identity.scope_hidden({'scope': 'shown'}))
        self.assertFalse(match_identity.scope_hidden({}))
        self.assertFalse(match_identity.scope_hidden({'scope': None}))
        self.assertEqual([r['match_key'] for r in match_identity.visible_rows(
            [{'match_key': 'a'}, {'match_key': 'b', 'scope': 'hidden'}])], ['a'])

    def test_the_guard_counts_the_same_fixtures_it_counted_before(self):
        ch = {'matches': [{'match_key': '2026-12-10|13:00|ys:1|ys:2'},
                          {'match_key': '2026-12-10|18:00|ys:3|ys:4', 'scope': 'hidden'}]}
        ct = {'matches': [{'match_key': '2026-12-10|13:00|ys:1|ys:2'}]}
        chan, centre, missing, only, name_diff, kick_diff, names = G.compare(ch, ct)
        self.assertEqual(sorted(chan), sorted(centre), 'the marked row is not a fixture on the channel side')
        self.assertEqual(missing, [])
        self.assertEqual(only, [])
        self.assertEqual(kick_diff, [])

    def test_the_reread_queue_does_not_ask_about_a_marked_row(self):
        now = dt.datetime(2026, 12, 10, 3, 0, tzinfo=dt.timezone.utc)
        feed = {'matches': [
            {'match_key': '2026-12-13|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-13T18:00:00Z'},
            {'match_key': '2026-12-13|20:00|ys:3|ys:4', 'kickoff_utc': '2026-12-13T20:00:00Z',
             'scope': 'hidden'}]}
        rows = Q.build(feed, now)['rows']
        self.assertEqual([r['match_key'] for r in rows], ['2026-12-13|18:00|ys:1|ys:2'])

    def test_the_ocr_pass_reads_the_file_through_the_same_rule(self):
        """The OCR pass walks rows and spends a picture read on each one, so a marked row is a cost and a claim it
        should never make. It is asserted at the source because running it needs tesseract and a network."""
        with open(os.path.join(ROOT, 'scripts', 'telegram_ocr.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn('match_identity.visible_rows(', src)
        self.assertNotIn("rows = json.load(open(MC, encoding='utf-8'))['matches']", src)


if __name__ == '__main__':
    unittest.main()

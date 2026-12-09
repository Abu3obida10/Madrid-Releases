"""The score backfill reader: what it reads, and what it refuses to write.

Every test here is a rule the publisher depends on: a fixture that already has a score is never touched, a
postponed fixture is never filled, a page is only this fixture's page when the teams say so, and a score with
no page and read time behind it is not written at all.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import backfill_scores as BF
import build_match_center as B

NOW = dt.datetime(2026, 12, 7, 1, 0, tzinfo=dt.timezone.utc)


def row(**kw):
    r = {'match_key': '2026-12-06|13:00|al-ahly|zamalek',
         'kickoff_utc': '2026-12-06T13:00:00Z',
         'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
         'competition_ar': 'الدوري المصري',
         'status': 'finished',
         'score': None, 'score_home': None, 'score_away': None,
         'canon': '2026-12-06T13:00:00Z|ys:1|ys:2',
         'legacy_keys': ['2026-12-06|13:00|ys:1|ys:2']}
    r.update(kw)
    return r


def game(home, away, hs, as_, kick='2026-12-06T15:00:00+02:00', comp='الدوري المصري',
         status='انتهت', gid=1, hid=None, aid=None):
    return {'id': gid, 'competitionDisplayName': comp, 'statusText': status, 'statusGroup': 4,
            'startTime': kick,
            'homeCompetitor': {'id': hid, 'name': home, 'score': hs},
            'awayCompetitor': {'id': aid, 'name': away, 'score': as_}}


class Select(unittest.TestCase):
    def test_a_past_fixture_with_no_score_is_a_candidate(self):
        cands, skipped = BF.select([row()], NOW)
        self.assertEqual([c['match_key'] for c in cands], ['2026-12-06|13:00|al-ahly|zamalek'])
        self.assertEqual(skipped, [])

    def test_a_fixture_that_already_has_a_score_is_never_touched(self):
        r = row(score={'home': 2, 'away': 1, 'source': 'filgoal'}, score_home=2, score_away=1)
        cands, skipped = BF.select([r], NOW)
        self.assertEqual(cands, [])
        self.assertEqual(skipped[0]['reason'], 'already has a score')

    def test_a_postponed_or_cancelled_fixture_is_never_a_candidate(self):
        for st in ('postponed', 'cancelled', 'abandoned'):
            cands, skipped = BF.select([row(status=st)], NOW)
            self.assertEqual(cands, [], st)
            self.assertIn(st, skipped[0]['reason'])

    def test_a_future_fixture_is_not_a_candidate(self):
        cands, _ = BF.select([row(kickoff_utc='2026-12-08T13:00:00Z')], NOW)
        self.assertEqual(cands, [])

    def test_a_row_without_a_kickoff_is_not_a_candidate(self):
        cands, skipped = BF.select([row(kickoff_utc=None)], NOW)
        self.assertEqual(cands, [])
        self.assertEqual(skipped[0]['reason'], 'no kickoff time')

    def test_a_zero_zero_score_counts_as_a_score(self):
        r = row(score={'home': 0, 'away': 0})
        self.assertTrue(BF.has_score(r))
        self.assertEqual(BF.select([r], NOW)[0], [])


class Competitions(unittest.TestCase):
    def test_a_competition_nobody_covers_is_told_apart_from_a_gap(self):
        rows = [row(match_key='a', competition_ar='zero', score=None),
                row(match_key='b', competition_ar='zero', score=None),
                row(match_key='c', competition_ar='gap', score={'home': 1, 'away': 0}),
                row(match_key='d', competition_ar='gap', score=None),
                row(match_key='e', competition_ar='full', score={'home': 1, 'away': 0})]
        table = {e['competition_ar']: e for e in BF.competition_table(rows, NOW)}
        self.assertEqual(table['zero']['coverage'], 'none')
        self.assertEqual(table['gap']['coverage'], 'gap')
        self.assertEqual(table['full']['coverage'], 'full')
        self.assertEqual(table['zero']['missing'], 2)
        self.assertEqual(table['gap']['past'], 2)


class Names(unittest.TestCase):
    def test_the_same_club_spelled_two_ways_scores_high(self):
        self.assertGreaterEqual(BF.team_sim('إشتريلا أمادورا', 'إستريلا دا أمادورا'), 0.85)
        self.assertGreaterEqual(BF.team_sim('نجم المتلوي', 'النجم الرياضي بالمتلوي'), 0.85)
        self.assertGreaterEqual(BF.team_sim('جل فيسنتي', 'جيل فيسنتي بارسيلوش'), 0.85)

    def test_two_different_clubs_do_not(self):
        self.assertLess(BF.team_sim('الأهلي', 'الزمالك'), BF.NAME_MIN)
        self.assertLess(BF.team_sim('ريال مدريد', 'برشلونة'), BF.NAME_MIN)


class PickGame(unittest.TestCase):
    def test_the_crosswalk_pair_picks_the_game(self):
        cw = {'ys:1': '10', 'ys:2': '20'}
        g = game('Al Ahly', 'Zamalek', 2, 1, hid=10, aid=20)
        got, why, ev = BF.pick_game(row(), [g], cw)
        self.assertIs(got, g)
        self.assertEqual(ev['how'], 'crosswalk pair')

    def test_a_page_that_lists_the_fixture_the_other_way_round_still_matches(self):
        cw = {}
        g = game('الزمالك', 'الأهلي', 1, 2, hid=20, aid=10)
        got, why, ev = BF.pick_game(row(), [g], cw)
        self.assertIs(got, g)
        self.assertEqual(ev['orientation'], 'crossed')

    def test_a_game_on_another_day_is_not_this_fixture(self):
        g = game('الأهلي', 'الزمالك', 2, 1, kick='2026-12-07T22:00:00+02:00')
        got, why, _ = BF.pick_game(row(), [g], {})
        self.assertIsNone(got)

    def test_a_game_an_hour_earlier_on_the_same_day_is_the_fixture_and_records_the_difference(self):
        """The kickoff is an attribute, the day is identity (owner 2026-12-08/09). The lane hands the shared
        matcher the whole day listing, so the same-day rule can fire here at all."""
        g = game('الأهلي', 'الزمالك', 2, 1, kick='2026-12-06T21:00:00+02:00')
        got, why, ev = BF.pick_game(row(), [g], {})
        self.assertIs(got, g)
        self.assertEqual(ev['how'], 'widened_day')
        self.assertTrue(ev.get('kickoff_delta_minutes'))

    def test_two_games_that_match_equally_well_are_not_a_choice(self):
        g1 = game('الأهلي', 'الزمالك', 2, 1, gid=1)
        g2 = game('الأهلي', 'الزمالك', 0, 0, gid=2)
        got, why, _ = BF.pick_game(row(), [g1, g2], {})
        self.assertIsNone(got)
        self.assertIn('equally well', why)

    def test_same_teams_same_minute_other_competition_is_accepted(self):
        """Owner 2026-12-09 02:23 Cairo (parent): two clubs at the same minute are the match, and a competition
        label that disagrees is a naming difference between two sources. It is recorded on the row as
        competition_differs instead of closing the fixture."""
        g = game('الأهلي', 'الزمالك', 2, 1, comp='دوري أبطال أوروبا')
        got, why, ev = BF.pick_game(row(), [g], {})
        self.assertIs(got, g, why)
        self.assertTrue(ev['competition_differs'])

    def test_different_teams_same_minute_is_refused(self):
        """The veto that was removed is the competition one. Two other clubs at the same minute are not this
        fixture, and that guard has not moved."""
        g = game('بيراميدز', 'الإسماعيلي', 2, 1)
        got, why, _ = BF.pick_game(row(), [g], {})
        self.assertIsNone(got)

    def test_same_teams_on_another_day_is_refused(self):
        """Owner 2026-12-09 02:24 Cairo (parent): "نفس الفريقين في يوم مختلف → مرفوض". No two clubs play each other
        twice in one day, so the day is identity exactly as strongly as the minute is, and this guard is written out
        by name rather than left implicit in the widening rule it sits next to. Two sources naming different kickoff
        times inside one Cairo day is one match; a different day is a different match."""
        g = game('الأهلي', 'الزمالك', 2, 1, kick='2026-12-07T15:00:00+02:00')
        got, why, _ = BF.pick_game(row(), [g], {})
        self.assertIsNone(got)

    def test_a_latin_competition_name_is_not_a_contradiction(self):
        r = row(competition_ar='CAF Confederation Cup')
        g = game('الأهلي', 'الزمالك', 2, 1, comp='الكونفدرالية الافريقية')
        got, why, ev = BF.pick_game(r, [g], {})
        self.assertIs(got, g)
        self.assertIn('unverified', ev['competition'])


class Orient(unittest.TestCase):
    def test_a_page_printed_the_other_way_round_is_flipped(self):
        read = {'source': 'filgoal', 'home': 0, 'away': 1, 'names': ['الزمالك', 'الأهلي']}
        out, why = BF.orient(read, row())
        self.assertEqual((out['home'], out['away']), (1, 0))
        self.assertEqual(out['side_order'], 'flipped')

    def test_a_page_whose_teams_are_not_ours_is_thrown_away(self):
        read = {'source': 'filgoal', 'home': 3, 'away': 0, 'names': ['ريال مدريد', 'برشلونة']}
        out, why = BF.orient(read, row())
        self.assertIsNone(out)
        self.assertIn('do not match', why)

    def test_a_page_with_no_score_keeps_its_status_and_no_side_order(self):
        read = {'source': 'filgoal', 'home': None, 'away': None, 'names': ['الأهلي', 'الزمالك'],
                'status_text': 'مؤجلة'}
        out, why = BF.orient(read, row())
        self.assertIsNotNone(out)
        self.assertIsNone(out['side_order'])
        self.assertEqual(BF.read_status(out), 'postponed')


class Pages(unittest.TestCase):
    FG = ('<div class="f"><a><strong>كربلاء</strong></a></div>'
          '<b class="home-score">0 <text> </text></b>'
          '<div class="s"><a><strong>غاز الشمال</strong></a></div>'
          '<b class="away-score"><text> </text> 1</b>'
          '<span class="status over"> انتهت </span>')

    def test_filgoal_page_gives_both_scores_and_both_names(self):
        p = BF.parse_filgoal(self.FG, '380147')
        self.assertEqual((p['home'], p['away']), (0, 1))
        self.assertEqual(p['names'], ['كربلاء', 'غاز الشمال'])
        self.assertEqual(BF.read_status(p), 'ended')
        self.assertEqual(p['url'], 'https://www.filgoal.com/matches/380147')

    def test_ysscores_page_title_gives_the_result_and_the_names(self):
        body = ('<html><head><title>نتيجة مباراة بيترو أتلتيكو ونواذيبو 0-0 | دوري أبطال أفريقيا</title></head>'
                '<body></body></html>')
        p = BF.parse_ysscores(body, '13175411')
        self.assertEqual((p['home'], p['away']), (0, 0))
        self.assertEqual(p['names'], ['بيترو أتلتيكو', 'نواذيبو'])
        self.assertEqual(BF.read_status(p), 'ended')

    def test_a_live_title_is_not_an_ended_match(self):
        body = ('<html><head><title>نتيجة مباراة الأهلي والزمالك 1-0 | مباشر</title></head></html>')
        p = BF.parse_ysscores(body, '1')
        self.assertEqual(BF.read_status(p), 'live')

    def test_a_source_printing_minus_one_has_no_score(self):
        g = game('الأهلي', 'الزمالك', -1, -1)
        p = BF.parse_365(g)
        self.assertIsNone(BF.score_pair(p))

    def test_a_void_status_word_beats_an_ended_group(self):
        g = game('الأهلي', 'الزمالك', 2, 1, status='تأجلت')
        self.assertEqual(BF.read_status(BF.parse_365(g)), 'postponed')


class Apply(unittest.TestCase):
    def rec(self, **kw):
        r = {'match_key': 'a', 'status': 'finished', 'score': None, 'score_home': None, 'score_away': None,
             'state': 'unknown', 'minute': 77}
        r.update(kw)
        return r

    def sb(self, **kw):
        s = {'home': 2, 'away': 1, 'source': 'filgoal', 'state': 'single_source_filgoal',
             'source_url': 'https://www.filgoal.com/matches/1',
             'read_at_utc': '2026-12-07T00:10:00Z', 'status': 'finished'}
        s.update(kw)
        return s

    def test_a_missing_score_is_filled_with_its_proof(self):
        r = self.rec()
        self.assertEqual(B.apply_score_backfill(r, self.sb()), 1)
        self.assertEqual((r['score']['home'], r['score']['away']), (2, 1))
        self.assertEqual(r['score']['verified_url'], 'https://www.filgoal.com/matches/1')
        self.assertEqual(r['score']['as_of'], '2026-12-07T00:10:00Z')
        self.assertEqual(r['read_at_utc'], '2026-12-07T00:10:00Z')
        self.assertEqual(r['state'], 'single_source_filgoal')

    def test_an_existing_score_is_never_overwritten(self):
        r = self.rec(score={'home': 5, 'away': 0}, score_home=5, score_away=0)
        self.assertEqual(B.apply_score_backfill(r, self.sb()), 0)
        self.assertEqual(r['score'], {'home': 5, 'away': 0})

    def test_a_postponed_row_is_never_filled(self):
        r = self.rec(status='postponed')
        self.assertEqual(B.apply_score_backfill(r, self.sb()), 0)
        self.assertIsNone(r['score'])

    def test_a_score_on_a_scheduled_row_makes_it_finished(self):
        r = self.rec(status='scheduled')
        self.assertEqual(B.apply_score_backfill(r, self.sb()), 0 + 1)
        self.assertEqual(r['status'], 'finished')
        self.assertIsNone(r['minute'])

    def test_a_live_row_keeps_its_status(self):
        r = self.rec(status='live')
        B.apply_score_backfill(r, self.sb())
        self.assertEqual(r['status'], 'live')

    def test_an_empty_scorer_list_becomes_unknown_not_zero(self):
        # a filled score with scorers {home: [], away: []} would read as 'there were no goals' on a 2-2
        r = self.rec(scorers={'home': [], 'away': []})
        B.apply_score_backfill(r, self.sb())
        self.assertIsNone(r['scorers'])

    def test_a_scorer_list_the_row_already_has_survives(self):
        sc = {'home': [{'player': 'x', 'minute': 5, 'type': 'goal'}], 'away': []}
        r = self.rec(scorers=sc)
        B.apply_score_backfill(r, self.sb(home=1, away=0))
        self.assertEqual(r['scorers'], sc)

    def test_a_row_with_no_page_behind_the_score_is_not_applied(self):
        rows = {'a': {'home': 2, 'away': 1, 'source': 'filgoal', 'read_at_utc': '2026-12-07T00:10:00Z'}}
        orig = B.load
        try:
            B.load = lambda p: {'rows': rows}
            self.assertEqual(B.load_score_backfill(), {})
        finally:
            B.load = orig

    def test_a_row_with_no_read_time_is_not_applied(self):
        rows = {'a': {'home': 2, 'away': 1, 'source_url': 'https://x/1'}}
        orig = B.load
        try:
            B.load = lambda p: {'rows': rows}
            self.assertEqual(B.load_score_backfill(), {})
        finally:
            B.load = orig


if __name__ == '__main__':
    unittest.main()

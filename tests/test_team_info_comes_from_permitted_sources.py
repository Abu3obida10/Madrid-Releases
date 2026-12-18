#!/usr/bin/env python3
"""The club block is built from permitted material and the guard names a banned source inside it."""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


guard = _load('guard_team_info', os.path.join(HERE, '..', 'scripts', 'check_team_info_names_a_permitted_source.py'))


class TheBlock(unittest.TestCase):

    def setUp(self):
        import build_match_details_feed as f
        self.f = f

    def _doc(self, form=True, scorer=True):
        doc = {'teams': {}, 'form': {}}
        if form:
            doc['form']['home'] = {'last5': [{'date': '2026-12-01', 'result': 'W'}], 'count': 5, 'source': 'match_center'}
        if scorer:
            doc['teams']['home'] = {'top_scorer': {'kind': 'competition_top', 'player': 'x', 'rank': 4}}
        return doc

    def test_the_block_carries_the_form_from_the_centre(self):
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertEqual(len(b['home']['form']['last5']), 1)
        self.assertTrue(b['home']['form']['derived'])

    def test_the_scorer_list_is_not_called_the_club_top_scorer(self):
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertIn('in_competition_top20', b['home'])
        self.assertNotIn('top_scorer', b['home'])
        self.assertNotIn('assists_leader', b['home'])

    def test_the_rating_is_a_named_absence_not_a_number(self):
        # Owner 2026-12-18 (parent 15:11 EET): this asserted `not_permitted_source`, and the block has said
        # `not_read: no source this build reads states a club rating` since the sentence was written
        # (build_match_details_feed.py:6562, build_match_stats.py:2935). The two are different facts - `not_read` is
        # "no source says it", `not_permitted_source` is "a source says it and this lane may not use it" - and the
        # code is right about which one happens here.
        b = self.f.team_numbers_block(self._doc(), {})
        self.assertIn('not_read', b['absent_global']['team_rating'])
        self.assertNotIn('team_rating', b['home'])

    def test_no_block_at_all_when_nothing_is_known(self):
        self.assertIsNone(self.f.team_numbers_block({'teams': {}, 'form': {}}, {}))


class TheGuard(unittest.TestCase):

    def test_a_banned_source_inside_the_block_is_named(self):
        doc = {'match_key': 'k1', 'teamInfo': {'home': {'source_url': 'not_permitted_source'}}}
        self.assertIn('k1', guard.check(doc, 'k1'))
        self.assertIn('teamInfo.home', guard.check(doc, 'k1'))

    def test_a_fotmob_source_is_named(self):
        doc = {'teamInfo': {'away': {'source': 'FotMob team page'}}}
        self.assertIsNotNone(guard.check(doc))

    def test_a_permitted_block_passes(self):
        doc = {'teamInfo': {'home': {'form': {'derived': True, 'source': 'match_center'}}}}
        self.assertIsNone(guard.check(doc))

    def test_a_record_that_is_not_published_does_not_fail_the_guard(self):
        doc = {'matches': [{'match_key': 'k1', 'teamInfo': {'home': {'source': 'match_center'}}}],
               'orphans': [{'match_key': 'old', 'teamInfo': {'home': {'source_url': 'not_permitted_source'}}}]}
        self.assertIsNone(guard.check(doc))

    def test_a_published_row_with_a_banned_source_still_fails(self):
        doc = {'matches': [{'match_key': 'k1', 'teamInfo': {'home': {'source': 'FotMob'}}}]}
        self.assertIsNotNone(guard.check(doc))



if __name__ == '__main__':
    unittest.main()


class TheStatsBlock(unittest.TestCase):
    """The block the app actually parses: matches[].teamInfo out of match_stats.json."""

    def setUp(self):
        import build_match_stats as st
        self.st = st

    def _row(self, comp='دوري أبطال أوروبا'):
        return {'match_key': '2026-12-15|20:00|ys:10|ys:20', 'kickoff_utc': '2026-12-15T18:00:00Z',
                'home_name_ar': 'ريال مدريد', 'away_name_ar': 'برشلونة', 'competition_ar': comp}

    def _centre(self):
        return [
            {'match_key': 'm1', 'status': 'finished', 'kickoff_utc': '2026-12-01T18:00:00Z',
             'home_team_id': '10', 'away_team_id': '99', 'score_home': 2, 'score_away': 1,
             'home_ar': 'ريال مدريد', 'away_ar': 'فريق'},
            {'match_key': 'm2', 'status': 'finished', 'kickoff_utc': '2026-12-05T18:00:00Z',
             'home_team_id': '99', 'away_team_id': '10', 'score_home': 0, 'score_away': 3,
             'home_ar': 'فريق', 'away_ar': 'ريال مدريد'},
            {'match_key': 'm3', 'status': 'not_started', 'kickoff_utc': '2026-12-20T18:00:00Z',
             'home_team_id': '10', 'away_team_id': '99', 'score_home': None, 'score_away': None,
             'home_ar': 'ريال مدريد', 'away_ar': 'فريق'},
        ]

    def test_form_comes_from_the_centre_and_skips_unplayed_and_later_rows(self):
        b = self.st.team_numbers_block(self._row(), self._centre(), None)
        last5 = b['home']['form']['last5']
        self.assertEqual([r['result'] for r in last5], ['W', 'W'])
        self.assertEqual([r['match_key'] for r in last5], ['m2', 'm1'])

    def test_a_side_with_no_history_gets_no_form_and_no_block_of_its_own(self):
        b = self.st.team_numbers_block(self._row(), self._centre(), None)
        self.assertNotIn('away', b)

    def test_the_rating_is_always_a_named_absence(self):
        # the stats builder's copy of the same sentence (build_match_stats.py:2935), same reason as TheBlock's above
        b = self.st.team_numbers_block(self._row(), self._centre(), None)
        self.assertIn('not_read', b['absent_global']['team_rating'])

    def test_the_competition_list_is_named_as_a_competition_list(self):
        doc = {'competitions': {'دوري أبطال أوروبا': {'scorers': [
            {'rank': 1, 'player_ar': 'لاعب', 'team_ar': 'ريال مدريد', 'value': 9},
            {'rank': 2, 'player_ar': 'آخر', 'team_ar': 'فريق', 'value': 7}]}}}
        b = self.st.team_numbers_block(self._row(), self._centre(), doc)
        top = b['home']['in_competition_top20']
        self.assertEqual(top['scorers']['kind'], 'competition_top')
        self.assertEqual(top['scorers']['rank'], 1)
        self.assertNotIn('top_scorer', b['home'])


class TheWritePass(unittest.TestCase):
    """The pass that runs on the list that ships: no banned block survives it, and no row is silent."""

    def setUp(self):
        import build_match_stats as st
        self.st = st

    def test_a_block_from_an_excluded_source_is_removed_at_the_write(self):
        doc = {'matches': [{'match_key': '2026-12-04|14:00|ys:1|ys:2',
                            'teamInfo': {'home': {'source_url': 'not_permitted_source'}}}]}
        self.st.settle_the_club_block(doc, [], None)
        rec = doc['matches'][0]
        self.assertNotIn('teamInfo', rec)
        self.assertTrue(rec.get('teamInfo_was'))

    def test_a_row_with_no_block_says_why(self):
        doc = {'matches': [{'match_key': '2026-12-04|14:00|ys:1|ys:2', 'kickoff_utc': '2026-12-04T12:00:00Z'}]}
        out = self.st.settle_the_club_block(doc, [], None)
        self.assertEqual(out['absent'], 1)
        self.assertIn('insufficient_history', doc['matches'][0]['teamInfo_absent'])

    def test_a_key_with_no_team_ids_says_that(self):
        doc = {'matches': [{'match_key': 'bad-key', 'kickoff_utc': '2026-12-04T12:00:00Z'}]}
        self.st.settle_the_club_block(doc, [], None)
        self.assertIn('no_team_id', doc['matches'][0]['teamInfo_absent'])

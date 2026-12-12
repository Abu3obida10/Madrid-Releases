"""A goals block built from `scorers` has to name the page that states those goals, or it is a value with no witness.

The fallback loop in `goals_block()` wrote `source_urls: []` on every row it built, and
the witness guard in this same file drops a block whose every row is unwitnessed. So the fallback produced rows that
were then thrown away - it looked like coverage and published nothing. The read that states the goals is recorded per
fixture in `data/goals_page_reads.json`, so the block now takes its witness from there. And a fixture with no read keeps
`[]`: absent stays absent.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as F  # noqa: E402

KEY = '2026-12-06|16:00|ys:1799393|ys:101668'
URL = 'https://www.filgoal.com/matches/374230'


def scorers():
    return {'home': [{'minute': 12, 'player': 'أحمد', 'photo': None, 'type': 'goal'}],
            'away': [{'minute': 40, 'player': 'محمد', 'photo': None, 'type': 'goal'}]}


def with_reads(matches):
    """Point the module's cached reads at this test's record."""
    F._GOALS_READS = matches
    return matches


def page(**extra):
    p = {'url': URL, 'read_at_utc': '2026-12-09T23:00:00Z', 'goal_events': 2, 'state': 'read', 'source': 'filgoal'}
    p.update(extra)
    return p


class ScorerRowsNameTheirPage(unittest.TestCase):
    def tearDown(self):
        F._GOALS_READS = None

    def test_rows_built_from_scorers_carry_the_page_that_states_them(self):
        with_reads({KEY: {'pages': [page()]}})
        rows = F.goals_block(None, scorers(), KEY)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r['source_urls'][0] for r in rows}, {URL})

    def test_a_fixture_with_no_read_keeps_an_empty_list(self):
        with_reads({})
        rows = F.goals_block(None, scorers(), KEY)
        self.assertEqual(len(rows), 2)
        self.assertEqual({tuple(r['source_urls']) for r in rows}, {()})

    def test_a_page_that_states_no_goal_does_not_witness_goal_rows(self):
        with_reads({KEY: {'pages': [page(goal_events=0)]}})
        rows = F.goals_block(None, scorers(), KEY)
        self.assertEqual({tuple(r['source_urls']) for r in rows}, {()})

    def test_an_unverified_page_does_not_witness_goal_rows(self):
        with_reads({KEY: {'pages': [page(state='unverified')]}})
        rows = F.goals_block(None, scorers(), KEY)
        self.assertEqual({tuple(r['source_urls']) for r in rows}, {()})

    def test_a_fixture_with_no_parser_does_not_witness_goal_rows(self):
        with_reads({KEY: {'pages': [{'url': URL, 'state': 'no_parser', 'goal_events': None}]}})
        rows = F.goals_block(None, scorers(), KEY)
        self.assertEqual({tuple(r['source_urls']) for r in rows}, {()})

    def test_rows_that_came_from_events_keep_their_own_witness(self):
        with_reads({KEY: {'pages': [page()]}})
        events = [{'type': 'goal', 'minute': 12, 'team': 'home', 'player_ar': 'أحمد',
                   'source_urls': ['https://www.ysscores.com/ar/match/1/x']}]
        rows = F.goals_block(events, scorers(), KEY)
        self.assertEqual(rows[0]['source_urls'], ['https://www.ysscores.com/ar/match/1/x'])

    def test_trabzon_unwitnessed_fallback_cannot_supply_final_score(self):
        with_reads({})
        scorer = {'player': 'محمد ابو فاني', 'minute': 60, 'type': 'goal',
                  'state': 'single_source_filgoal_only', 'photo': 'https://imagecache.365scores.com/image/upload/v32/Athletes/48567'}
        goals = F.goals_block(None, {'away': [scorer]}, KEY)
        self.assertEqual(goals[0]['state'], scorer['state'])
        self.assertEqual(goals[0]['source_urls'], [])
        for state in (scorer['state'], None):  # test both freshly built and legacy carried blocks
            with self.subTest(state=state):
                doc = {'status': 'finished', 'score': None, 'goals': [dict(goals[0], state=state)],
                       'players': {'away': {'stars': []}}, 'goals_witness': {'state': 'none'}}
                row = {'has': {'goals': True}, 'goals_witness': 'none'}
                self.assertTrue(F.withhold_unverified_final_goals(doc, {'status': 'finished'}, row))
                self.assertNotIn('goals', doc)
                self.assertNotIn('goals_witness', doc)
                self.assertFalse(row['has']['goals'])
                self.assertEqual(row['absent']['goals'], doc['absent']['goals'])
                self.assertFalse(F.withhold_unverified_final_goals(doc, {'status': 'finished'}, row))

    def test_scorer_citation_is_preserved_and_beats_fixture_fallback(self):
        with_reads({KEY: {'pages': [page()]}})
        cited = 'https://www.ysscores.com/ar/match/1/x'
        scorer = {'state': 'single_source_ysscores', 'type': 'goal', 'source_urls': [cited]}
        goals = F.goals_block(None, {'home': [scorer]}, KEY)
        self.assertEqual(goals[0]['source_urls'], [cited])
        self.assertEqual(goals[0]['state'], scorer['state'])
        self.assertFalse(F.withhold_unverified_final_goals({'goals': goals}, {'status': 'finished'}))
        uncited = F.goals_block(None, {'home': [dict(scorer, source_urls=[])]}, KEY)
        self.assertEqual(uncited[0]['source_urls'], [])

    def test_verified_score_two_source_goals_and_live_goals_are_unchanged(self):
        unsupported = {'team': 'away', 'state': 'single_source_filgoal_only', 'source_urls': []}
        supported = dict(unsupported, state='two_source_agree')
        for doc, centre in (
            ({'goals': [unsupported]}, {'status': 'live'}),
            ({'goals': [supported]}, {'status': 'finished'}),
            ({'goals': [unsupported]}, {'status': 'finished', 'score_source_state': 'sourced',
                                        'score_home': 0, 'score_away': 1}),
            ({'goals': [unsupported], 'score': {'home': 0, 'away': 1, 'verified_url': URL}},
             {'status': 'finished'}),
        ):
            self.assertFalse(F.withhold_unverified_final_goals(doc, centre))
            self.assertIn('goals', doc)

    def test_the_witness_is_the_page_not_the_fixture_key(self):
        with_reads({KEY: {'pages': [page()]}, 'other|key': {'pages': [page(url='https://example.test/x')]}})
        self.assertEqual(F.goals_page_witness(KEY)['url'], URL)
        self.assertIsNone(F.goals_page_witness('2026-01-01|00:00|ys:0|ys:0'))


if __name__ == '__main__':
    unittest.main()

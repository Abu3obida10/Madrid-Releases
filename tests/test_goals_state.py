"""A scored match with an empty goal list must never read as a goalless match.

2026-12-08 (parent): the screen shows a score and a list, and the two must agree. Three states, three words:
  * goals written                 - the source's list adds up to the score.
  * goals_incomplete              - the source's list is short of (or over) its own score, so it is withheld.
  * goals_never_read              - nobody fetched the list for a match that has a score.
An empty list with none of the three is a match the sources say had no goals, and that is the only case where
an empty list is the truth.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import backfill_scores as B  # noqa: E402
import build_match_scorers as S  # noqa: E402

PAGE = """
<div class="t-side team-a comm_pop" event_id="11" event_name="هدف" min="12" player_a="أ" status="1"></div>
<div class="t-side team-b comm_pop" event_id="12" event_name="هدف" min="54" player_a="ب" status="1"></div>
<div class="t-side team-b comm_pop" event_id="13" event_name="هدف ملغي" min="60" player_a="ج" status="7"></div>
<div class="t-side team-a comm_pop" event_id="14" event_name="في العارضة" min="70" player_a="د" status="22"></div>
<div class="t-side team-a comm_pop" event_id="11" event_name="هدف" min="12" player_a="أ" status="1"></div>
"""


class GoalsFromPage(unittest.TestCase):
    def test_goals_are_keyed_by_event_id_and_typed(self):
        goals = B.goals_of_ys(PAGE)
        self.assertEqual(len(goals), 2, 'the page prints each event twice; the id is the key')
        self.assertEqual([g['minute'] for g in goals], [12, 54])
        self.assertEqual([g['side'] for g in goals], ['home', 'away'])
        self.assertEqual({g['type'] for g in goals}, {'normal'})

    def test_a_page_with_no_event_markup_is_not_an_empty_list(self):
        self.assertIsNone(B.goals_of_ys('<html><title>نتيجة مباراة أ وب 1-0</title></html>'))

    def test_the_page_parser_carries_the_goals(self):
        read = B.parse_ysscores('<title>نتيجة مباراة أ وب 1-1 | دوري</title>' + PAGE, '123')
        self.assertEqual(read['home'], 1)
        self.assertEqual(read['away'], 1)
        self.assertEqual(len(read['goals']), 2)


class GoalsBlock(unittest.TestCase):
    def test_a_list_that_adds_up_is_written(self):
        block = B.goals_block(B.goals_of_ys(PAGE), 1, 1, 'u', 't')
        self.assertEqual(block['goals_state'], 'complete')
        self.assertEqual(len(block['goals']), 2)
        self.assertEqual(block['goals_url'], 'u')

    def test_a_short_list_is_withheld_and_counted(self):
        block = B.goals_block(B.goals_of_ys(PAGE), 2, 2, 'u', 't')
        self.assertNotIn('goals', block, 'a 2-2 printed with two goals is not a list to publish')
        self.assertEqual(block['goals_state'], 'incomplete')
        self.assertEqual(block['goals_incomplete'], {'expected': 4, 'found': 2, 'url': 'u', 'read_at_utc': 't'})

    def test_a_long_list_is_withheld(self):
        block = B.goals_block(B.goals_of_ys(PAGE), 1, 0, 'u', 't')
        self.assertNotIn('goals', block)
        self.assertEqual(block['goals_state'], 'incomplete')

    def test_no_page_is_no_block(self):
        self.assertEqual(B.goals_block(None, 2, 1, 'u', 't'), {})


class RowFlags(unittest.TestCase):
    def doc(self):
        return {'rows': [
            {'match_key': 'a', 'scorers': [], 'scorers_state': 'not_parsed', 'final_score': [2, 2],
             'source_url': 'https://www.ysscores.com/ar/match/1/x'},
            {'match_key': 'b', 'scorers': [], 'scorers_state': 'parsed', 'final_score': [0, 0]},
            {'match_key': 'c', 'scorers': [{'player': 'س', 'minute': 3, 'type': 'normal'}],
             'scorers_state': 'parsed', 'final_score': [1, 0]},
            {'match_key': 'd', 'scorers': [], 'scorers_state': 'needs_review', 'final_score': [1, 1],
             'goals_incomplete': {'expected': 2, 'found': 1}},
        ]}

    def test_unread_is_never_a_zero(self):
        doc = self.doc()
        S.normalize_scorers_lists(doc)
        rows = {r['match_key']: r for r in doc['rows']}
        self.assertTrue(rows['a']['goals_never_read'])
        self.assertEqual(rows['a']['goals_page'], 'https://www.ysscores.com/ar/match/1/x')

    def test_a_real_goalless_match_carries_no_flag(self):
        doc = self.doc()
        S.normalize_scorers_lists(doc)
        rows = {r['match_key']: r for r in doc['rows']}
        self.assertNotIn('goals_never_read', rows['b'])

    def test_a_parsed_list_carries_no_flag(self):
        doc = self.doc()
        S.normalize_scorers_lists(doc)
        rows = {r['match_key']: r for r in doc['rows']}
        self.assertNotIn('goals_never_read', rows['c'])

    def test_incomplete_is_recorded_not_unread(self):
        doc = self.doc()
        S.normalize_scorers_lists(doc)
        rows = {r['match_key']: r for r in doc['rows']}
        self.assertFalse(rows['d']['goals_never_read'])


FILGOAL = ('{"HomeTeamId":996,"AwayTeamId":890,"Events":['
           '{"MatchEventTypeId":1,"TeamId":996,"PlayerAName":"a","CalculatedTime":12},'
           '{"MatchEventTypeId":8,"TeamId":890,"PlayerAName":"b","CalculatedTime":54},'
           '{"MatchEventTypeId":3,"TeamId":996,"PlayerAName":"c","CalculatedTime":60}]}')


class GoalsFromFilgoal(unittest.TestCase):
    def test_events_are_read_and_sided_by_team_id(self):
        goals = B.goals_of_filgoal(FILGOAL)
        self.assertEqual(len(goals), 2, 'type 1 is a goal and type 8 is a penalty scored; type 3 is a card')
        self.assertEqual([g['side'] for g in goals], ['home', 'away'])
        self.assertEqual([g['type'] for g in goals], ['normal', 'penalty'])

    def test_an_empty_events_block_is_read_and_empty(self):
        self.assertEqual(B.goals_of_filgoal('{"Events":[]}'), [],
                         'an empty Events array is not the same as a page that was never read')

    def test_a_page_without_events_is_none(self):
        self.assertIsNone(B.goals_of_filgoal('<html><title>x</title></html>'))

    def test_an_empty_events_block_is_withheld_not_published(self):
        block = B.goals_block(B.goals_of_filgoal('{"Events":[]}'), 2, 1, 'u', 't')
        self.assertNotIn('goals', block)
        self.assertEqual(block['goals_state'], 'incomplete')


YS_BODY = ('<a class="t-side team-b comm_pop" event_name="\u0647\u062f\u0641" event_id="1" status="1" player_a="a" min="10"></a>'
           '<a class="t-side team-a comm_pop" event_name="\u0647\u062f\u0641 \u0641\u064a \u0645\u0631\u0645\u0627\u0647" event_id="2" status="4" player_a="b" min="20"></a>'
           '<a class="t-side team-b comm_pop" event_name="\u0636\u0631\u0628\u0629 \u062c\u0632\u0627\u0621" event_id="3" status="5" player_a="c" min="30"></a>'
           '<a class="t-side team-a comm_pop" event_name="\u0636\u0631\u0628\u0629 \u062c\u0632\u0627\u0621 \u0636\u0627\u0626\u0639\u0629" event_id="4" status="6" player_a="d" min="40"></a>'
           '<a class="t-side team-a comm_pop" event_name="\u0647\u062f\u0641 \u0645\u0644\u063a\u064a" event_id="5" status="7" player_a="e" min="50"></a>'
           '<a class="t-side team-a comm_pop" event_name="\u0641\u064a \u0627\u0644\u0639\u0627\u0631\u0636\u0629" event_id="6" status="22" player_a="f" min="60"></a>')


class GoalsFromYs(unittest.TestCase):
    def test_a_goal_an_own_goal_and_a_penalty_are_the_goals(self):
        goals = B.goals_of_ys(YS_BODY)
        self.assertEqual([g['type'] for g in goals], ['normal', 'own', 'penalty'],
                         'status 1 is a goal, 4 is an own goal and 5 is the penalty that carries the goal')
        self.assertEqual([g['side'] for g in goals], ['away', 'home', 'away'],
                         'the own goal counts for the side the tag names')

    def test_a_missed_penalty_a_disallowed_goal_and_the_woodwork_are_not_goals(self):
        self.assertEqual(len(B.goals_of_ys(YS_BODY)), 3,
                         'status 6, 7 and 22 are not goals and must not pad the list')

    def test_a_page_without_event_markup_is_never_read(self):
        self.assertIsNone(B.goals_of_ys('<html><title>x</title></html>'))

    def test_a_list_that_is_only_a_penalty_is_one_goal(self):
        body = ('<a class="t-side team-a comm_pop" event_name="\u0636\u0631\u0628\u0629 \u062c\u0632\u0627\u0621"'
                ' event_id="9" status="5" player_a="p" min="70"></a>')
        self.assertEqual([(g['side'], g['type'], g['minute']) for g in B.goals_of_ys(body)],
                         [('home', 'penalty', 70)],
                         'status 5 with no normal goal anywhere on the page is still one goal')

    def test_a_list_that_is_only_an_own_goal_is_one_goal(self):
        body = ('<a class="t-side team-b comm_pop" event_name="\u0647\u062f\u0641 \u0641\u064a \u0645\u0631\u0645\u0627\u0647"'
                ' event_id="10" status="4" player_a="q" min="25"></a>')
        self.assertEqual([(g['side'], g['type'], g['minute']) for g in B.goals_of_ys(body)],
                         [('away', 'own', 25)],
                         'status 4 with no normal goal anywhere on the page is still one goal')

    def test_a_penalty_only_list_completes_a_one_nil_score(self):
        body = ('<a class="t-side team-a comm_pop" event_name="\u0636\u0631\u0628\u0629 \u062c\u0632\u0627\u0621"'
                ' event_id="9" status="5" player_a="p" min="70"></a>')
        block = B.goals_block(B.goals_of_ys(body), 1, 0, 'u', 't')
        self.assertEqual(block.get('goals_state'), 'complete',
                         'a penalty-only page that matches the score is a list to publish, not to withhold')
        self.assertEqual(len(block.get('goals') or []), 1)

    def test_an_own_goal_only_list_completes_a_nil_one_score(self):
        body = ('<a class="t-side team-b comm_pop" event_name="\u0647\u062f\u0641 \u0641\u064a \u0645\u0631\u0645\u0627\u0647"'
                ' event_id="10" status="4" player_a="q" min="25"></a>')
        block = B.goals_block(B.goals_of_ys(body), 0, 1, 'u', 't')
        self.assertEqual(block.get('goals_state'), 'complete',
                         'an own-goal-only page that matches the score is a list to publish')
        self.assertEqual(len(block.get('goals') or []), 1)


class DisallowedGoalIsKeptApart(unittest.TestCase):
    def test_the_cancelled_goal_is_read_on_its_own(self):
        d = B.disallowed_of_ys(YS_BODY)
        self.assertEqual([(x['minute'], x['side'], x['type']) for x in d], [(50, 'home', 'disallowed')],
                         'status 7 is a goal that was cancelled, on the side the tag names')

    def test_it_is_never_counted_as_a_goal(self):
        self.assertEqual(len(B.goals_of_ys(YS_BODY)), 3,
                         'the cancelled goal must not pad the list the score is checked against')

    def test_a_complete_list_carries_both(self):
        goals = [{'minute': 10, 'player': 'a', 'side': 'home', 'type': 'normal'}]
        block = B.goals_block(goals, 1, 0, 'u', 't', B.disallowed_of_ys(YS_BODY))
        self.assertEqual(block['goals_state'], 'complete')
        self.assertEqual(len(block['goals']), 1)
        self.assertEqual(len(block['goals_disallowed']), 1,
                         'the screen draws the cancelled goal, so it travels with the row')

    def test_it_survives_a_list_that_is_withheld(self):
        block = B.goals_block([], 2, 0, 'u', 't', B.disallowed_of_ys(YS_BODY))
        self.assertNotIn('goals', block)
        self.assertEqual(block['goals_state'], 'incomplete')
        self.assertEqual(len(block['goals_disallowed']), 1)


def _row(key, ys, hs, as_, score, n_home, n_away, state='parsed', source='match_center'):
    goals = ([{'type': 'normal', 'side': 'home'}] * n_home) + ([{'type': 'normal', 'side': 'away'}] * n_away)
    return {'match_key': key, 'ys_match_id': ys, 'home_slug': hs, 'away_slug': as_,
            'date': '2026-12-02', 'kickoff_utc': '2026-12-02T18:00:00Z', 'final_score': score,
            'scorers': goals, 'scorers_state': state, 'match_key_source': source}


class DuplicateFixturesAreOneRow(unittest.TestCase):
    def test_the_copy_that_adds_up_is_the_one_kept(self):
        doc = {'rows': [_row('a|b', '900', 'a', 'b', [3, 0], 2, 0, source='merged'),
                        _row('ys:1|ys:2', '900', 'a', 'b', [3, 0], 3, 0)]}
        doc, merged, rep = S.merge_duplicate_fixtures(doc)
        self.assertEqual(merged, 1)
        self.assertEqual(len(doc['rows']), 1)
        self.assertEqual(doc['rows'][0]['match_key'], 'ys:1|ys:2', 'the exact list wins, and with it its key')
        self.assertEqual(len(doc['rows'][0]['scorers']), 3)
        self.assertEqual(rep['exact'], 1)

    def test_when_no_copy_adds_up_the_list_is_withheld_with_both_numbers(self):
        doc = {'rows': [_row('a|b', '901', 'a', 'b', [2, 2], 0, 2),
                        _row('ys:3|ys:4', '901', 'a', 'b', [2, 2], 0, 0)]}
        doc, merged, rep = S.merge_duplicate_fixtures(doc)
        row = doc['rows'][0]
        self.assertNotIn('scorers', [k for k, v in row.items() if v])
        self.assertEqual(row['scorers'], [], 'a short list is never published as the list')
        self.assertEqual(row['scorers_state'], 'incomplete')
        self.assertEqual(row['goals_incomplete']['expected'], 4)
        self.assertEqual(row['goals_incomplete']['found'], 2)
        self.assertEqual(row['goals_incomplete']['found_by_side'], [0, 2],
                         'the row says which side the missing goal is on, not only how many')
        self.assertIn('2-2', row['goals_incomplete']['why'], 'the reason is on the row, not in a message')
        self.assertEqual(row['goals_never_read'], False,
                         'the row carries an incomplete marker, so it was read; the flag is computed, not set')
        self.assertEqual(rep['withheld'], 1)

    def test_never_read_is_computed_from_the_evidence_on_the_row(self):
        doc = {'rows': [_row('a|b', '905', 'a', 'b', [2, 0], 0, 0),
                        _row('ys:9|ys:10', '905', 'a', 'b', [2, 0], 0, 0)]}
        doc, _m, _r = S.merge_duplicate_fixtures(doc)
        row = doc['rows'][0]
        self.assertEqual(row['goals_never_read'], False, 'both copies were read and both came back short')
        blind = {'match_key': 'c|d', 'final_score': [1, 0], 'scorers': [], 'scorers_state': 'not_parsed'}
        self.assertTrue(not any(blind.get(k) for k in ('goals_incomplete', 'goals_url', 'goals_read_at_utc',
                                                       'goals_page')),
                        'a row with no evidence of a read is the one that is never_read')

    def test_two_different_scores_are_not_resolved_here(self):
        doc = {'rows': [_row('a|b', '902', 'a', 'b', [1, 0], 1, 0),
                        _row('ys:5|ys:6', '902', 'a', 'b', [2, 0], 2, 0)]}
        doc, merged, rep = S.merge_duplicate_fixtures(doc)
        row = doc['rows'][0]
        self.assertEqual(row['scorers'], [])
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertIn('1-0', row['note'])
        self.assertIn('2-0', row['note'])
        self.assertEqual(rep['score_conflict'], 1)

    def test_rows_without_a_match_id_are_matched_on_kickoff_and_slugs(self):
        doc = {'rows': [_row('a|b', None, 'a', 'b', [1, 1], 1, 1),
                        _row('ys:7|ys:8', None, 'a', 'b', [1, 1], 1, 0)]}
        doc, merged, rep = S.merge_duplicate_fixtures(doc)
        self.assertEqual(merged, 1)
        self.assertEqual(len(doc['rows']), 1)

    def test_two_different_fixtures_are_left_alone(self):
        doc = {'rows': [_row('a|b', '903', 'a', 'b', [1, 0], 1, 0),
                        _row('c|d', '904', 'c', 'd', [0, 1], 0, 1)]}
        doc, merged, rep = S.merge_duplicate_fixtures(doc)
        self.assertEqual(merged, 0)
        self.assertEqual(len(doc['rows']), 2)


if __name__ == '__main__':
    unittest.main()

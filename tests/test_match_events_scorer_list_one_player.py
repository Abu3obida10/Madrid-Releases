"""One player is one row in a match's scorer list, however the page spelled him.

2026-12-10: `match_events.json` (282 rows) rebuilt its `ft_scorers` column from the goal events with an
exact name compare, and one match's goals are read off three pages that spell the same player two ways.
Match `2026-12-04|12:30|ys:101751|ys:178270` published him twice: «محمود عبدالعاطي» with minute 51 off
the ysscores page, and «محمود عبد العاطي» with minute 53 off the filgoal one. Over the whole file the
rebuild made 763 goal groups and 762 once the name is folded, so the defect is one row - small, and the
same split the todo names for «جاكومو/جياكومو».
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def goal(team, minute, name, photo=None, player_id=None):
    row = {'type': 'goal', 'team': team, 'minute': minute, 'player_ar': name,
           'player_photo': photo, 'name_state': None}
    if player_id is not None:
        row['player_id'] = player_id
    return row


class OnePlayerIsOneScorerRow(unittest.TestCase):

    def test_a_space_that_moved_inside_the_name_is_the_same_player(self):
        # 2026-12-12 (parent): one row now needs one id. The three rows below are the same man because they
        # carry his id, and the fold only keeps his first spelling on the row - it no longer decides who he is.
        import build_match_events as E
        evs = [goal('home', 51, 'محمود عبدالعاطي', 'https://imgs.ysscores.com/player/48/1.png', 501),
               goal('home', 52, 'محمود عبد العاطي', player_id=501),
               goal('home', 53, 'محمود عبد العاطي', 'https://semedia.filgoal.com/Photos/Person/Medium/2.png', 501)]
        rows = E.scorer_list(evs)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['minutes'], [51, 52, 53])
        self.assertEqual(rows[0]['team'], 'home')
        # the first row read keeps its name and its photo: the fold decides which rows are one row,
        # never which spelling is right
        self.assertEqual(rows[0]['player_ar'], 'محمود عبدالعاطي')
        self.assertEqual(rows[0]['player_photo'], 'https://imgs.ysscores.com/player/48/1.png')

    def test_the_hamza_forms_of_one_name_are_one_row(self):
        # with one id they are one row; with no id at all they are two, and that is the rule since 2026-12-12
        import build_match_events as E
        rows = E.scorer_list([goal('away', 12, 'إيفان توني', player_id=77),
                              goal('away', 40, 'ايفان توني', player_id=77)])
        self.assertEqual([r['minutes'] for r in rows], [[12, 40]])
        # with no id the key is name + side + match, so the fold still makes them one row - and never one id
        two = E.scorer_list([goal('away', 12, 'إيفان توني'), goal('away', 40, 'ايفان توني')])
        self.assertEqual([r['minutes'] for r in two], [[12, 40]])
        self.assertEqual(two[0]['grouped_by'], 'name_team_match')
        self.assertIsNone(two[0]['player_id'])

    def test_two_players_with_two_names_stay_two_rows(self):
        import build_match_events as E
        rows = E.scorer_list([goal('home', 10, 'محمد صلاح'), goal('home', 20, 'محمد النني')])
        self.assertEqual([(r['player_ar'], r['minutes']) for r in rows],
                         [('محمد صلاح', [10]), ('محمد النني', [20])])

    def test_the_same_name_on_the_two_sides_stays_two_rows(self):
        import build_match_events as E
        rows = E.scorer_list([goal('home', 10, 'محمد علي'), goal('away', 55, 'محمد علي')])
        self.assertEqual([r['team'] for r in rows], ['home', 'away'])

    def test_ambiguous_folded_name_does_not_borrow_a_player_id(self):
        import build_match_events as E
        known = [goal('home', 12, 'أحمد علي', player_id=77),
                 goal('home', 40, 'احمد علي', player_id=78)]
        for ordered in (known, known[::-1]):
            rows = E.scorer_list(ordered + [goal('home', 60, 'احمد علي')])
            self.assertEqual({r['player_id']: r['minutes'] for r in rows},
                             {77: [12], 78: [40], None: [60]})
            self.assertNotIn('linked_by_name', rows[-1])

    def test_only_one_distinct_id_on_the_same_side_still_links(self):
        import build_match_events as E
        rows = E.scorer_list([goal('home', 12, 'أحمد علي', player_id=77),
                              goal('home', 20, 'احمد علي', player_id=77),
                              goal('away', 40, 'احمد علي', player_id=78),
                              goal('home', 60, 'احمد علي')])
        self.assertEqual({r['player_id']: r['minutes'] for r in rows},
                         {77: [12, 20, 60], 78: [40]})
        self.assertEqual(rows[0]['linked_by_name'], 1)

    def test_a_goal_with_no_minute_is_not_a_scorer(self):
        import build_match_events as E
        rows = E.scorer_list([goal('home', None, 'محمد صلاح'), goal('home', 7, 'محمد صلاح')])
        self.assertEqual([r['minutes'] for r in rows], [[7]])

    def test_a_non_goal_event_is_not_a_scorer(self):
        import build_match_events as E
        evs = [goal('home', 30, 'محمد صلاح'), dict(goal('home', 44, 'محمد صلاح'), type='yellow_card')]
        self.assertEqual([r['minutes'] for r in E.scorer_list(evs)], [[30]])


if __name__ == '__main__':
    unittest.main()


class TheBuilderReachesItsOwnNameMap(unittest.TestCase):
    """2026-12-12: `build_row` asked for the map through a name the module never defined -
    `os.path.join(ROOT, 'player_names_ar.json')` - so every run that reached a scorer name died with
    NameError: name 'ROOT' is not defined and match_events.json stood still from 2026-12-11T10:46:50Z. A
    module-level reference is only caught by running the line, which is what this does."""

    def test_the_map_is_reachable_from_the_builder(self):
        import build_match_events as bme
        self.assertFalse(hasattr(bme, 'ROOT'), 'ROOT is not a name this module defines')
        rec, how = bme.names_rule.load().resolve('Mohamed Salah')
        self.assertIsNotNone(rec, how)

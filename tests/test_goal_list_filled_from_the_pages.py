"""The goal list is filled from the pages, and only from the pages.

Owner 2026-12-19 (parent 18:47 Cairo): "املأ الـ48 من أحداث حقيقية من ys/filgoal" / "مفيش هدف بيتولّد من رقم".
Measured that day on the served centre: 48 rows were short, 13 had a source page, 35 had none.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as B


def _row(key='k1', score=(1, 4), counted=(1, 3)):
    return {'match_key': key, 'score': {'home': score[0], 'away': score[1]},
            'scorers': {'home': [{'player': 'دانغو واتارا', 'minute': 4, 'type': 'goal'}],
                        'away': [{'player': 'هارفي بارنز', 'minute': 34, 'type': 'goal'},
                                 {'player': 'جويلاينتون', 'minute': 47, 'type': 'goal'},
                                 {'player': 'لويس هول', 'minute': 70, 'type': 'goal'}]},
            'goals_mismatch': {'score': list(score), 'counting_goals': list(counted),
                               'short_by': [score[0] - counted[0], score[1] - counted[1]]}}


def _sources(goals, key='k1'):
    return {key: {'ys': {'url': 'https://www.ysscores.com/ar/match/1/x', 'goals': goals}}}


def test_a_goal_the_page_prints_is_added_and_names_the_page():
    row = _row()
    src = _sources([{'side': 'away', 'minute': 88, 'type': 'normal', 'player': 'أنتوني غوردون',
                     'event_id': '9'}])
    c = B.fill_the_goal_list_from_the_other_sources([row], src)
    assert c['added'] == 1
    added = row['scorers']['away'][-1]
    assert added['player'] == 'أنتوني غوردون'
    assert added['state'] == 'named_by_ys_page'
    assert added['source_event_id'] == '9'
    assert B.counting_goals_of(row) == {'home': 1, 'away': 4}


def test_the_page_cannot_add_more_than_the_row_is_short():
    row = _row()
    src = _sources([{'side': 'away', 'minute': 80, 'type': 'normal', 'player': 'أ'},
                    {'side': 'away', 'minute': 85, 'type': 'normal', 'player': 'ب'},
                    {'side': 'away', 'minute': 90, 'type': 'normal', 'player': 'ج'}])
    c = B.fill_the_goal_list_from_the_other_sources([row], src)
    assert c['added'] == 1, 'the row is one short, so one goal may be added'
    assert B.counting_goals_of(row) == {'home': 1, 'away': 4}


def test_a_row_with_no_source_page_is_left_alone_and_counted():
    row = _row()
    c = B.fill_the_goal_list_from_the_other_sources([row], {})
    assert c['added'] == 0 and c['no_source_page'] == 1
    assert len(row['scorers']['away']) == 3
    assert row['goals_mismatch']['short_by'] == [0, 1]


def test_a_goal_already_on_the_row_is_not_added_twice():
    row = _row()
    src = _sources([{'side': 'away', 'minute': 47, 'type': 'normal', 'player': 'جويلاينتون'}])
    c = B.fill_the_goal_list_from_the_other_sources([row], src)
    assert c['added'] == 0
    assert len(row['scorers']['away']) == 3


def test_the_count_is_recomputed_from_the_list_that_is_published():
    """A filled goal must clear goals_missing and goals_partial, or the field says "short" about a full list.

    Owner 2026-12-19 (parent 20:42 EET): 4 of the 55 rows carrying a goals_missing value had a list that already
    added up. `goals_partial` and `goals_missing` were written by an earlier pass and never taken back, so the state
    stayed incomplete on a row whose list reached its score.
    """
    row = {'match_key': 'k1', 'status': 'finished', 'score': {'home': 1, 'away': 4},
           'score_home': 1, 'score_away': 4,
           'scorers': {'home': [{'player': 'أ', 'minute': 4, 'type': 'goal'}],
                       'away': [{'player': 'ب', 'minute': 34, 'type': 'goal'},
                                {'player': 'ج', 'minute': 47, 'type': 'goal'},
                                {'player': 'د', 'minute': 70, 'type': 'goal'}]}}
    B.annotate_goals_state([row])
    assert row['goals_missing'] == {'away': 1} and row['goals_state'] == 'incomplete'
    B.mark_the_goal_lists_that_do_not_add_up([row])
    src = _sources([{'side': 'away', 'minute': 88, 'type': 'normal', 'player': 'هـ'}])
    assert B.fill_the_goal_list_from_the_other_sources([row], src)['added'] == 1
    B.annotate_goals_state([row])
    assert row.get('goals_missing') is None, 'the list now adds up, so nothing is missing'
    assert row.get('goals_partial') is None
    assert row['goals_state'] == 'recorded'

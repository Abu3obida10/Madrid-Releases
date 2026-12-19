"""A row in play with a score gets a goals_state too.

Owner 2026-12-19 (parent 20:03 EET): 8 live rows on the served centre carried a score and `goals_state: null` - the
field was written for finished rows only, so a match in play at 1-1 with a one-goal list said nothing, and a reader
could not tell it from a row nobody had counted.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as B


def _live(home=1, away=1, goals=('home',)):
    return {'match_key': 'k', 'status': 'live', 'score_home': home, 'score_away': away,
            'scorers': {'home': [{'player': 'x', 'type': 'goal'}] if 'home' in goals else [],
                        'away': [{'player': 'y', 'type': 'goal'}] if 'away' in goals else []}}


def test_a_live_row_short_of_its_score_says_incomplete():
    row = _live()
    B.annotate_goals_state([row])
    assert row['goals_state'] == 'incomplete'
    assert row.get('goals_missing') == {'away': 1}


def test_a_live_row_whose_list_adds_up_says_recorded():
    row = _live(goals=('home', 'away'))
    B.annotate_goals_state([row])
    assert row['goals_state'] == 'recorded'


def test_a_finished_row_is_unchanged_by_the_live_rule():
    row = _live()
    row['status'] = 'finished'
    B.annotate_goals_state([row])
    assert row['goals_state'] == 'incomplete'


def test_a_live_row_with_no_score_is_left_alone():
    row = {'match_key': 'k', 'status': 'live', 'scorers': {}}
    B.annotate_goals_state([row])
    assert row.get('goals_state') is None, 'a row with no score cannot be counted, and inventing a state is a guess'

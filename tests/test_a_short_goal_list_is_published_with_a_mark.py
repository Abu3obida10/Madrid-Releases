"""A goal list that is there and short is published with its names and a mark, and a missed penalty is not a goal.

Two rules from the owner's goal-list decision, both in the pass that decides what the centre publishes:
  1. a goal that did not count is not a goal - the lists carry `penalty_missed` beside `goal`/`penalty_goal`/`own_goal`,
     and counting it made the list look longer than the score, which withheld the whole list;
  2. a list that is there and shorter than the score is published with what it has plus `goals_partial` and the count
     missing, instead of being withheld - 130 finished rows in the served centre published a score with no scorer.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_center as B  # noqa: E402


def _row(home, away, scorers_home, scorers_away, status='finished'):
    return {
        'match_key': 'k', 'status': status, 'score_home': home, 'score_away': away,
        'scorers': {'home': scorers_home, 'away': scorers_away},
    }


def test_a_missed_penalty_is_not_counted_as_a_goal():
    got = B.scoring_entries([{'player': 'a', 'type': 'goal'}, {'player': 'b', 'type': 'penalty_missed'},
                             {'player': 'c', 'type': 'own_goal'}, {'player': 'd'}])
    assert [e['player'] for e in got] == ['a', 'c', 'd'], 'only the miss is dropped; a missing type is not a miss'


def test_a_short_list_is_published_with_a_mark_instead_of_being_withheld():
    rows = [_row(2, 0, [{'player': 'a', 'type': 'goal'}], [])]
    B.annotate_goals_state(rows, page_keys=None)
    rec = rows[0]
    assert rec.get('goals_partial') is True, 'the list is published'
    assert rec['goals_missing'] == {'home': 1}, rec.get('goals_missing')
    assert [g['player'] for g in rec['scorers']['home']] == ['a'], 'the name the file has is kept'
    assert rec['goals_state'] == 'incomplete'
    assert rec['goals_withheld']['reason'] == 'goals_partial'


def test_a_list_that_matches_the_score_is_not_marked_partial():
    rows = [_row(1, 0, [{'player': 'a', 'type': 'goal'}], [])]
    B.annotate_goals_state(rows, page_keys=None)
    assert not rows[0].get('goals_partial')
    assert rows[0]['goals_state'] == 'recorded'


def test_a_missed_penalty_does_not_make_a_matching_list_look_too_long():
    """The list holds one goal and one miss under a 1-0: it used to be withheld as `goals_exceed_the_score`."""
    rows = [_row(1, 0, [{'player': 'a', 'type': 'goal'}, {'player': 'b', 'type': 'penalty_missed'}], [])]
    B.annotate_goals_state(rows, page_keys=None)
    rec = rows[0]
    assert not rec.get('goals_withheld') or rec['goals_withheld'].get('reason') != 'goals_exceed_the_score'
    assert rec['goals_state'] == 'recorded'
    assert [g['player'] for g in rec['scorers']['home']] == ['a'], 'the miss is not published as a goal'

"""A score correction runs after apply_scorers, so the short-list mark has to be measured again on the corrected score.

Aalesund shipped 1-4 with a complete 1-4 list and still said goals_incomplete expected 2, found 1: the mark had been
written against the 2-4 the correction replaced. A list that is really short keeps its mark.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import build_match_center as C  # noqa: E402
from test_score_read_guard import row  # noqa: E402


def corr(h, a, sh, sa):
    return {'match_key': 'k', 'home': h, 'away': a, 'source': 'ysscores',
            'source_url': 'https://www.ysscores.com/ar/match/1/x', 'read_at_utc': '2026-12-08T09:00:00Z',
            'superseded': {'home': sh, 'away': sa}}


def names(n):
    return [{'player': 'p%d' % i} for i in range(n)]


class Remeasure(unittest.TestCase):
    def test_a_mark_written_against_the_old_score_goes_when_the_list_is_complete(self):
        rec = row(home=2, away=4, scorers={'home': names(1), 'away': names(4)},
                  absent={'goals_incomplete.home': {'expected': 2, 'found': 1}})
        C.apply_score_corrections(rec, corr(1, 4, 2, 4))
        self.assertNotIn('absent', rec)
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'recorded')

    def test_a_list_that_is_really_short_keeps_its_mark_with_the_new_numbers(self):
        rec = row(home=2, away=4, scorers={'home': names(1), 'away': names(3)},
                  absent={'goals_incomplete.away': {'expected': 4, 'found': 3}})
        C.apply_score_corrections(rec, corr(1, 4, 2, 4))
        self.assertEqual(rec['absent']['goals_incomplete.away'], {'expected': 4, 'found': 3})
        self.assertNotIn('goals_incomplete.home', rec['absent'])

    def test_other_absent_entries_are_left_alone(self):
        rec = row(home=2, away=4, scorers={'home': names(1), 'away': names(4)},
                  absent={'goals_incomplete.home': {'expected': 2, 'found': 1}, 'referee': 'no source'})
        C.apply_score_corrections(rec, corr(1, 4, 2, 4))
        self.assertEqual(rec['absent'], {'referee': 'no source'})


if __name__ == '__main__':
    unittest.main()

"""A scorer name is corrected by the athlete id, and an unmatched case is never guessed.

Owner 2026-12-19 (parent 13:58 EET): name_corrections.json is keyed by the Arabic text it replaces, so it cannot
see a row whose Arabic name is a correct name of a different player. Of 208 entries, none caught the fourteen cases
measured that day. The five rows with no id are matched on the folded Latin full name plus the competition, and the
match must return exactly one row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import scorer_name_corrections as snc  # noqa: E402


def _c(pid=None, latin='', comp='الدوري الإنجليزي'):
    return {'player_id': pid, 'player_latin': latin, 'competition': comp, 'was_ar': 'x'}


class TheIdDecides(unittest.TestCase):
    def test_one_row_with_the_id_is_applied(self):
        cands = [{'player_id': '125595', 'player_latin': 'Mario Garcia', 'competition': 'الدوري البولندي الممتاز'}]
        hit, verdict = snc.find(_c(pid='125595'), cands)
        self.assertEqual(verdict, 'applied')
        self.assertEqual(hit['player_id'], '125595')

    def test_no_row_is_named_not_guessed(self):
        hit, verdict = snc.find(_c(pid='999'), [{'player_id': '1'}])
        self.assertIsNone(hit)
        self.assertEqual(verdict, 'unmatched:no_row')


class TheLatinNameNeedsOneRow(unittest.TestCase):
    def test_one_row_by_latin_and_competition_is_applied(self):
        cands = [{'player_id': None, 'player_latin': 'Jean Philippe Mateta', 'competition': 'الدوري الإنجليزي'}]
        hit, verdict = snc.find(_c(latin='Jean-Philippe Mateta'), cands)
        self.assertEqual(verdict, 'applied')

    def test_two_rows_with_the_same_latin_name_are_ambiguous_not_first(self):
        cands = [{'player_id': None, 'player_latin': 'Igor Thiago', 'competition': 'الدوري الإنجليزي'},
                 {'player_id': None, 'player_latin': 'Igor Thiago', 'competition': 'الدوري الإنجليزي'}]
        hit, verdict = snc.find(_c(latin='Igor Thiago'), cands)
        self.assertIsNone(hit)
        self.assertEqual(verdict, 'unmatched:ambiguous')

    def test_a_different_competition_does_not_match(self):
        cands = [{'player_id': None, 'player_latin': 'Igor Thiago', 'competition': 'دوري آخر'}]
        hit, verdict = snc.find(_c(latin='Igor Thiago'), cands)
        self.assertIsNone(hit)
        self.assertEqual(verdict, 'unmatched:no_row')


class AllThreeVerdictsAreCounted(unittest.TestCase):
    def test_the_report_counts_every_verdict(self):
        cands = [{'player_id': '1', 'player_latin': 'A', 'competition': 'c'}]
        report = snc.apply([_c(pid='1'), _c(pid='2')], cands, lambda hit, corr: None)
        self.assertEqual(report['applied'], 1)
        self.assertEqual(report['unmatched:no_row'], 1)
        self.assertEqual(report['unmatched:ambiguous'], 0)
        self.assertEqual(len(report['rows']), 2)


if __name__ == '__main__':
    unittest.main()

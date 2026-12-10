"""One league, one name, even when the standings file never classified the second spelling.

Pipeline parent 2026-12-11: the served centre carried «دوري روشن السعودي» on 39 rows (24 with a channel) and
«الدوري السعودي» on 9 rows (none). One competition, two names, and the second name is not a competition anything is
read under - so those nine rows could not inherit the channel the league is read under.

`competition_standings.json` owns the display name, and it has no row for «الدوري السعودي» at all: only the label it
already knows («دوري روشن السعودي») is there. `data/competition_alias_table.json` has resolved the mapping by an
exact entry the whole time. The standings file keeps the last word on every label it carries; the alias table answers
for the labels it never classified, and only for a string it shows.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402


class TestTheSecondSpellingFolds(unittest.TestCase):
    def test_the_alias_table_supplies_the_name_the_standings_file_never_classified(self):
        one = B.one_name_for_the_screen()
        self.assertEqual(one.get('الدوري السعودي'), 'دوري روشن السعودي')

    def test_a_hidden_string_is_not_folded_onto_a_shown_one(self):
        # the table hides «الدوري الهولندي» on purpose (maps_to null); nothing may walk it onto the screen
        one = B.one_name_for_the_screen()
        self.assertNotIn('الدوري الهولندي', one)

    def test_two_spellings_never_trade_places(self):
        # «الدوري المصري» maps to «دوري ORA» in the table, and the record has already re-labelled «دوري ORA» back to
        # «الدوري المصري»: walking that chain would rename fifty rows the wrong way round, so the chain is not walked
        one = B.one_name_for_the_screen()
        self.assertNotIn('الدوري المصري', one)

    def test_the_standings_file_keeps_the_last_word_on_a_label_it_carries(self):
        # «دوري ORA» is classified in competition_standings.json, so the alias table may not replace that verdict
        one = B.one_name_for_the_screen()
        self.assertEqual(one.get('دوري ORA'), 'الدوري المصري')

    def test_a_row_carries_the_one_name_and_the_name_it_came_from(self):
        rec = {'match_key': '2027-01-07|13:35|ys:1|ys:2', 'competition_ar': 'الدوري السعودي'}
        B.apply_one_competition_name([rec], B.one_name_for_the_screen())
        self.assertEqual(rec['competition_ar'], 'دوري روشن السعودي')
        self.assertEqual(rec.get('competition_ar_renamed_from'), 'الدوري السعودي')
        # the spelling it arrived under stays on the row: a rename that erases its own evidence is the defect
        self.assertIn('الدوري السعودي', str(rec.get('competition_note') or ''))


if __name__ == '__main__':
    unittest.main()

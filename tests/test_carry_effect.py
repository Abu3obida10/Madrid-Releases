#!/usr/bin/env python3
"""What a carry did, counted per row instead of per cell in the whole file.

2026-12-10, run 208: `non-null values: 8451 -> 8451 (+0)` next to `carry: by source id 285`. Every row was found
and the file's non-null total did not move, so the printout could not say whether the carry was working or inert.
The two are opposites: filling a field the fresh row left empty is the patch earning its place, and writing back a
value the fresh row had already computed is the patch doing nothing. The third case is the one to be afraid of - the
carry replacing a value this build just read from the source with an older one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import build_match_table as B  # noqa: E402


class CarryEffect(unittest.TestCase):
    def test_filling_an_empty_field_counts_as_filled(self):
        filled, overwrote, same = B.carry_effect({'ys_team_id': None, 'crest': None},
                                                 {'ys_team_id': '42', 'crest': 'c.png'},
                                                 ('ys_team_id', 'crest'))
        self.assertEqual((filled, overwrote, same), (2, 0, 0))

    def test_writing_back_the_same_value_is_not_a_fill(self):
        """Run 208's case: every row found, every value identical, the file total flat."""
        filled, overwrote, same = B.carry_effect({'ys_team_id': '42'}, {'ys_team_id': '42'}, ('ys_team_id',))
        self.assertEqual((filled, overwrote, same), (0, 0, 1))

    def test_replacing_a_computed_value_is_counted_apart(self):
        filled, overwrote, same = B.carry_effect({'ys_team_id': '42'}, {'ys_team_id': '99'}, ('ys_team_id',))
        self.assertEqual((filled, overwrote, same), (0, 1, 0))

    def test_a_field_the_carry_did_not_touch_is_neither(self):
        filled, overwrote, same = B.carry_effect({'crest': 'a'}, {'crest': None}, ('crest',))
        self.assertEqual((filled, overwrote, same), (0, 0, 0))

    def test_the_three_outcomes_are_counted_side_by_side_on_one_row(self):
        filled, overwrote, same = B.carry_effect(
            {'ys_team_id': None, 'crest': 'old', 'home_points': 3},
            {'ys_team_id': '7', 'crest': 'new', 'home_points': 3},
            ('ys_team_id', 'crest', 'home_points'))
        self.assertEqual((filled, overwrote, same), (1, 1, 1))

    def test_only_the_declared_fields_are_looked_at(self):
        filled, overwrote, same = B.carry_effect({'rank': 1}, {'rank': 2}, ('ys_team_id',))
        self.assertEqual((filled, overwrote, same), (0, 0, 0))

    def test_the_real_carry_fields_are_the_ones_counted(self):
        """The counter has to read the same tuple the carry writes, or it measures a different carry."""
        row = {'ys_team_id': None}
        prev = {'ys_team_id': '42', 'crest': 'c.png'}
        filled, overwrote, same = B.carry_effect(dict(row), {**row, **{'ys_team_id': '42'}}, B.CARRY_FIELDS)
        self.assertEqual(filled, 1)
        self.assertIn('ys_team_id', B.CARRY_FIELDS)
        self.assertIn('crest', B.CARRY_FIELDS)


if __name__ == '__main__':
    unittest.main()

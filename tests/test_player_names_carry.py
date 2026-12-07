"""The player_names_ar builder must not drop entries it cannot re-derive.

Since 2026-12-07 the published file also carries names sourced from the lineups lane (two 365 game calls per
fixture, joined on athlete id). The builder reads match_center and the scorer file only, so on its own it would
write a smaller file, the shrink guard would refuse, and the hourly job would fail - which also stops the
competition-tables step behind it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

import build_player_names_ar as b


class CarryForwardTest(unittest.TestCase):

    def test_carries_a_name_the_build_cannot_rederive(self):
        names = {'Lamine Yamal': {'ar': 'لامين يامال'}}
        prev = {
            'Lamine Yamal': {'ar': 'لامين يامال'},
            'Zion Suzuki': {'ar': 'زيون سوزوكي', 'athlete_id': '407632'},
        }
        out, carried = b.carry_forward(names, prev)
        self.assertIn('Zion Suzuki', out)
        self.assertEqual(carried, 1)
        self.assertEqual(out['Lamine Yamal']['ar'], 'لامين يامال')

    def test_a_freshly_resolved_name_wins_over_the_published_one(self):
        names = {'A Player': {'ar': 'جديد'}}
        prev = {'A Player': {'ar': 'قديم'}}
        out, carried = b.carry_forward(names, prev)
        self.assertEqual(out['A Player']['ar'], 'جديد')
        self.assertEqual(carried, 0)

    def test_entries_without_an_arabic_value_are_not_carried(self):
        out, carried = b.carry_forward({}, {'X': {'ar': ''}, 'Y': None, 'Z': {'ar': 'زيد'}})
        self.assertEqual(set(out), {'Z'})
        self.assertEqual(carried, 1)

    def test_carrying_never_shrinks_the_file(self):
        prev = {'p%d' % i: {'ar': 'اسم'} for i in range(50)}
        out, _ = b.carry_forward({}, prev)
        self.assertGreaterEqual(len(out), len(prev))

    def test_the_guard_is_still_armed(self):
        """A build that genuinely loses a name must still refuse, not write a smaller file."""
        with open(b.__file__, encoding='utf-8') as f:
            src = f.read()
        self.assertIn('REFUSING to write', src)
        self.assertIn('len(names) < before', src)


class FreshDropWarningTest(unittest.TestCase):
    """Carrying keeps the total up, so the total guard cannot see a source going quiet. This one can."""

    def test_a_drop_inside_the_tolerance_is_quiet(self):
        self.assertIsNone(b.fresh_drop_warning(253, 258, 1021))
        self.assertIsNone(b.fresh_drop_warning(258, 258, 1021))
        self.assertIsNone(b.fresh_drop_warning(300, 258, 1021))

    def test_a_material_drop_warns_and_names_both_numbers(self):
        w = b.fresh_drop_warning(200, 258, 1021)
        self.assertIsNotNone(w)
        self.assertIn('200', w)
        self.assertIn('258', w)
        self.assertIn('1021', w)

    def test_no_previous_count_means_no_warning(self):
        self.assertIsNone(b.fresh_drop_warning(10, None, 0))

    def test_the_counts_record_fresh_carried_and_total(self):
        with open(b.__file__, encoding='utf-8') as f:
            src = f.read()
        for key in ("'resolved_fresh': fresh", "'carried_from_previous': carried",
                    "'resolved': len(names)"):
            self.assertIn(key, src)


if __name__ == '__main__':
    unittest.main()

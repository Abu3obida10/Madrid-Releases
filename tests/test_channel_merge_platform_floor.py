"""The platform floor is the file this run replaces, measured, never a number in code.

2026-12-10: channel_merge refused every cycle for five hours because a frozen floor of 216 sat above what the
published file yields (201 under platform_counts). The step failed before its commit, so nothing published, and
the served file kept moving only because two other readers rewrite it. The count is measured now; the per-row
check (platform_losses) stays the one that decides.
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('cm', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)


def rows_with(value, null):
    """One match row whose broadcasts carry `value` platforms and `null` empty ones.

    2026-12-16 (parent 22:53 EET): the guard counts channels, not entries, so the fixture names a different channel on
    each broadcast - one channel repeated is one value, which is the point of the change.
    """
    return [{'match_key': 'k', 'broadcasts':
             [{'platform': 'beIN', 'channel_id': 'ch%d' % i} for i in range(value)] + [{'platform': None}] * null}]


class TheFloorIsMeasured(unittest.TestCase):
    def test_no_frozen_floor_survives_in_the_module(self):
        self.assertFalse(hasattr(cm, 'PLATFORM_VALUE_FLOOR'),
                         'a value count frozen in the code is compared against history, not against the file '
                         'this run replaces, and it goes stale the moment the file shrinks')

    def test_the_count_alone_never_refuses(self):
        # 306 entries, 201 with a platform, 105 without: the arithmetic closes, so there is nothing to refuse.
        self.assertIsNone(cm.platform_refusal(306, 201, 105))

    def test_the_floor_is_the_value_count_of_the_file_this_run_replaces(self):
        self.assertEqual(cm.platform_floor(rows_with(201, 105)), 201)
        self.assertEqual(cm.platform_floor(rows_with(3, 0)), 3)

    def test_holding_the_previous_count_is_published(self):
        floor = cm.platform_floor(rows_with(201, 105))
        self.assertIsNone(cm.platform_refusal(306, 201, 105, floor))

    def test_growing_past_the_previous_count_is_published(self):
        floor = cm.platform_floor(rows_with(201, 105))
        self.assertIsNone(cm.platform_refusal(312, 207, 105, floor))

    def test_falling_below_the_previous_count_is_refused_with_both_numbers(self):
        floor = cm.platform_floor(rows_with(201, 105))
        line = cm.platform_refusal(306, 200, 106, floor)
        self.assertIsNotNone(line)
        self.assertIn('200', line)
        self.assertIn('201', line)

    def test_the_arithmetic_is_still_asserted(self):
        line = cm.platform_refusal(306, 201, 104, 0)
        self.assertIsNotNone(line)
        self.assertIn('arithmetic', line)

    def test_the_floor_does_not_count_a_terrestrial_row(self):
        # a terrestrial channel sits on no platform by definition, so its row can never contribute a value to a
        # floor and must not be able to hold one above what the file can carry (parent 2026-12-11)
        rows = rows_with(201, 3) + [{'match_key': 'k2', 'broadcasts': [
            {'platform': 'beIN', 'channel': 'الوطنية (بث أرضي)', 'channel_kind': 'terrestrial'}]}]
        self.assertEqual(cm.platform_floor(rows), 201)

    def test_the_run_is_counted_on_the_floor_s_own_basis(self):
        # the two sides of the comparison are made the same way: a value on a terrestrial row is not a value
        rows = [{'match_key': 'k', 'broadcasts': [{'platform': 'beIN', 'channel_kind': 'terrestrial'}]}]
        self.assertEqual(cm.platform_value(rows), 0)
        line = cm.platform_refusal(1, 1, 0, 1, cm.platform_value(rows))
        self.assertIsNotNone(line, 'a terrestrial value satisfied a floor it does not count toward')

    def test_a_real_drop_in_a_row_is_still_blocking(self):
        # the per-row check is untouched: a platform that was filled and would go empty still refuses the write
        prev_platform = {cm.row_key('k', {'channel': 'beIN 1', 'channel_id': 'beinsports1'}): 'beIN'}
        rows = [{'match_key': 'k', 'broadcasts': [
            {'channel': 'beIN 1', 'channel_id': 'beinsports1', 'platform': None, 'channel_kind': 'channel'}]}]
        recorded, blocking = cm.platform_losses(prev_platform, rows)
        self.assertEqual(len(recorded) + len(blocking), 1)


if __name__ == '__main__':
    unittest.main()

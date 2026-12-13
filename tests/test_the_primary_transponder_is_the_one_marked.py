#!/usr/bin/env python3
"""The transponder a card carries is the one the registry calls primary, not the first recorded one.

2026-12-13 (parent): `load_freq_index` kept only the lines whose status is exactly `recorded` and dropped the
ones whose status is `confirmed`. On ON Sport the card carried 12015 V (`recorded`, one source) while the
registry's primary line is 11977 V (`confirmed`, two sources) - the number a reader sets a receiver to.

Measured on channels_frequencies.json before the change: of the 68 channels with a resolvable primary line,
19 had it dropped from the card entirely and 26 had a `recorded` line ahead of it. 23 were right.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center',
                                               os.path.join(ROOT, 'scripts', 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


def line(freq, status='recorded', primary=False):
    return {'satellite': 'Nilesat 201', 'position': '7.0W', 'frequency': freq, 'polarity': 'V',
            'symbol_rate': 27500, 'fec': '5/6', 'status': status, 'primary_line': primary}


class ThePrimaryLineIsTheOneMarked(unittest.TestCase):
    def test_the_marked_line_wins_even_when_a_recorded_line_comes_first(self):
        sats = [B._freq_line(line(12015, 'recorded')), B._freq_line(line(11977, 'confirmed', True))]
        sats.sort(key=lambda l: (0 if l.get('primary_line') else 1, B.FREQ_ORDER.get(l.get('status'), 4)))
        primary = B._frequency_primary(sats)
        self.assertEqual(primary['frequency_mhz'], 11977)
        self.assertEqual(sats[0]['frequency_mhz'], 11977, 'the primary line is also first')

    def test_a_single_confirmed_line_is_the_primary_when_none_is_marked(self):
        sats = [B._freq_line(line(11470.9, 'confirmed'))]
        self.assertEqual(B._frequency_primary(sats)['frequency_mhz'], 11470.9)

    def test_two_confirmed_lines_and_no_mark_is_not_a_choice_to_make(self):
        sats = [B._freq_line(line(11470.9, 'confirmed')), B._freq_line(line(11805, 'confirmed'))]
        self.assertIsNone(B._frequency_primary(sats))

    def test_only_recorded_lines_give_no_primary_at_all(self):
        sats = [B._freq_line(line(12015, 'recorded'))]
        self.assertIsNone(B._frequency_primary(sats))

    def test_a_line_the_registry_holds_open_never_reaches_the_card(self):
        self.assertIn('contradicted_by_listing', B.FREQ_HELD_OPEN)
        self.assertIn('unverified', B.FREQ_HELD_OPEN)
        self.assertNotIn('confirmed', B.FREQ_HELD_OPEN)

    def test_the_card_line_carries_its_own_status_and_the_mark(self):
        l = B._freq_line(line(11977, 'confirmed', True))
        self.assertEqual(l['status'], 'confirmed')
        self.assertTrue(l['primary_line'])
        self.assertEqual(l['frequency_mhz'], 11977)


if __name__ == '__main__':
    unittest.main()

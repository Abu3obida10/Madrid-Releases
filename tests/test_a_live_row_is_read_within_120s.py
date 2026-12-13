#!/usr/bin/env python3
"""The 120 s gate guard names the row that is older than the gate and counts the ones it cannot judge."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    'guard_120', os.path.join(HERE, '..', 'scripts', 'check_a_live_row_is_read_within_120s.py'))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)


def _t(**rows):
    return {'matches': rows}


class TheGate(unittest.TestCase):

    def test_a_row_past_the_gate_is_named(self):
        err = g.check(_t(k1={'status': 'LIVE', 'score_read_age_s': 145}))
        self.assertIn('k1 145s', err)

    def test_a_row_inside_the_gate_passes(self):
        self.assertIsNone(g.check(_t(k1={'status': 'LIVE', 'score_read_age_s': 105})))

    def test_the_boundary_itself_passes(self):
        self.assertIsNone(g.check(_t(k1={'status': 'LIVE', 'score_read_age_s': 120})))

    def test_ht_counts_as_live(self):
        self.assertIn('k1', g.check(_t(k1={'status': 'HT', 'score_read_age_s': 200})))

    def test_a_finished_row_is_not_measured(self):
        self.assertIsNone(g.check(_t(k1={'status': 'FT', 'score_read_age_s': 9000})))

    def test_a_row_with_no_age_is_counted_not_failed(self):
        self.assertIsNone(g.check(_t(k1={'status': 'LIVE'})))


if __name__ == '__main__':
    unittest.main()

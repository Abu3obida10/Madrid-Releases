"""What the screen may show as the referee depends on where the match is, and the row says why it shows nothing.

Owner 2026-12-13 (parent): "stale is not a defect in itself, it is a defect in its timing against the match." A
referee is announced 24-48 hours before kickoff; a match five days out has no name because none was announced, not
because the lane failed. A match that has finished keeps the name a later read witnessed. The venue is announced a
week ahead and stays true, so it is gated only on a carried value or no read time at all.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as bmc  # noqa: E402

KICK = '2026-12-15T18:00:00Z'


def row(**kw):
    r = {'match_key': 'k', 'kickoff_utc': KICK, 'status': 'not_started',
         'referee_ar': 'أحمد علي', 'referee_ar_provenance': {'read_at_utc': '2026-12-15T06:00:00Z'},
         'stadium_ar': 'ملعب', 'stadium_ar_provenance': {'read_at_utc': '2026-12-10T06:00:00Z'}}
    r.update(kw)
    return r


class GateTest(unittest.TestCase):
    def gate(self, *rows):
        doc = {'matches': list(rows)}
        bmc.gate_referee_and_venue_by_state(doc)
        return doc['matches']

    def test_an_upcoming_match_keeps_a_name_read_inside_the_window(self):
        r = self.gate(row())[0]
        self.assertEqual(r['referee_ar'], 'أحمد علي')
        self.assertNotIn('referee_state', r)

    def test_an_upcoming_match_withholds_a_name_read_too_early(self):
        r = self.gate(row(referee_ar_provenance={'read_at_utc': '2026-12-10T06:00:00Z'}))[0]
        self.assertIsNone(r['referee_ar'])
        self.assertEqual(r['referee_state'], 'sources_not_announced')
        self.assertEqual(r['referee_ar_withheld'], 'أحمد علي', 'the value we read stays on the row')

    def test_an_upcoming_match_withholds_an_unwitnessed_name(self):
        r = self.gate(row(referee_ar_unwitnessed=True))[0]
        self.assertIsNone(r['referee_ar'])
        self.assertEqual(r['referee_state'], 'unwitnessed')

    def test_a_finished_match_keeps_a_name_read_after_it(self):
        r = self.gate(row(status='finished', kickoff_utc='2026-12-01T18:00:00Z',
                          referee_ar_provenance={'read_at_utc': '2026-12-09T06:00:00Z'}))[0]
        self.assertEqual(r['referee_ar'], 'أحمد علي', 'a read after the match witnesses who took charge')
        self.assertNotIn('referee_state', r)

    def test_a_finished_match_withholds_a_name_with_no_read_time(self):
        r = self.gate(row(status='finished', referee_ar_provenance={}))[0]
        self.assertIsNone(r['referee_ar'])
        self.assertEqual(r['referee_state'], 'no_read_time')

    def test_the_venue_is_not_gated_on_the_reading_rule(self):
        r = self.gate(row())[0]
        self.assertEqual(r['stadium_ar'], 'ملعب', 'a stadium read a week ahead is still the stadium')

    def test_the_venue_is_withheld_when_carried_or_undated(self):
        a = self.gate(row(stadium_ar_provenance={'read_at_utc': None}))[0]
        b = self.gate(row(stadium_ar_provenance={'read_at_utc': '2026-12-10T06:00:00Z', 'carried': True}))[0]
        self.assertIsNone(a['stadium_ar'])
        self.assertEqual(a['stadium_state'], 'no_read_time')
        self.assertIsNone(b['stadium_ar'])
        self.assertEqual(b['stadium_state'], 'carried')

    def test_nothing_else_on_the_row_moves(self):
        r = self.gate(row(referee_ar_provenance={'read_at_utc': '2026-12-10T06:00:00Z'}))[0]
        self.assertEqual(r['kickoff_utc'], KICK)
        self.assertEqual(r['match_key'], 'k')
        self.assertEqual(r['stadium_ar_provenance']['read_at_utc'], '2026-12-10T06:00:00Z')


if __name__ == '__main__':
    unittest.main()

"""Owner 2026-12-07 (parent 22:41): Spain U17 x Argentina U17 ended 4-3 on penalties, the centre published 2-2 with
`shootout` absent and a status_note of "120'". The kicks are the result's other half: 2-2 alone says the match was
drawn, and the minute the kicks began says the match was still going. The mirror carries a shootout only when it names
the source that published it, so the centre carries exactly that value, with its source and its phase."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

KEY = '2026-12-07|16:00|ys:6585|ys:78789'


def centre_row():
    return {'match_key': KEY, 'date': '2026-12-07', 'kickoff_utc': '2026-12-07T16:00:00Z',
            'home_ar': 'إسبانيا', 'away_ar': 'الأرجنتين', 'status': 'finished',
            'score_home': 2, 'score_away': 2, 'minute': None, 'status_note': "120'",
            'state': 'appended_by_mirror'}


def live_row(**kw):
    row = {'match_key': KEY, 'status': 'finished', 'minute': "120'", 'score_home': 2, 'score_away': 2,
           'score': {'home': 2, 'away': 2, 'source': 'live-lane/365scores'},
           'read_at_utc': '2026-12-07T20:42:34Z',
           'shootout': {'home': 4, 'away': 3, 'source': 'livescore_trp'}}
    row.update(kw)
    return row


class AShootoutReachesTheCentre(unittest.TestCase):
    def test_the_kicks_are_published_with_their_source_and_phase(self):
        rec = centre_row()
        B.apply_live(rec, live_row(), {'status': 'FT', 'status_text': 'After Penalties'})
        self.assertEqual(rec['shootout'], {'home': 4, 'away': 3, 'source': 'livescore_trp', 'phase': 'pens'})

    def test_the_note_says_how_it_ended_instead_of_the_minute_the_kicks_began(self):
        rec = centre_row()
        B.apply_live(rec, live_row(), {'status': 'FT', 'status_text': 'After Penalties'})
        self.assertNotEqual(rec['status_note'], "120'")
        self.assertIn('بركلات الترجيح', rec['status_note'])
        self.assertIn('4-3', rec['status_note'])

    def test_a_level_shootout_does_not_claim_a_winner(self):
        rec = centre_row()
        B.apply_live(rec, live_row(shootout={'home': 3, 'away': 3, 'source': 'livescore_trp'}),
                     {'status': 'FT', 'status_text': 'After Penalties'})
        self.assertEqual(rec['shootout']['home'], 3)
        self.assertNotIn('بركلات الترجيح', str(rec.get('status_note')))

    def test_a_shootout_with_no_source_is_not_published(self):
        rec = centre_row()
        lv = live_row()
        lv.pop('shootout')
        B.apply_live(rec, lv, {'status': 'FT', 'status_text': 'After Penalties'})
        self.assertNotIn('shootout', rec)

    def test_a_refusal_rides_along_so_a_reader_sees_the_kicks_were_seen(self):
        rec = centre_row()
        lv = live_row(shootout_refused='refused a shootout from the lane: shootout names no source.')
        lv.pop('shootout')
        B.apply_live(rec, lv, {'status': 'FT', 'status_text': 'After Penalties'})
        self.assertIn('names no source', rec['shootout_refused'])
        self.assertNotIn('shootout', rec)


if __name__ == '__main__':
    unittest.main()

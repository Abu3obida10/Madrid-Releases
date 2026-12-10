"""Eleven rows whose record agreed with itself and sat exactly eight hours behind the row, and the row was right.

The family was measured, not guessed: every row in it that was read against a second source had the row right and the
record wrong, and eight hours is also the December offset of America/Los_Angeles, which is the shape of a Los Angeles
wall clock written down as UTC with the display clock drawn from the same wrong value. That mechanism is a comment in
the builder, not a claim in the file. What the rule acts on is the family as measured.

A rule like this is exactly the kind of thing that starts correcting rows nobody read, so it is held to four refusals
here, and one row is named as held: the CAF fixture with no second source stays at the value its record carries.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402

RIYADH = 'Asia/Riyadh'


def read(value, raw, zone=RIYADH):
    return {'kind': 'listing_read', 'url': 'https://example.invalid/listing',
            'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value, 'raw_clock': raw, 'source_display_zone': zone}


def row(kickoff, sources, key='k'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'kickoff_sources': sources}


class TheRiyadhEightHours(unittest.TestCase):

    def test_the_family_is_recorded_beside_the_read_and_the_value_is_left_alone(self):
        # 02:00 م Riyadh is 11:00Z, the row publishes 19:00Z, eight hours apart and the record agrees with itself.
        # The value stays where the page left it: moving it alone leaves a record whose clock no longer converts to
        # its own value, which is the check that named these rows in the first place.
        rec = row('2026-12-12T19:00:00Z', [read('2026-12-12T11:00:00Z', '02:00 م')])
        self.assertTrue(B.settle_carried_sources(rec))
        s = rec['kickoff_sources'][0]
        self.assertEqual(s['value_utc'], '2026-12-12T11:00:00Z')
        self.assertEqual(s['value_utc_expected'], '2026-12-12T19:00:00Z')
        self.assertEqual(s['value_rule'], 'riyadh_8h')
        self.assertNotIn('value_utc_was', s)

    def test_a_record_the_first_shape_of_the_rule_moved_is_put_back(self):
        moved = dict(read('2026-12-12T11:00:00Z', '02:00 م'))
        moved.update({'value_utc': '2026-12-12T19:00:00Z', 'value_utc_was': '2026-12-12T11:00:00Z',
                      'value_rule': 'riyadh_8h'})
        rec = row('2026-12-12T19:00:00Z', [moved])
        self.assertTrue(B.settle_carried_sources(rec))
        s = rec['kickoff_sources'][0]
        self.assertEqual(s['value_utc'], '2026-12-12T11:00:00Z')
        self.assertEqual(s['value_utc_expected'], '2026-12-12T19:00:00Z')
        self.assertNotIn('value_utc_was', s)

    def test_a_nine_hour_gap_is_not_the_family(self):
        rec = row('2026-12-10T15:00:00Z', [read('2026-12-10T06:00:00Z', '09:00 ص')])
        self.assertFalse(B.settle_carried_sources(rec))
        self.assertEqual(rec['kickoff_sources'][0]['value_utc'], '2026-12-10T06:00:00Z')

    def test_eight_hours_in_another_zone_is_not_the_family(self):
        rec = row('2026-12-12T17:00:00Z', [read('2026-12-12T09:00:00Z', '01:00 ص', 'America/Los_Angeles')])
        self.assertFalse(B.settle_carried_sources(rec))

    def test_a_record_that_does_not_agree_with_itself_is_left_alone(self):
        # 05:30 ص Los Angeles is 13:30Z; the value says 04:00Z, so this is a different defect.
        rec = row('2026-12-10T13:00:00Z', [read('2026-12-10T04:00:00Z', '05:30 ص', 'America/Los_Angeles')])
        self.assertFalse(B.settle_carried_sources(rec))

    def test_a_held_row_is_not_corrected(self):
        key = '2026-12-12|19:00|ys:101633|ys:102134'
        self.assertIn(key, B.RIYADH_8H_HELD)
        rec = row('2026-12-12T19:00:00Z', [read('2026-12-12T11:00:00Z', '02:00 م')], key=key)
        self.assertFalse(B.settle_carried_sources(rec))
        self.assertEqual(rec['kickoff_sources'][0]['value_utc'], '2026-12-12T11:00:00Z')

    def test_the_served_file_has_no_unhandled_member_of_the_family(self):
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as f:
            rows = json.load(f)['matches']
        left = []
        for r in rows:
            if r.get('match_key') in B.RIYADH_8H_HELD:
                continue
            for s in (r.get('kickoff_sources') or []):
                if isinstance(s, dict) and B._riyadh_eight_hours(s, r.get('kickoff_utc')) \
                        and not s.get('value_utc_expected'):
                    left.append(r['match_key'])
        self.assertEqual(left, [], 'a record in the measured family carries no record of the correction')


if __name__ == '__main__':
    unittest.main()

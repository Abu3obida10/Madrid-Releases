"""The last ninety minutes before kickoff are read once, for the rows still missing a card field.

2026-12-12 (parent): the refresh window is six hours, so a fixture is read at T-6h and then nothing is guaranteed
before the ball. The commentator lane measured the shortest gap between a name appearing and kickoff at 1.9 hours
and the median at 46.4 - so a name can appear after the refresh window stopped looking, and the row stays `absent`
while the source has announced one.

Three bounds keep it from becoming load: it runs only before kickoff, only for a row still missing a field the
card prints, and once per row (stamped `final_read_at`) so a 30-minute cycle cannot read one match three times in
that hour.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as D

NOW = 1776000000


def ko(hours_from_now):
    return datetime.datetime.utcfromtimestamp(NOW + hours_from_now * 3600).strftime('%Y-%m-%dT%H:%M:%SZ')


def row(**kw):
    base = {'kickoff_utc': ko(1), 'commentator_ar': None, 'referee_ar': None, 'stadium_ar': None}
    base.update(kw)
    return base


class TheWindowIsNarrow(unittest.TestCase):
    def test_a_row_missing_a_field_inside_ninety_minutes_is_due(self):
        self.assertTrue(D.final_read_due(row(), {}, NOW))

    def test_the_window_does_not_open_two_hours_out(self):
        self.assertFalse(D.in_final_read_window(row(kickoff_utc=ko(2)), NOW))
        self.assertFalse(D.final_read_due(row(kickoff_utc=ko(2)), {}, NOW))

    def test_the_window_is_closed_after_kickoff(self):
        self.assertFalse(D.in_final_read_window(row(kickoff_utc=ko(-0.1)), NOW))

    def test_a_row_with_every_card_field_is_not_read_again(self):
        complete = row(commentator_ar='خليل البلوشي', referee_ar='سيمون هوبر', stadium_ar='سيلهرست بارك')
        self.assertEqual(D.missing_card_fields(complete), [])
        self.assertFalse(D.final_read_due(complete, {}, NOW))

    def test_a_name_in_the_list_is_a_name(self):
        listed = row(commentators=[{'commentator_ar': 'فارس عوض'}], referee_ar='ح', stadium_ar='م')
        self.assertNotIn('commentator', D.missing_card_fields(listed))

    def test_a_latin_referee_is_a_referee(self):
        self.assertNotIn('referee', D.missing_card_fields(row(referee_latin='Miguel Ortiz')))

    def test_the_row_is_read_once_not_once_a_cycle(self):
        stamped = {'final_read_at': '2026-12-12T15:00:00Z'}
        self.assertFalse(D.final_read_due(row(), stamped, NOW))


if __name__ == '__main__':
    unittest.main()

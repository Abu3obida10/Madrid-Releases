"""A part of the ground the screen does not draw, when it goes missing, is counted and does not stop the row.

Owner 2026-12-09 (parent 15:19): the details builder stopped a whole row for losing `venue.capacity`,
`venue.country_code`, `venue.name_latin` or `venue.source_kind`, and 27 rows were standing on their last published
version because of it. A row held on old data is a bigger loss than the field. The paths no longer stop the row,
and this metric keeps the number visible on every run instead of letting it vanish with the stop.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


class VenueSubfieldMissing(unittest.TestCase):
    def metric(self, rows):
        res = {'metrics': {}, 'sets': {}, 'warnings': [], 'errors': []}
        V.check_match_details(res, rows, {})
        return {k: v['count'] for k, v in res['metrics'].items()}

    def row(self, **kw):
        base = {'has': {'venue': True}, 'absent': {}, 'status': 'finished', 'probed': True}
        base.update(kw)
        return base

    def test_a_row_that_lost_the_capacity_is_counted(self):
        rows = [('k1', self.row(absent={'venue.capacity': 'the sources read this cycle state no capacity'}))]
        self.assertEqual(1, self.metric(rows)['venue_subfield_missing'])

    def test_a_row_that_lost_the_ground_itself_is_not_counted_here(self):
        rows = [('k1', self.row(has={'venue': False}, absent={'venue': 'no page states a ground'}))]
        self.assertEqual(0, self.metric(rows)['venue_subfield_missing'])

    def test_the_dropped_list_counts_too(self):
        rows = [('k1', self.row(dropped={'fields': ['venue.country_code'], 'reason': 'no source states it'}))]
        self.assertEqual(1, self.metric(rows)['venue_subfield_missing'])

    def test_a_row_that_lost_nothing_is_not_counted(self):
        self.assertEqual(0, self.metric([('k1', self.row())])['venue_subfield_missing'])

    def test_the_metric_reports_and_never_blocks(self):
        self.assertIn('venue_subfield_missing', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('venue_subfield_missing'))


if __name__ == '__main__':
    unittest.main()

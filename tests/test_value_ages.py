"""Every value the card prints says when it was read, and a value nobody read says so instead of nothing.

Owner 2026-12-10 (parent 15:00): 166 of the 275 served commentator values carried no read date at all, and 49
of the 50 referee values on an upcoming match carried none either - a value read four days ago and one read
four minutes ago looked identical on the row. The four fields below are the same four the parent named:
`value_read_at_utc`, `value_age_hours`, `value_state` (fresh / stale / stored / missing) and `value_source`,
one block per value (`commentator`, `referee`, `stadium`) under `values{}` on the row.

The rule the row keeps: a value is never dropped because its source went quiet. It stays with its age, and a
value nobody ever read is `missing` with «مش متاح», not an empty field that reads as "this match has no
commentator".
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as B  # noqa: E402

NOW = '2026-12-10T12:00:00Z'


def row(commentator=None, read=None, source='match_channels.json', **extra):
    rec = {'match_key': 'k'}
    if commentator:
        rec['commentator_ar'] = commentator
    rec['commentator_provenance'] = {k: v for k, v in
                                     (('read_at_utc', read), ('source_label', source)) if v}
    rec.update(extra)
    return rec


class ValueAge(unittest.TestCase):
    def test_a_value_read_this_morning_is_fresh(self):
        rows = [row('علي محمد علي', '2026-12-10T09:00:00Z')]
        B.attach_value_ages(rows, NOW)
        v = rows[0]['values']['commentator']
        self.assertEqual(v['value_state'], 'fresh')
        self.assertEqual(v['value_age_hours'], 3.0)
        self.assertEqual(v['value_read_at_utc'], '2026-12-10T09:00:00Z')
        self.assertEqual(v['value_source'], 'match_channels.json')

    def test_a_value_read_days_ago_is_stale_and_still_served(self):
        rows = [row('علي محمد علي', '2026-12-07T01:05:00Z')]
        B.attach_value_ages(rows, NOW)
        v = rows[0]['values']['commentator']
        self.assertEqual(v['value_state'], 'stale')
        self.assertGreater(v['value_age_hours'], 24)
        self.assertEqual(rows[0]['commentator_ar'], 'علي محمد علي', 'a stale value was dropped')

    def test_a_value_with_no_read_date_is_stored_not_live(self):
        rows = [row('محمد نضال')]
        B.attach_value_ages(rows, NOW)
        v = rows[0]['values']['commentator']
        self.assertEqual(v['value_state'], 'stored')
        self.assertIsNone(v['value_age_hours'])
        self.assertEqual(v['value_source'], 'match_channels.json')

    def test_a_value_nobody_read_says_so_instead_of_nothing(self):
        rows = [row()]
        B.attach_value_ages(rows, NOW)
        v = rows[0]['values']['commentator']
        self.assertEqual(v['value_state'], 'missing')
        self.assertEqual(v['value_note_ar'], 'مش متاح')

    def test_all_three_values_get_a_block(self):
        rows = [row('علي', '2026-12-10T09:00:00Z')]
        B.attach_value_ages(rows, NOW)
        self.assertEqual(sorted(rows[0]['values']), ['commentator', 'referee', 'stadium'])

    def test_the_referee_read_is_found_under_either_provenance_key(self):
        rows = [{'match_key': 'k', 'referee_ar': 'محمود وفا',
                 'referee_latin_provenance': {'read_at_utc': '2026-12-10T09:40:00Z',
                                              'source_label': 'data/match_venue_ref.json'}}]
        B.attach_value_ages(rows, NOW)
        v = rows[0]['values']['referee']
        self.assertEqual(v['value_state'], 'fresh')
        self.assertEqual(v['value_source'], 'data/match_venue_ref.json')

    def test_the_age_moves_but_is_not_a_content_change(self):
        a = [{'match_key': 'k', 'kickoff_passed_s': 5,
              'values': {'commentator': {'value_age_hours': 3.0, 'value_state': 'fresh'}}}]
        b = [{'match_key': 'k', 'kickoff_passed_s': 900,
              'values': {'commentator': {'value_age_hours': 99.0, 'value_state': 'fresh'}}}]
        self.assertEqual(B.comparable_rows(a), B.comparable_rows(b),
                         'the file would rewrite itself every run')

    def test_a_real_change_is_still_a_change(self):
        a = [{'match_key': 'k', 'values': {'commentator': {'value_age_hours': 3.0, 'value_state': 'fresh'}}}]
        b = [{'match_key': 'k', 'values': {'commentator': {'value_age_hours': 3.0, 'value_state': 'stale'}}}]
        self.assertNotEqual(B.comparable_rows(a), B.comparable_rows(b))


if __name__ == '__main__':
    unittest.main()

"""One club, one name: the channels file follows the name the centre decided.

Owner 2026-12-08 (parent 13:29): 95 team ids printed two names across match_center.json and match_channels.json,
all of them differing between the files, so one screen could show «النصر السعودي» and «النصر» for the same club.
The channels lane applied only the stored table, and the table holds the ids that disagreed when it was written.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import team_names as T

CENTRE = [
    {'home_team_id': 101918, 'home_ar': 'النصر السعودي', 'away_team_id': 101919, 'away_ar': 'القادسية السعودي'},
    {'home_team_id': 101918, 'home_ar': 'النصر السعودي', 'away_team_id': 700001, 'away_ar': 'الأهلي المصري'},
    {'home_team_id': 700002, 'home_ar': 'مالي تحت 17', 'away_team_id': 700003, 'away_ar': 'السنغال تحت 17'},
    {'home_team_id': 700002, 'home_ar': 'مالي', 'away_team_id': 700003, 'away_ar': 'السنغال تحت 17'},
]


def row(key, home, away):
    return {'match_key': key, 'home_name_ar': home, 'away_name_ar': away}


class SharedFromCentreTest(unittest.TestCase):
    def test_one_name_per_id_and_the_split_ones_reported(self):
        shared, split = T.shared_from_centre(CENTRE)
        self.assertEqual(shared['101918'], 'النصر السعودي')
        self.assertEqual(shared['101919'], 'القادسية السعودي')
        self.assertNotIn('700002', shared)
        self.assertEqual(split['700002'], ['مالي', 'مالي تحت 17'])

    def test_a_channels_row_takes_the_centre_name_and_keeps_what_it_replaced(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('2026-12-08|15:00|ys:101918|ys:101919', 'النصر', 'القادسية')]
        changed, unknown = T.apply_shared(rows, shared, split=split)
        self.assertEqual(changed, 2)
        self.assertEqual(rows[0]['home_name_ar'], 'النصر السعودي')
        self.assertEqual(rows[0]['home_name_ar_renamed_from'], 'النصر')
        self.assertEqual(rows[0]['away_name_ar'], 'القادسية السعودي')
        self.assertEqual(unknown, 0)

    def test_an_id_the_centre_prints_two_ways_is_left_alone(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('2026-12-08|15:00|ys:700002|ys:700003', 'مالي', 'السنغال')]
        changed, _ = T.apply_shared(rows, shared, split=split)
        self.assertEqual(changed, 1)
        self.assertEqual(rows[0]['home_name_ar'], 'مالي')
        self.assertEqual(rows[0]['away_name_ar'], 'السنغال تحت 17')

    def test_a_decided_table_name_is_not_overwritten_by_a_lane(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('2026-12-08|15:00|ys:101918|ys:101919', 'النصر', 'القادسية')]
        changed, _ = T.apply_shared(rows, shared, split=split, skip={'101918'})
        self.assertEqual(changed, 1)
        self.assertEqual(rows[0]['home_name_ar'], 'النصر')

    def test_an_id_the_centre_does_not_know_is_counted_and_untouched(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('2026-12-08|15:00|ys:999999|ys:999998', 'اسم', 'اسم تاني')]
        changed, unknown = T.apply_shared(rows, shared, split=split)
        self.assertEqual(changed, 0)
        self.assertEqual(unknown, 2)
        self.assertEqual(rows[0]['home_name_ar'], 'اسم')

    def test_a_key_without_ids_decides_nothing(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('postponed', 'النصر', 'القادسية')]
        changed, _ = T.apply_shared(rows, shared, split=split)
        self.assertEqual(changed, 0)
        self.assertEqual(rows[0]['home_name_ar'], 'النصر')

    def test_the_whole_conflict_disappears(self):
        shared, split = T.shared_from_centre(CENTRE)
        rows = [row('2026-12-08|15:00|ys:101918|ys:101919', 'النصر', 'القادسية'),
                row('2026-12-09|15:00|ys:101919|ys:101918', 'القادسية', 'النصر')]
        T.apply_shared(rows, shared, split=split)
        seen = {}
        for r in rows:
            ids = T._key_ids(r)
            for side in ('home', 'away'):
                tid = ids[side][3:]
                seen.setdefault(tid, set()).add(r[side + '_name_ar'])
        self.assertEqual([t for t, v in seen.items() if len(v) > 1], [])


if __name__ == '__main__':
    unittest.main()

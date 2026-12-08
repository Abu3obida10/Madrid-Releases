import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ys_day_fixtures as y

D0 = dt.date(2026, 12, 8)


def row(date, comp):
    return {'date': date, 'competition_ar': comp, 'home_ar': 'a', 'away_ar': 'b', 'match_id': '1', 'match_key': date + '|x'}


class FarDays(unittest.TestCase):
    def test_near_days_keep_every_competition(self):
        rows = [row('2026-12-15', 'الدوري الليبي')]
        keep, sk = y.far_filter(rows, [], D0, 8, names={'الدوري الإيطالي'})
        self.assertEqual(len(keep), 1)
        self.assertEqual(sk, [])

    def test_far_days_keep_only_followed(self):
        rows = [row('2026-12-16', 'الدوري الليبي'), row('2026-12-16', 'الدوري الإيطالي')]
        keep, sk = y.far_filter(rows, [], D0, 8, names={'الدوري الإيطالي'})
        self.assertEqual([r['competition_ar'] for r in keep], ['الدوري الإيطالي'])
        self.assertEqual(len(sk), 1)
        self.assertTrue(sk[0]['reason'].startswith('beyond the near window'))

    def test_followed_names_include_aliases_of_the_34(self):
        names = y.followed_names()
        self.assertIn('الدوري السعودي', names)
        self.assertIn('دوري روشن السعودي', names)


if __name__ == '__main__':
    unittest.main()

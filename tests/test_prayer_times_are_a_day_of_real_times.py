"""The prayer-times lane publishes a day of real times, and nothing tested it before.

Owner 2026-12-13 (parent 04:26): the lane pushed with a bare `git push` and declared no suite, so the only thing
standing between a broken build and `prayer_times.json` was that the file parsed. These are the invariants a day of
times has to hold whatever the astronomy does: six times, all inside the day, in the order a person prays them, the
same answer every time for the same date, and an hour of daylight saving moving every time by that hour and no more.

Nothing here pins an exact minute. A test that hard-codes today's Fajr fails the day the constants are tuned for a
reason, and then it gets relaxed instead of read.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_prayer_times as P  # noqa: E402

ORDER = ('fajr', 'sunrise', 'dhuhr', 'asr', 'maghrib', 'isha')


def minutes(hhmm):
    hh, mm = hhmm.split(':')
    return int(hh) * 60 + int(mm)


class ADayOfTimes(unittest.TestCase):
    def day(self, iso='2026-12-13', hours=2):
        return P.times_for(datetime.date.fromisoformat(iso), hours)

    def test_six_times_in_the_order_a_person_prays_them(self):
        row = self.day()
        self.assertEqual(sorted(row), sorted(ORDER))
        values = [minutes(row[k]) for k in ORDER]
        self.assertEqual(values, sorted(values), row)
        self.assertEqual(len(set(values)), len(values), 'two prayers at the same minute: %r' % (row,))

    def test_every_time_is_inside_its_own_day(self):
        for iso in ('2026-01-01', '2026-03-20', '2026-06-21', '2026-09-23', '2026-12-13'):
            row = self.day(iso)
            for key in ORDER:
                self.assertRegex(row[key], r'^([01]\d|2[0-3]):[0-5]\d$', '%s %s' % (iso, key))

    def test_the_same_date_gives_the_same_answer(self):
        self.assertEqual(self.day(), self.day())

    def test_an_hour_of_daylight_saving_moves_every_time_by_that_hour_and_no_more(self):
        """Egypt runs DST again; the zone offset is the lane's input, so it has to move the day, not the times' order."""
        plain, summer = self.day(hours=2), self.day(hours=3)
        for key in ORDER:
            self.assertEqual(minutes(summer[key]) - minutes(plain[key]), 60, key)

    def test_a_winter_day_is_not_a_summer_day(self):
        self.assertNotEqual(self.day('2026-12-13'), self.day('2026-06-21'))


if __name__ == '__main__':
    unittest.main()

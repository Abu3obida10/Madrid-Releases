"""The daily table is found on the page goal.com serves now, and a date it cannot place is refused out loud.

Owner 2026-12-16 (parent 01:12 Cairo): goal.com renamed the daily table's slug from
`جدول-مباريات-اليوم-DD-شهر-YYYY-...-القنوات-الناقلة` to `مباريات-<weekday>-DD-شهر-...-والقنوات-الناقلة` - no
`جدول-مباريات-اليوم`, no year. `find_articles` required both literal strings and a four-digit year and returned []
on a home page that carried the table (measured at 2026-12-15T23:12Z: 379 hrefs, 14 with `جدول`, 10 with `القنوات`,
none matching), so the lane exited 2 before it read a row and the served file stayed at 12:39:33Z.

Two conditions on the fix, both here: the old shape still matches, and a slug with no year is only placed within
DATE_WINDOW_DAYS of today - it is refused rather than resolved to the nearest date in the year, because that would
publish an old table as today's.
"""
import contextlib
import io
import os
import sys
import unittest
import datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import refresh_channels as R  # noqa: E402

HOME_FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'goal_home_2026_12_16.html')
TABLE_FIXTURE = os.path.join(ROOT, 'tests', 'fixtures', 'goal_daily_table_2026_12_16.html')
TODAY = dt.date(2026, 12, 16)


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


class FindTheDailyTable(unittest.TestCase):

    def find(self, today=TODAY):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            arts = R.find_articles(read(HOME_FIXTURE), today=today)
        return arts, out.getvalue()

    def test_the_article_the_page_serves_today_is_found(self):
        arts, _ = self.find()
        urls = [u for d, u in arts if d == TODAY]
        self.assertEqual(len(urls), 1, arts)
        self.assertIn('blt2ecd278bbab51f10', urls[0])
        self.assertNotIn('جدول-مباريات-اليوم', urls[0])

    def test_the_old_shape_still_matches_with_its_own_year(self):
        arts, _ = self.find()
        self.assertIn(dt.date(2026, 11, 10), [d for d, _ in arts],
                      'a daily table linked under the old slug shape stopped being found')

    def test_a_slug_with_no_year_far_from_today_is_refused_out_loud(self):
        arts, said = self.find()
        self.assertNotIn(dt.date(2026, 5, 5), [d for d, _ in arts])
        self.assertNotIn(dt.date(2027, 5, 5), [d for d, _ in arts])
        self.assertIn('::error::', said)
        self.assertIn('5-', said)
        self.assertIn('مايو', said)
        self.assertIn('more than 2 day(s) from 2026-12-16', said)

    def test_a_page_that_lost_the_table_says_so_instead_of_reading_an_old_one(self):
        arts, said = self.find(today=dt.date(2026, 8, 1))
        self.assertNotIn(dt.date(2026, 12, 16), [d for d, _ in arts],
                         'the December table was published as the first of August')
        self.assertEqual([d for d, _ in arts], [dt.date(2026, 11, 10)],
                         'only the old-shape article carries its own year')
        self.assertEqual(said.count('::error::'), 2)

    def test_the_article_parses_to_the_rows_the_page_serves(self):
        rows = R.parse_table(read(TABLE_FIXTURE))
        self.assertEqual(len(rows), 22)
        self.assertEqual(rows[0]['home'], 'باريس سان جيرمان')
        self.assertEqual(rows[0]['channel'], 'beIN SPORTS 1')
        self.assertIn('MBC شاهد', [r['channel'] for r in rows])


if __name__ == '__main__':
    unittest.main()

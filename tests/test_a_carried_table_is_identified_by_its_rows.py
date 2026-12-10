"""A carried table is identified by its own rows, and only when the source confirms them.

Pipeline parent 2026-12-11: nine published tables in match_table.json carry no `fetched_at`, no
`source_competition_id` and no Arabic label, so the name link can never reach them - 365 calls the English
Championship "تشامبيونشيب" while the map calls it "دوري الدرجة الأولى الإنجليزي", so pick() and search_id()
both come back empty and the table is carried again, undated, inside a file stamped today.

The link here is content, not a name: a candidate competition is accepted only when most of the rows this table
already publishes are in its standings. These tests pin that the rule binds when the source agrees, refuses when
it does not, and refuses to run at all on a table with nothing to compare.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_table as B  # noqa: E402

TABLE = {'league_id': '48', 'league_name_latin': 'Championship',
         'rows': [{'name_ar': 'ميدلزبره'}, {'name_ar': 'وولفرهامبتون'}, {'name_ar': 'ستوك سيتي'},
                  {'name_ar': 'سوانزي سيتي'}]}


def standings(*names):
    return {'competitions': [{'name': 'تشامبيونشيب'}],
            'standings': [{'rows': [{'competitor': {'name': n}} for n in names]}]}


class ItBindsWhenTheSourceCarriesTheRows(unittest.TestCase):
    def setUp(self):
        self.real_get = B.get

    def tearDown(self):
        B.get = self.real_get

    def test_a_competition_carrying_three_of_four_rows_is_this_table(self):
        def fake(url):
            if '/search/' in url:
                return {'competitions': [{'id': 1, 'name': 'تشامبيونشيب', 'hasStandings': True}]}
            return standings('ميدلزبره', 'وولفرهامبتون', 'ستوك سيتي', 'برمنغهام')
        B.get = fake
        cid, name, basis = B.identify_by_rows(TABLE)
        self.assertEqual(cid, '1')
        self.assertEqual(name, 'تشامبيونشيب')
        self.assertIn('3 of 4', basis)

    def test_a_competition_carrying_one_row_is_not_this_table(self):
        def fake(url):
            if '/search/' in url:
                return {'competitions': [{'id': 617, 'name': 'الدوري الممتاز', 'hasStandings': True}]}
            return standings('ميدلزبره', 'ريال مدريد', 'برشلونة', 'إشبيلية')
        B.get = fake
        self.assertEqual(B.identify_by_rows(TABLE)[0], None)

    def test_a_competition_without_standings_is_not_asked_for_them(self):
        asked = []

        def fake(url):
            if '/search/' in url:
                return {'competitions': [{'id': 9, 'name': 'بلا جدول', 'hasStandings': False}]}
            asked.append(url)
            return standings('ميدلزبره')
        B.get = fake
        self.assertEqual(B.identify_by_rows(TABLE)[0], None)
        self.assertEqual(asked, [])

    def test_a_table_with_no_rows_proves_nothing(self):
        self.assertEqual(B.identify_by_rows({'league_name_latin': 'Championship', 'rows': []})[0], None)

    def test_a_table_with_no_name_to_search_with_proves_nothing(self):
        self.assertEqual(B.identify_by_rows({'rows': [{'name_ar': 'ميدلزبره'}]})[0], None)


class TheCountersSurviveABuildThatBuildsNothing(unittest.TestCase):
    """A run where no table rebuilt raised KeyError on the summary counters and lost the whole build."""

    def test_the_counters_are_initialised_before_the_loop(self):
        import inspect
        src = inspect.getsource(B.main)
        head = src.split('for comp, info in')[0]
        for key in ('tied_by_repo_catalogues', 'tied_by_club_ties', 'tied_by_competitors_read',
                    'disagreed_left_as_was'):
            self.assertIn(key, head, '%s must be set before a build that builds nothing prints it' % key)


if __name__ == '__main__':
    unittest.main()

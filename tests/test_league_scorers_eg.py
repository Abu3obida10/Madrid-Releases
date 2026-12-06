import sys, os, datetime as dt, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_league_scorers_eg as b

ROW = '''<div class="rank-row"><div class="rank-group main"><div class="rank-col number">%d</div><div class="rank-col name">
<a title="%s" href="https://www.ysscores.com/ar/player/%d/X"><div class="img"><img src="http://p/%d.png"></div></a></div></div>
<div class="rank-group matches mr-auto">%s</div></div>'''


def nums(*n):
    return ''.join('<div class="rank-col">%d</div>' % x for x in n)


PAGE = (ROW % (1, 'لاعب أ', 11, 11, nums(5, 4, 0)) + ROW % (2, 'لاعب ب', 12, 12, nums(2, 0, 1)) +
        ROW % (1, 'صانع', 21, 21, nums(3)) + '<span>05-12-2026</span><span>20-12-2099</span>')


class T(unittest.TestCase):
    def test_parse(self):
        sc, asst = b.parse_table(PAGE)
        self.assertEqual([(r['name'], r['nums']) for r in sc], [('لاعب أ', [5, 4, 0]), ('لاعب ب', [2, 0, 1])])
        self.assertEqual([(r['name'], r['nums']) for r in asst], [('صانع', [3])])

    def test_newest_played_ignores_future(self):
        self.assertEqual(b.newest_played(PAGE, dt.date(2026, 12, 6)), dt.date(2026, 12, 5))

    def test_previous_season_and_no_source(self):
        now = dt.datetime(2027, 6, 1, tzinfo=dt.timezone.utc)
        rows = b.build(now, lambda u: PAGE, {'11': {'ys_team_id': None}, '12': {'ys_team_id': None}, '21': {'ys_team_id': None}}, {})
        self.assertTrue(all(r['status'] == 'previous_season' for r in rows))
        rows = b.build(now, lambda u: '<html></html>', {}, {})
        self.assertTrue(all(r['status'] == 'no_source' and r['scorers'] == [] for r in rows))

    def test_team_joined_from_cache(self):
        now = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
        cache = {'11': {'ys_team_id': 7}, '12': {'ys_team_id': None}, '21': {'ys_team_id': 7}}
        rows = b.build(now, lambda u: PAGE, cache, {7: 'الأهلي'})
        egy = rows[0]
        self.assertEqual(egy['status'], 'ok')
        self.assertEqual((egy['scorers'][0]['team_ar'], egy['scorers'][1]['team_ar']), ('الأهلي', None))
        afcon = [r for r in rows if r['fotmob_league_id'] == 10608][0]
        self.assertIsNone(afcon['scorers'][0]['team_ar'])


if __name__ == '__main__':
    unittest.main()

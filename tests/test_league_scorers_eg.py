"""The ysscores reader: the team is on the row, and reading it anywhere else is a bug.

2026-12-08 (main): 30 rows in تصفيات كأس الأمم الأفريقية reached competition_scorers.json with an empty team, and
this lane's docstring explained it as the site not printing a team for a national-team row. The site does print it:
the name cell carries `<div class="text"><span>player</span><p>team</p></div>`, and the parser never read the `<p>`.
The tests below hold that line: the team on the row wins, the player page is only the fallback for a row that prints
no team, and a national-team row is never filled with the club from that page.
"""
import sys, os, datetime as dt, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_league_scorers_eg as b


def nums(*n):
    return ''.join('<div class="rank-col">%d</div>' % x for x in n)


def row(rank, name, pid, team, n):
    """One row as the site prints it. team None = the cell prints the player only."""
    cell = ('<div class="text"><span>%s</span><p>%s</p></div>' % (name, team)) if team else \
           ('<div class="text"><span>%s</span></div>' % name)
    return ('<div class="rank-row"><div class="rank-group main"><div class="rank-col number">%d</div>'
            '<div class="rank-col name"><a title="%s" href="https://www.ysscores.com/ar/player/%d/X">'
            '<div class="team-name player-name"><div class="img"><img src="http://p/%d.png"></div>%s</div></a>'
            '</div></div><div class="rank-group matches mr-auto">%s</div></div>'
            % (rank, name, pid, pid, cell, nums(*n)))


PAGE = (row(1, 'لاعب أ', 11, 'جنوب أفريقيا', (5, 4, 0)) + row(2, 'لاعب ب', 12, 'الغابون', (2, 0, 1)) +
        row(1, 'صانع', 21, 'مصر', (3,)) + '<span>05-12-2026</span><span>20-12-2099</span>')
PAGE_NO_TEAM = (row(1, 'لاعب أ', 11, None, (5, 4, 0)) + row(2, 'لاعب ب', 12, None, (2, 0, 1)) +
                row(1, 'صانع', 21, None, (3,)) + '<span>05-12-2026</span>')


def fetch_counter(page):
    calls = []

    def f(u):
        calls.append(u)
        return page
    f.calls = calls
    return f


class T(unittest.TestCase):
    def test_parse_reads_the_team_the_row_prints(self):
        sc, asst = b.parse_table(PAGE)
        self.assertEqual([(r['name'], r['nums']) for r in sc], [('لاعب أ', [5, 4, 0]), ('لاعب ب', [2, 0, 1])])
        self.assertEqual([(r['name'], r['nums']) for r in asst], [('صانع', [3])])
        self.assertEqual([r['team_ar'] for r in sc], ['جنوب أفريقيا', 'الغابون'])
        self.assertEqual(asst[0]['team_ar'], 'مصر')

    def test_the_row_team_is_used_and_the_player_page_is_not_fetched(self):
        now = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
        f = fetch_counter(PAGE)
        rows = b.build(now, f, {}, {})
        self.assertEqual(rows[0]['scorers'][0]['team_ar'], 'جنوب أفريقيا')
        self.assertEqual(rows[0]['scorers'][0]['team_source'], 'the row the source prints')
        self.assertEqual(len(f.calls), len(b.COMPS), 'one GET per competition page, nothing per player')

    def test_a_row_that_prints_no_team_falls_back_to_the_player_page(self):
        now = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
        cache = {'11': {'ys_team_id': 7}, '12': {'ys_team_id': None}, '21': {'ys_team_id': 7}}
        rows = b.build(now, fetch_counter(PAGE_NO_TEAM), cache, {7: 'الأهلي'})
        egy = rows[0]
        self.assertEqual(egy['status'], 'ok')
        self.assertEqual((egy['scorers'][0]['team_ar'], egy['scorers'][1]['team_ar']), ('الأهلي', None))
        self.assertEqual(egy['scorers'][0]['team_source'], 'the player page, for a row that prints no team')

    def test_a_national_row_without_a_team_is_not_filled_with_a_club(self):
        now = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
        f = fetch_counter(PAGE_NO_TEAM)
        rows = b.build(now, f, {'11': {'ys_team_id': 7}, '12': {'ys_team_id': 7}, '21': {'ys_team_id': 7}},
                       {7: 'الأهلي'})
        afcon = [r for r in rows if r['fotmob_league_id'] == 10608][0]
        self.assertIsNone(afcon['scorers'][0]['team_ar'])
        self.assertEqual(len(f.calls), len(b.COMPS), 'a national-team page must not be followed to a club')

    def test_the_slug_travels_so_the_published_url_is_not_empty(self):
        now = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
        rows = b.build(now, fetch_counter(PAGE), {}, {})
        for r in rows:
            self.assertTrue(r['slug'])
            self.assertEqual(r['ys_championship_slug'], r['slug'])

    def test_newest_played_ignores_future(self):
        self.assertEqual(b.newest_played(PAGE, dt.date(2026, 12, 6)), dt.date(2026, 12, 5))

    def test_previous_season_and_no_source(self):
        now = dt.datetime(2027, 6, 1, tzinfo=dt.timezone.utc)
        rows = b.build(now, lambda u: PAGE, {}, {})
        self.assertTrue(all(r['status'] == 'previous_season' for r in rows))
        rows = b.build(now, lambda u: '<html></html>', {}, {})
        self.assertTrue(all(r['status'] == 'no_source' and r['scorers'] == [] for r in rows))


if __name__ == '__main__':
    unittest.main()

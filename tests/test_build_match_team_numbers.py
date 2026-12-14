"""match_team_numbers.json: the rules that make it safe to print.

Every case here is a way a wrong number could reach the screen: a half comparison, a row placed in
another group's table, a season guessed from the date, a meeting printed without the competition
that gives it meaning.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'build_match_team_numbers.py')


def table(rows):
    return {'tables': [{'kind': 'league', 'rows': rows}]}


def row(name, cid, rank, played=10, won=5, drawn=3, lost=2, gf=15, ga=9, pts=18):
    return {'name_ar': name, 'source_competitor_id': str(cid), 'rank': rank,
            'played': played, 'won': won, 'drawn': drawn, 'lost': lost,
            'goals_for': gf, 'goals_against': ga, 'points': pts}


class BuildTeamNumbers(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.write('match_center.json', {'matches': []})
        self.write('competition_standings.json', {'competitions': {}})
        self.write('ys_365_crosswalk.json', {'pairs': []})
        self.write('data/club_name_aliases.json', {'clubs': []})
        self.write('match_h2h.json', {'fixtures': []})
        # a season read that is already on disk: the builder must reuse it, not guess one
        self.write('match_team_numbers.json', {'seasons': {'الدوري الإنجليزي': {
            'name': '2026/2027', 'season_num': 132, 'read_at_utc': '2999-01-01T00:00:00Z'}}})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, name, doc):
        p = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)

    def build(self):
        env = dict(os.environ, MR_ROOT=self.dir)
        subprocess.run([sys.executable, SCRIPT, '--write', '--no-fetch'], env=env,
                       check=True, capture_output=True)
        with open(os.path.join(self.dir, 'match_team_numbers.json'), encoding='utf-8') as f:
            return json.load(f)

    def centre(self, fixtures):
        self.write('match_center.json', {'matches': fixtures})

    def test_both_sides_present_writes_a_block_with_its_season(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'الدوري الإنجليزي', 'home_ar': 'أرسنال', 'away_ar': 'تشيلسي',
                      'home_team_id': 1, 'away_team_id': 2}])
        self.write('competition_standings.json', {'competitions': {'الدوري الإنجليزي': table([
            row('أرسنال', 1, 1), row('تشيلسي', 2, 4)])}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'},
                                                       {'ys_id': 'ys:2', 'c365': '2'}]})
        doc = self.build()
        m = doc['matches'][0]
        self.assertEqual(m['state'], 'table')
        self.assertEqual(m['home']['position'], 1)
        self.assertEqual(m['away']['position'], 4)
        for side in ('home', 'away'):
            self.assertEqual(m[side]['season'], '2026/2027')
            self.assertEqual(m[side]['competition_ar'], 'الدوري الإنجليزي')

    def test_one_side_missing_writes_no_half_comparison(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:9', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'الدوري الإنجليزي', 'home_ar': 'أرسنال', 'away_ar': 'نادي غامض',
                      'home_team_id': 1, 'away_team_id': 9}])
        self.write('competition_standings.json', {'competitions': {'الدوري الإنجليزي': table([
            row('أرسنال', 1, 1), row('تشيلسي', 2, 4)])}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'}]})
        m = self.build()['matches'][0]
        self.assertEqual(m['state'], 'one_side_missing')
        self.assertNotIn('home', m)
        self.assertNotIn('away', m)

    def test_two_group_tables_are_not_one_table(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'دوري أبطال آسيا', 'home_ar': 'فريق أ', 'away_ar': 'فريق ب',
                      'home_team_id': 1, 'away_team_id': 2}])
        self.write('competition_standings.json', {'competitions': {'دوري أبطال آسيا': {'tables': [
            {'kind': 'group', 'group_num': 1, 'rows': [row('فريق أ', 1, 1)]},
            {'kind': 'group', 'group_num': 2, 'rows': [row('فريق ب', 2, 1)]}]}}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'},
                                                       {'ys_id': 'ys:2', 'c365': '2'}]})
        m = self.build()['matches'][0]
        self.assertEqual(m['state'], 'ambiguous')
        self.assertNotIn('home', m)

    def test_a_meeting_without_a_competition_is_dropped_not_printed(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'الدوري الإنجليزي', 'home_ar': 'أرسنال', 'away_ar': 'تشيلسي',
                      'home_team_id': 1, 'away_team_id': 2}])
        self.write('competition_standings.json', {'competitions': {'الدوري الإنجليزي': table([
            row('أرسنال', 1, 1), row('تشيلسي', 2, 4)])}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'},
                                                       {'ys_id': 'ys:2', 'c365': '2'}]})
        self.write('match_h2h.json', {'fixtures': [{
            'match_key': '2026-12-08|20:00|ys:1|ys:2', 'state': 'ok', 'finished_matches': 2,
            'matches': [
                {'utc': '2026-01-01T15:00:00.000Z', 'home_ar': 'أرسنال', 'away_ar': 'تشيلسي',
                 'score_home': 2, 'score_away': 1, 'league_ar': 'الدوري الإنجليزي'},
                {'utc': '2025-01-01T15:00:00.000Z', 'home_ar': 'تشيلسي', 'away_ar': 'أرسنال',
                 'score_home': 1, 'score_away': 1, 'league_ar': None, 'league_latin': 'Cup'}]}]})
        m = self.build()['matches'][0]
        self.assertEqual(len(m['head_to_head']['last5']), 1)
        self.assertEqual(m['head_to_head']['last5'][0]['competition_ar'], 'الدوري الإنجليزي')
        self.assertEqual(len(m['head_to_head']['dropped']), 1)

    def test_last_five_are_the_newest_five(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'الدوري الإنجليزي', 'home_ar': 'أرسنال', 'away_ar': 'تشيلسي',
                      'home_team_id': 1, 'away_team_id': 2}])
        self.write('competition_standings.json', {'competitions': {'الدوري الإنجليزي': table([
            row('أرسنال', 1, 1), row('تشيلسي', 2, 4)])}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'},
                                                       {'ys_id': 'ys:2', 'c365': '2'}]})
        rows = [{'utc': '%d-01-01T15:00:00.000Z' % y, 'home_ar': 'أرسنال', 'away_ar': 'تشيلسي',
                 'score_home': 1, 'score_away': 0, 'league_ar': 'الدوري الإنجليزي'}
                for y in (2019, 2020, 2021, 2022, 2023, 2024, 2025)]
        self.write('match_h2h.json', {'fixtures': [{'match_key': '2026-12-08|20:00|ys:1|ys:2',
                                                    'state': 'ok', 'matches': rows}]})
        last5 = self.build()['matches'][0]['head_to_head']['last5']
        self.assertEqual([r['date'][:4] for r in last5], ['2025', '2024', '2023', '2022', '2021'])

    def test_a_name_below_the_similarity_floor_is_not_a_match(self):
        # 0.90 floor: a near-miss must stay a miss rather than borrow another club's row
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'الدوري الإنجليزي', 'home_ar': 'أرسنال', 'away_ar': 'نيوكاسل يونايتد',
                      'home_team_id': 1, 'away_team_id': 99}])
        self.write('competition_standings.json', {'competitions': {'الدوري الإنجليزي': table([
            row('أرسنال', 1, 1), row('مانشستر سيتي', 2, 4)])}})
        self.write('ys_365_crosswalk.json', {'pairs': [{'ys_id': 'ys:1', 'c365': '1'}]})
        m = self.build()['matches'][0]
        self.assertEqual(m['state'], 'one_side_missing')
        self.assertNotIn('away', m)

    def test_committed_file_has_no_similarity_match_below_the_floor(self):
        # the guard the owner asked for: nobody has to read the similarity matches by eye next time.
        # It runs over the committed file, so a loosened threshold cannot reach main unnoticed.
        path = os.path.join(ROOT, 'match_team_numbers.json')
        if not os.path.exists(path):
            self.skipTest('match_team_numbers.json not built in this checkout')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        bad = []
        for m in doc.get('matches') or []:
            for side in ('home', 'away'):
                b = m.get(side) or {}
                if b.get('matched_by') != 'similar':
                    continue
                ratio = b.get('match_ratio')
                margin = b.get('match_margin')
                if ratio is None or margin is None or ratio < 0.90 or margin < 0.05:
                    bad.append((m.get('match_key'), side, m.get(side + '_ar'),
                                b.get('name_ar'), ratio, margin))
        self.assertEqual(bad, [], 'similarity matches below the floor or without a margin: %r' % (bad,))

    def test_no_table_competition_says_so(self):
        self.centre([{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'kickoff_utc': '2026-12-08T20:00:00Z',
                      'competition_ar': 'كأس ملك إسبانيا', 'home_ar': 'أ', 'away_ar': 'ب',
                      'home_team_id': 1, 'away_team_id': 2}])
        m = self.build()['matches'][0]
        self.assertEqual(m['state'], 'no_table')
        self.assertNotIn('home', m)


if __name__ == '__main__':
    unittest.main()

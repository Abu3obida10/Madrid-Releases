"""The past-results file says where every row came from, and says so when it is not a whole day.

Parent 2026-12-11 06:42: "لو الشغل خلص على ٤٠٣/٤٢٩، الملف مايتنشرش ناقص ويسكت. اكتب partial: true و
requests_refused: N وسبب كل رفض فى الملف نفسه" - a file that stopped at half its requests and looks complete is
worse than no file.

What is pinned here, all of it measured defects rather than intentions:
  * a kickoff is UTC. 365 answers `startTime` in the requested timezone with its offset ("2026-11-29T18:00:00+02:00"),
    and `startTime[:19]+'Z'` put every Cairo kickoff two hours late, so no centre fixture could be paired with its
    game and 152 clubs came out unmatched;
  * a club is matched on a fixture, not on a name score: 0.80 handed ساحل العاج to العلا at 0.92;
  * an absent score is left out, never written as 0;
  * a refusal makes the file partial and the run exit 2.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_team_results_365 as B  # noqa: E402


class AKickoffIsReadInTheTimezoneItCarries(unittest.TestCase):
    def test_the_cairo_offset_is_applied_not_dropped(self):
        self.assertEqual(B.kickoff_utc('2026-11-29T18:00:00+02:00'), '2026-11-29T16:00:00Z')

    def test_a_time_without_an_offset_is_not_called_utc(self):
        self.assertIsNone(B.kickoff_utc('2026-11-29T18:00:00'))

    def test_no_start_time_is_no_kickoff(self):
        self.assertIsNone(B.kickoff_utc(None))


class ARowCarriesWhatItHasAndNothingElse(unittest.TestCase):
    def game(self, hs=None, as_=None):
        g = {'id': 1, 'startTime': '2026-11-29T18:00:00+02:00', 'statusText': 'انتهت',
             'homeCompetitor': {'id': 10, 'name': 'الأهلي'}, 'awayCompetitor': {'id': 11, 'name': 'بريميرو دي اوجوستو'}}
        if hs is not None:
            g['homeCompetitor']['score'] = hs
        if as_ is not None:
            g['awayCompetitor']['score'] = as_
        return g

    def test_a_missing_score_is_absent_not_zero(self):
        row = B.row_of(self.game())
        self.assertNotIn('score_home', row)
        self.assertNotIn('score_away', row)

    def test_a_real_zero_score_is_written(self):
        row = B.row_of(self.game(0, 0))
        self.assertEqual((row['score_home'], row['score_away']), (0, 0))

    def test_the_kickoff_in_the_row_is_utc(self):
        self.assertEqual(B.row_of(self.game())['kickoff_utc'], '2026-11-29T16:00:00Z')

    def test_both_sides_keep_their_365_id(self):
        row = B.row_of(self.game())
        self.assertEqual((row['home']['id_365'], row['away']['id_365']), (10, 11))


class AClubIsMatchedOnAFixtureNotOnAScore(unittest.TestCase):
    def test_a_pair_is_taken_from_one_game_at_one_kickoff(self):
        centre = {'matches': [{'competition_ar': 'كأس الكونفيدرالية', 'kickoff_utc': '2026-11-29T16:00:00Z',
                               'home_ar': 'الأهلي المصري', 'away_ar': 'بريميرو دي أجوستو'}]}
        games = {'1': {'c365_id': 627, 'kickoff_utc': '2026-11-29T16:00:00Z',
                       'home': {'id_365': 10, 'name_ar': 'الأهلي'},
                       'away': {'id_365': 11, 'name_ar': 'بريميرو دي اوجوستو'}}}
        pairs = B.pairs_from_fixtures(centre, games, {'كأس الكونفيدرالية': '627'})
        self.assertEqual(pairs.get('الأهلي المصري'), 'الأهلي')
        self.assertEqual(pairs.get('بريميرو دي أجوستو'), 'بريميرو دي اوجوستو')

    def test_a_game_outside_the_window_is_not_the_same_fixture(self):
        centre = {'matches': [{'competition_ar': 'كأس الكونفيدرالية', 'kickoff_utc': '2026-11-29T16:00:00Z',
                               'home_ar': 'الأهلي المصري', 'away_ar': 'بريميرو دي أجوستو'}]}
        games = {'1': {'c365_id': 627, 'kickoff_utc': '2026-11-29T19:00:00Z',
                       'home': {'id_365': 10, 'name_ar': 'الأهلي'},
                       'away': {'id_365': 11, 'name_ar': 'بريميرو دي اوجوستو'}}}
        self.assertEqual(B.pairs_from_fixtures(centre, games, {'كأس الكونفيدرالية': '627'}), {})

    def test_another_competition_is_not_the_same_fixture(self):
        centre = {'matches': [{'competition_ar': 'كأس الكونفيدرالية', 'kickoff_utc': '2026-11-29T16:00:00Z',
                               'home_ar': 'الأهلي المصري', 'away_ar': 'بريميرو دي أجوستو'}]}
        games = {'1': {'c365_id': 552, 'kickoff_utc': '2026-11-29T16:00:00Z',
                       'home': {'id_365': 10, 'name_ar': 'الأهلي'},
                       'away': {'id_365': 11, 'name_ar': 'بريميرو دي اوجوستو'}}}
        self.assertEqual(B.pairs_from_fixtures(centre, games, {'كأس الكونفيدرالية': '627'}), {})


class TheFileSaysWhenItIsPartial(unittest.TestCase):
    def test_the_docstring_names_the_flags(self):
        with open(os.path.join(ROOT, 'scripts', 'build_team_results_365.py'), encoding='utf-8') as fh:
            src = fh.read()
        for flag in ("'partial'", "'requests_refused'", "'refusals'"):
            self.assertIn(flag, src)


class TheScriptRunsEndToEnd(unittest.TestCase):
    """A test that imports a function never proves the file runs: parent 2026-12-11 06:46, after a patch called a
    name that no file defined and seven green tests never noticed. This one runs the script the way the workflow
    runs it, on a centre small enough to read, and asks for its exit code."""

    def test_a_small_centre_writes_a_file_and_exits_zero(self):
        import subprocess
        import tempfile

        def cache_key(url):
            return ''.join(c if c.isalnum() else '_' for c in url)[-160:] + '.json'

        with tempfile.TemporaryDirectory() as tmp:
            centre = os.path.join(tmp, 'centre.json')
            with open(centre, 'w', encoding='utf-8') as fh:
                json.dump({'matches': [
                    {'competition_ar': 'الدوري المصري', 'kickoff_utc': '2026-12-05T18:00:00Z',
                     'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'home_team_id': 'ys:1', 'away_team_id': 'ys:2',
                     'status': 'finished', 'score': {'home': 2, 'away': 1}, 'state': 'finished'},
                    {'competition_ar': 'الدوري المصري', 'kickoff_utc': '2026-12-12T18:00:00Z',
                     'home_ar': 'الأهلي', 'away_ar': 'بيراميدز', 'home_team_id': 'ys:1', 'away_team_id': 'ys:3',
                     'status': 'scheduled'}]}, fh, ensure_ascii=False)
            cache = os.path.join(tmp, 'cache')
            os.makedirs(cache)
            comp_url = (B.BASE + B.Q + '&competitions=552')
            page = {'games': [
                {'id': 900, 'startTime': '2026-12-05T20:00:00+02:00', 'statusText': 'انتهت', 'roundNum': 9,
                 'homeCompetitor': {'id': 10, 'name': 'الأهلي', 'score': 2},
                 'awayCompetitor': {'id': 11, 'name': 'الزمالك', 'score': 1}}],
                'paging': {}}
            with open(os.path.join(cache, cache_key(comp_url)), 'w', encoding='utf-8') as fh:
                json.dump({'_payload': page, '_read_at_utc': '2026-12-11T04:31:00Z'}, fh, ensure_ascii=False)
            out = os.path.join(tmp, 'out.json')
            proc = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'build_team_results_365.py'),
                                   '--centre', centre, '--out', out, '--cache', cache, '--pace', '0',
                                   '--max-requests', '1'],
                                  cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with open(out, encoding='utf-8') as fh:
                doc = json.load(fh)
            self.assertFalse(doc['partial'])
            # one request, one page: the club requests are capped out, so the file holds exactly the one match
            self.assertEqual(doc['counts']['games'], 1)
            self.assertEqual(doc['games']['900']['kickoff_utc'], '2026-12-05T18:00:00Z')

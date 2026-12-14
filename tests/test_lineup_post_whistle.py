"""A finished fixture gets one bounded second look, and the entry stops freezing at its pre-whistle write.

Owner 2026-12-09 (parent): eight of 2026-12-08's fixtures ended the day with no confirmed XI in lineups_index.json
while four of them had their elevens in the source. The index was not wrong about what it read - it stopped reading
when the fixture left the build window. These tests hold the pass to what it promises: two looks per fixture at
+6h and +24h and never a poll, a sheet written only when both sides are announced with eleven, a state word that
does not claim a read that never happened, and a `checked_at` that is the read's own time.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import lineup_post_whistle as pw  # noqa: E402

UTC = dt.timezone.utc
KO = dt.datetime(2026, 12, 8, 16, 0, tzinfo=UTC)
KEY = '2026-12-08|16:00|ys:101688|ys:101759'


def at(hours):
    return KO + dt.timedelta(hours=hours)


def entry(**kw):
    e = {'lineup_type': 'none', 'file': None, 'kickoff_utc': '2026-12-08T16:00:00+00:00', 'checked_at': '2026-12-07T14:44:13Z'}
    e.update(kw)
    return e


def member(pid, status, position=1):
    return {'id': pid, 'status': 1 if status == 'starting' else 2, 'statusText': status.title(),
            'position': {'id': position}}


def game(status_word, starters=11, bench=2):
    def side_block(name, tid):
        rows = [member(tid * 100 + i, 'starting', 1 if i == 0 else 3) for i in range(starters)]
        rows += [member(tid * 100 + 50 + i, 'substitute', 3) for i in range(bench)]
        members = [{'id': r['id'], 'name': '%s %d' % (name, r['id']), 'athleteId': r['id'],
                    'imageVersion': 1, 'jerseyNumber': 9} for r in rows]
        return ({'id': tid, 'name': name, 'lineups': {'status': status_word, 'formation': '4-2-3-1',
                                                     'hasFieldPositions': True, 'members': rows}}, members)
    home, hm = side_block('الحسين إربد', 101688)
    away, am = side_block('السيب', 101759)
    return {'game': {'id': 4818632, 'members': hm + am, 'homeCompetitor': home, 'awayCompetitor': away}}


class Due(unittest.TestCase):
    def test_nothing_is_due_before_the_six_hour_look(self):
        self.assertIsNone(pw.due_checkpoint(entry(), at(5.9), 26))

    def test_the_six_hour_look_is_due_after_the_whistle(self):
        self.assertEqual(pw.due_checkpoint(entry(), at(6.1), 26), 6)

    def test_a_taken_checkpoint_is_not_taken_twice(self):
        e = entry(post_whistle_checks=[{'at_h': 6, 'at': '2026-12-08T22:05:00Z', 'outcome': 'none'}])
        self.assertIsNone(pw.due_checkpoint(e, at(7), 26))
        self.assertEqual(pw.due_checkpoint(e, at(24.5), 26), 24)

    def test_both_looks_taken_is_done_whatever_the_state_says(self):
        e = entry(post_whistle_checks=[{'at_h': 6}, {'at_h': 24}])
        self.assertIsNone(pw.due_checkpoint(e, at(25), 26))

    def test_a_standard_entry_is_never_looked_at_again(self):
        self.assertIsNone(pw.due_checkpoint(entry(lineup_type='standard', file='lineups/x.json'), at(7), 26))

    def test_a_read_error_is_not_a_timing_question(self):
        self.assertIsNone(pw.due_checkpoint(entry(lineup_type='read_error'), at(7), 26))

    def test_a_fixture_older_than_the_lookback_is_left_alone(self):
        self.assertIsNone(pw.due_checkpoint(entry(), at(30), 26))

    def test_an_entry_written_by_the_old_word_is_still_open(self):
        self.assertEqual(pw.due_checkpoint(entry(lineup_type='unavailable'), at(7), 26), 6)

    def test_an_entry_with_no_kickoff_takes_it_from_the_centre_row(self):
        # the five entries the index seeds with "no XI published yet, nothing read" carry no kickoff at all; the
        # centre row is the only place the whistle time exists, and skipping them is skipping the complaint
        e = entry(kickoff_utc=None)
        self.assertIsNone(pw.due_checkpoint(e, at(7), 26))
        row = {'kickoff_utc': '2026-12-08T16:00:00+00:00'}
        self.assertEqual(pw.due_checkpoint(e, at(7), 26, row), 6)

    def test_no_kickoff_anywhere_is_not_a_timing_question(self):
        self.assertIsNone(pw.due_checkpoint(entry(kickoff_utc=None), at(7), 26, {}))


class Looks(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        os.makedirs(os.path.join(self.d, 'lineups'))
        self.index_path = os.path.join(self.d, 'lineups_index.json')
        self.centre_path = os.path.join(self.d, 'match_center.json')
        self.lineups_dir = os.path.join(self.d, 'lineups')
        json.dump({'matches': {KEY: entry()}}, open(self.index_path, 'w'))
        json.dump({'matches': [{'match_key': KEY, 'home_ar': 'الحسين إربد', 'away_ar': 'السيب',
                                'kickoff_utc': '2026-12-08T16:00:00+00:00', 'home_team_id': 101688,
                                'away_team_id': 101759, 'competition_ar': 'دوري أبطال آسيا 2'}]},
                  open(self.centre_path, 'w'), ensure_ascii=False)
        self.saved = (pw.bel.resolve, pw.b365.get_json)

    def tearDown(self):
        pw.bel.resolve, pw.b365.get_json = self.saved

    def run_pass(self, payload, now_hours=7, write=True, gid=4818632):
        def fake_get_json(url, key, refresh=False):
            if '/game/' in url:
                return payload
            return {'games': [{'id': gid, 'homeCompetitor': {'id': 101688, 'name': 'الحسين إربد'},
                               'awayCompetitor': {'id': 101759, 'name': 'السيب'}}]}
        pw.b365.get_json = fake_get_json
        # the fixture-to-game matcher is its own tested unit (tests/test_fixture_match.py); this file is about what
        # the pass does once a game is in hand
        pw.bel.resolve = lambda row, games, cross: (games[0], 'stub') if games else (None, 'no game')
        argv = ['--index', self.index_path, '--centre', self.centre_path, '--lineups', self.lineups_dir,
                '--now', at(now_hours).isoformat()]
        if write:
            argv.append('--write')
        pw.main(argv)
        return json.load(open(self.index_path))['matches'][KEY]

    def test_an_announced_eleven_becomes_a_standard_entry_with_a_file(self):
        e = self.run_pass(game('مؤكد'))
        self.assertEqual(e['lineup_type'], 'standard')
        self.assertTrue(e['file'].endswith('.json'))
        doc = json.load(open(os.path.join(self.d, e['file'])))
        self.assertEqual(len(doc['home']['starters']), 11)
        self.assertEqual(len(doc['away']['starters']), 11)
        self.assertTrue(all(p.get('photo') for p in doc['home']['starters']))
        self.assertEqual(doc['home']['team_name_ar'], 'الحسين إربد')
        self.assertEqual(doc['away']['team_name_ar'], 'السيب')
        self.assertEqual(e['post_whistle_checks'][-1]['at_h'], 6)

    def test_the_checked_at_is_the_reads_own_time(self):
        e = self.run_pass(game('مؤكد'), now_hours=7)
        self.assertEqual(e['checked_at'], pw.iso(at(7)))
        self.assertNotEqual(e['checked_at'], '2026-12-07T14:44:13Z')

    def test_an_expected_eleven_is_a_prediction_and_never_a_sheet(self):
        e = self.run_pass(game('ليس مؤكد'))
        self.assertEqual(e['lineup_type'], 'predicted')
        self.assertIsNone(e['file'])
        self.assertFalse(os.path.exists(os.path.join(self.lineups_dir, 'x.json')))

    def test_a_source_that_carries_the_match_and_no_xi_says_so(self):
        payload = {'game': {'id': 4818632, 'members': [], 'homeCompetitor': {'id': 1, 'name': 'أ'},
                            'awayCompetitor': {'id': 2, 'name': 'ب'}}}
        e = self.run_pass(payload)
        self.assertEqual(e['lineup_type'], 'none')
        self.assertIn('no XI', e['note'])

    def test_a_fixture_the_source_does_not_carry_is_not_covered_not_unavailable(self):
        def fake_get_json(url, key, refresh=False):
            return {'games': []}
        pw.b365.get_json = fake_get_json
        pw.main(['--index', self.index_path, '--centre', self.centre_path, '--lineups', self.lineups_dir,
                 '--now', at(7).isoformat(), '--write'])
        e = json.load(open(self.index_path))['matches'][KEY]
        self.assertEqual(e['lineup_type'], 'not_covered')
        self.assertIsNone(e['file'])
        self.assertEqual(e['post_whistle_checks'][-1]['at_h'], 6)

    def test_a_failed_read_leaves_the_entry_exactly_as_it_was(self):
        def boom(url, key, refresh=False):
            if '/game/' in url:
                raise pw.b365.FetchFailed(503, url)
            return {'games': [{'id': 4818632}]}
        pw.b365.get_json = boom
        pw.bel.resolve = lambda row, games, cross: (games[0], 'stub')
        pw.main(['--index', self.index_path, '--centre', self.centre_path, '--lineups', self.lineups_dir,
                 '--now', at(7).isoformat(), '--write'])
        e = json.load(open(self.index_path))['matches'][KEY]
        self.assertEqual(e['lineup_type'], 'none')
        self.assertEqual(e['checked_at'], '2026-12-07T14:44:13Z')
        self.assertEqual(e['post_whistle_checks'][-1]['outcome'], 'failed')

    def test_a_dry_run_reads_and_writes_nothing(self):
        e = self.run_pass(game('مؤكد'), write=False)
        self.assertEqual(e['lineup_type'], 'none')
        self.assertNotIn('post_whistle_checks', e)
        self.assertEqual(os.listdir(self.lineups_dir), [])

    def test_the_second_look_is_the_one_that_sees_a_late_sheet(self):
        # +7h: the source has no XI yet. +24.5h: it has one. The entry must be readable at both, and the second
        # look is the only reason the sheet is ever seen.
        self.run_pass({'game': {'id': 4818632, 'members': [], 'homeCompetitor': {'id': 1, 'name': 'أ'},
                                'awayCompetitor': {'id': 2, 'name': 'ب'}}})
        e = self.run_pass(game('مؤكد'), now_hours=24.5)
        self.assertEqual(e['lineup_type'], 'standard')
        self.assertEqual([c['at_h'] for c in e['post_whistle_checks']], [6, 24])


if __name__ == '__main__':
    unittest.main()

"""The worker needs two fields from the centre, so the file it parses carries two fields.

Owner 2026-12-14 (parent 09:48 Cairo): `match_center.json` passed the worker's own parse limit (9,061,986 bytes
against `MC_MAX_BYTES = 8*1024*1024` at worker.js:2722), and every route that needs the centre overlay is served
without it. The bundle reads the parsed centre for exactly two things - `generated_utc`, and `matches[].legacy_keys`
for the legacy half of the key bridge - so a slim file is enough, and the limit does not have to move.
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bcs', os.path.join(ROOT, 'scripts', 'build_center_slim.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load()


ROW_FIELDS = frozenset({
    'match_key', 'legacy_keys', 'status', 'kickoff_utc', 'score', 'status_as_of', 'updated_at',
    'score_verified', 'score_note_ar', 'home_ar', 'away_ar', 'team_name_provenance',
    'minute', 'home_team_id', 'away_team_id', 'score_home', 'score_away', 'scorers',
    'competition_ar', 'channel_ar', 'channel_alt', 'channel_others', 'channel_app', 'channel_state',
    'commentator_ar', 'stadium_ar', 'referee_ar', 'round_ar', 'round_source', 'goals_state',
    # 2026-12-19 (parent 19:41 EET): the state says the list is short; these say by how many and what was held
    # back, and whether the row's two score fields disagree.
    'goals_missing', 'goals_withheld', 'score_used', 'score_fields_disagree'})

class TheWorkerReadsASlimCentre(unittest.TestCase):
    def test_only_the_fields_the_worker_reads_are_kept(self):
        doc = {'schema': 1, 'generated_utc': '2026-12-14T07:43:19Z', 'updated_at': '2026-12-14T07:40:00Z',
               'matches': [{'match_key': 'a|b|ys:1|ys:2', 'legacy_keys': ['old-1', 'old-2'],
                            'scorers': {'home': [{'player': 'x'}]},
                            'score': {'home': 1, 'away': 0, 'as_of': '2026-12-14T07:00:00Z',
                                      'verified_url': 'https://example.invalid/game'},
                            'status': 'finished', 'kickoff_utc': '2026-12-14T06:00:00Z',
                            'status_as_of': '2026-12-14T07:00:00Z', 'updated_at': '2026-12-14T07:00:00Z'}]}
        out = B.slim(doc)
        self.assertEqual(out['generated_utc'], '2026-12-14T07:43:19Z')
        self.assertEqual(out['updated_at'], '2026-12-14T07:40:00Z')
        # 2026-12-16 (parent 10:37 Cairo): the row now carries the 21 fields the app parses, not the 12 the worker
        # reads. `scorers` is one of them, so it is COPIED here now - the line that used to assert it was absent
        # stated the old decision, not a rule about this file. The score still keeps its numbers and its as_of and
        # not its url: the projection copies a field, it never reshapes the value.
        self.assertEqual(out['matches'], [{'match_key': 'a|b|ys:1|ys:2', 'legacy_keys': ['old-1', 'old-2'],
                                           'status': 'finished', 'kickoff_utc': '2026-12-14T06:00:00Z',
                                           'score': {'home': 1, 'away': 0, 'as_of': '2026-12-14T07:00:00Z'},
                                           'status_as_of': '2026-12-14T07:00:00Z',
                                           'updated_at': '2026-12-14T07:00:00Z',
                                           'score_verified': None, 'score_note_ar': None,
                                           'home_ar': None, 'away_ar': None,
                                           'team_name_provenance': None,
                                           'scorers': {'home': [{'player': 'x'}]},
                                           'minute': None, 'home_team_id': None, 'away_team_id': None,
                                           'score_home': None, 'score_away': None,
                                           'competition_ar': None, 'channel_ar': None, 'channel_alt': None,
                                           'channel_others': None, 'channel_app': None, 'channel_state': None,
                                           'commentator_ar': None,
                                           'stadium_ar': None, 'referee_ar': None, 'round_ar': None,
                                           'round_source': None,
                                           'goals_state': None, 'goals_missing': None, 'goals_withheld': None,
                                           'score_used': None, 'score_fields_disagree': None}])
        self.assertNotIn('verified_url', json.dumps(out), 'the score keeps its numbers and its as_of, not its url')

    def test_the_two_names_the_app_parses_off_this_route_are_on_the_row(self):
        # 2026-12-16 (parent 09:52 Cairo): the app reads its match list from the route this file serves and parses
        # `home_ar` / `away_ar` off every row. The served file carried neither: 872 rows, 0 names, so the names on
        # the screen came from the app's own snapshot and a name fixed in the centre never arrived.
        out = B.slim({'matches': [{'match_key': 'k', 'home_ar': 'الأهلي المصري', 'away_ar': 'بريميرو دي اوجوستو',
                                   'team_name_provenance': {'source': 'mixed'}}]})
        self.assertEqual(out['matches'][0]['home_ar'], 'الأهلي المصري')
        self.assertEqual(out['matches'][0]['away_ar'], 'بريميرو دي اوجوستو')
        self.assertEqual(out['matches'][0]['team_name_provenance'], {'source': 'mixed'})

    def test_a_match_with_no_key_is_skipped_rather_than_written_without_one(self):
        out = B.slim({'matches': [{'legacy_keys': ['x']}, {'match_key': 'k'}]})
        self.assertEqual([m['match_key'] for m in out['matches']], ['k'])

    def test_a_match_with_no_legacy_keys_still_gets_an_empty_list(self):
        out = B.slim({'matches': [{'match_key': 'k'}]})
        self.assertEqual(out['matches'][0]['legacy_keys'], [])

    def test_the_slim_file_is_smaller_than_the_parse_limit_by_a_wide_margin(self):
        path = os.path.join(ROOT, 'match_center.slim.json')
        if not os.path.exists(path):
            self.skipTest('no slim file written yet')
        size = os.path.getsize(path)
        self.assertLess(size, 8 * 1024 * 1024, 'the slim file must fit the worker limit')
        # 2026-12-16: the two names and their provenance are on the row now - measured 582,933 bytes, 4.8% of the
        # centre. Still far under the parse limit this file exists to stay inside.
        self.assertLess(size, 2 * 1024 * 1024, 'measured 582,933 bytes on 2026-12-16; a megabyte means a field crept in')

    def test_every_row_carries_exactly_the_fields_the_worker_reads(self):
        path = os.path.join(ROOT, 'match_center.slim.json')
        if not os.path.exists(path):
            self.skipTest('no slim file written yet')
        d = json.load(open(path, encoding='utf-8'))
        self.assertTrue(d['matches'])
        # 2026-12-16 (parent 10:37 and 11:03 Cairo): the row carries the 21 fields the app parses and the 5 the
        # worker already read, plus `goals_state` so a finished row with a score and no goal list says why.
        want = ROW_FIELDS
        for m in d['matches']:
            self.assertEqual(set(m), want, m.get('match_key'))

    def test_the_derived_centre_can_still_read_a_score_off_the_slim_file(self):
        """2026-12-14 (parent 10:57 Cairo): the served /match_center.json was 859 rows of match_key and legacy_keys,
        because derivedCentre() builds from the same parsed document the bridges use. A centre row without a score is
        a document the app cannot draw, so the slim file carries the four fields that route reads."""
        path = os.path.join(ROOT, 'match_center.slim.json')
        if not os.path.exists(path):
            self.skipTest('no slim file written yet')
        d = json.load(open(path, encoding='utf-8'))
        finished = [m for m in d['matches'] if m.get('status') == 'finished']
        self.assertTrue(finished, 'the slim file has finished rows')
        with_score = [m for m in finished if isinstance((m.get('score') or {}).get('home'), int)]
        self.assertTrue(with_score, 'a finished row in the slim file carries a score')
        m = with_score[0]
        self.assertIsInstance(m['score']['away'], int)
        self.assertTrue(m.get('kickoff_utc'), 'and the kickoff the overlay compares ticks against')

    def test_the_slim_file_carries_the_centres_read_stamp_and_never_makes_one(self):
        """2026-12-14 (parent 13:31 Cairo): the worker serves /match_center.json out of the slim file, so the read
        stamp has to be in it. Copied from the centre, never invented: a slim copy with a stamp of its own would look
        fresher than the file it came from, which is the fault this file was written to avoid."""
        out = B.slim({'generated_utc': '2026-12-14T11:07:16Z', 'last_read_at': '2026-12-14T11:07:03Z',
                      'updated_at': '2026-12-14T11:07:16Z', 'matches': [{'match_key': 'k'}]})
        self.assertEqual(out['last_read_at'], '2026-12-14T11:07:03Z',
                         'the read stamp is the centre\'s own, not the build clock')
        self.assertNotEqual(out['last_read_at'], out['updated_at'],
                            'the read stamp is not the write stamp written twice')
        no_stamp = B.slim({'generated_utc': '2026-12-14T11:07:16Z', 'updated_at': '2026-12-14T11:07:16Z',
                           'matches': [{'match_key': 'k'}]})
        self.assertNotIn('last_read_at', no_stamp,
                         'a centre with no read stamp gets no read stamp on the route that serves it')

    def test_the_stamp_is_a_document_key_and_the_row_shape_does_not_move(self):
        """The worker reports `x-centre-shape-keys` as the key count of a ROW. Adding a document-level stamp must
        not change it.

        2026-12-17 (parent 16:41 EET): this pinned the number 27, and the builder had grown to 29 - `channel_app`
        and `channel_state` arrived with the channel listing work. A pinned number is a sample: it said "something
        moved" without saying what, and it made the test fail on the file instead of on the rule. The rule is the
        names, so the names are written once above as ROW_FIELDS and the count is derived from them here."""
        out = B.slim({'generated_utc': '2026-12-14T11:07:16Z', 'last_read_at': '2026-12-14T11:07:03Z',
                      'matches': [{'match_key': 'k', 'status': 'finished'}]})
        self.assertEqual(set(out['matches'][0]), ROW_FIELDS, sorted(out['matches'][0]))
        self.assertEqual(len(out['matches'][0]), len(ROW_FIELDS), 'the count is the names, not a number typed here')
        self.assertNotIn('last_read_at', out['matches'][0], 'the stamp is on the document, not on every row')


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TheWrittenFileIsChecked(unittest.TestCase):
    """Owner 2026-12-19 (parent 20:03 EET): the check belongs on the output, not on a row built in a test.

    Measured that evening on the served /match_center.json: goals_state on 926 rows and goals_missing,
    goals_withheld, score_used and score_fields_disagree on 0. The builder had all four and the file had none.
    """

    def _write(self, rows):
        import json, tempfile
        path = os.path.join(tempfile.mkdtemp(), 'slim.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'matches': rows}, f, ensure_ascii=False)
        return path

    def test_a_complete_file_passes_and_reports_its_row_count(self):
        row = {f: None for f in B.CARD_FIELDS}
        self.assertEqual(B.check_the_written_file(self._write([row])), 1)

    def test_a_file_missing_a_field_the_card_reads_is_refused_by_name(self):
        row = {f: None for f in B.CARD_FIELDS if f != 'goals_missing'}
        with self.assertRaises(SystemExit) as caught:
            B.check_the_written_file(self._write([row]))
        self.assertIn('goals_missing', str(caught.exception))

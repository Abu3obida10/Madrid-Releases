#!/usr/bin/env python3
"""A forbidden source in match_stats.json is recorded, not erased - and the gate can see the shape it is written in.

Owner 2026-12-11 (parent): "إحنا بنسجّل، مش بنمسح". Erasing would take the stats card from 18 keys to 3, which is an
incident and not a repair; recording keeps the number on the screen and puts the refused page beside it where a reader
can find it. And the gate has to judge the shape this file actually uses (`sources[].url`), not only `_provenance`,
because that narrow walk is why 4,913 references went ten hours without a line in health.json.

Measured on the published file at ce430263: 4,913 values, 2,333 meetings in 315 rows with no source field at all.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import build_match_stats as bms  # noqa: E402
import publish_guard as pg  # noqa: E402
import validate_feeds as V  # noqa: E402


def a_document():
    return {
        'sources': {
            'FotMob': 'https://www.fotmob.com/match/{fotmob_match_id} (page data stats.Periods.All)',
            'YSscores': 'https://www.ysscores.com/ar/match/{id}/ (stats block)',
        },
        'matches': [
            {
                'match_key': '2026-11-29|01:30|ys:1|ys:2',
                'stats': [
                    {'key': 'possession', 'home': 34, 'away': 66, 'sources': [
                        {'source': 'FotMob', 'url': 'https://www.fotmob.com/match/6580844',
                         'read_at_utc': '2026-12-04T07:04:52Z', 'home': 34, 'away': 66},
                        {'source': 'YSscores', 'url': 'https://www.ysscores.com/ar/match/6580844/x',
                         'read_at_utc': '2026-12-04T07:04:53Z', 'home': '34%', 'away': '66%'},
                    ]},
                ],
                'teamInfo': {
                    'home': {'team_id': '10283', 'name': 'بالميراس',
                             'source_url': 'https://www.fotmob.com/teams/10283/overview/x'},
                    'away': {'team_id': '9', 'name': 'الأهلي',
                             'source_url': 'https://www.ysscores.com/ar/team/9'},
                },
                'h2h': {'meetings': [
                    {'dateUtc': '2026-11-24T01:20:00.000Z', 'home': 'أ', 'away': 'ب',
                     'homeGoals': 3, 'awayGoals': 2},
                    {'dateUtc': '2026-05-14T00:30:00.000Z', 'home': 'ب', 'away': 'أ',
                     'homeGoals': 2, 'awayGoals': 1, 'source': 'match_page'},
                ]},
            },
        ],
    }


def _ref_path(url):
    """The path with the host cut off: what the record keeps instead of the url."""
    return '/' + url.split('://', 1)[1].split('/', 1)[1]


class TheValueStaysAndThePageIsRecorded(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_the_number_is_still_there_after_the_recording(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        entry = doc['matches'][0]['stats'][0]
        self.assertEqual(entry['home'], 34)
        self.assertEqual(entry['away'], 66)

    def test_the_refused_page_is_recorded_beside_it_not_deleted(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        src = doc['matches'][0]['stats'][0]['sources'][0]
        self.assertEqual(src['source'], pg.NOT_PERMITTED_SOURCE)
        self.assertEqual(src['url'], pg.NOT_PERMITTED_SOURCE)
        self.assertEqual(src['value_source_banned_was']['was'], _ref_path('https://www.fotmob.com/match/6580844'))
        self.assertEqual(src['value_source_banned_host'], 'www.fotmob.com')
        self.assertEqual(src['source_name_was'], 'FotMob')

    def test_a_permitted_source_is_not_touched(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        src = doc['matches'][0]['stats'][0]['sources'][1]
        self.assertEqual(src['source'], 'YSscores')
        self.assertTrue(src['url'].startswith('https://www.ysscores.com/'))

    def test_every_shape_this_file_keeps_its_pages_in_is_covered(self):
        doc = a_document()
        moved = bms.a_forbidden_source_is_recorded_not_erased(doc)
        # one in stats[].sources[].url, one in teamInfo.home.source_url, one legend entry
        self.assertEqual(moved, 3)
        self.assertEqual(doc['matches'][0]['teamInfo']['home']['source_url'], pg.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['sources']['FotMob'], pg.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['sources_banned_was']['FotMob'],
                         'https://www.fotmob.com/match/{fotmob_match_id} (page data stats.Periods.All)')
        self.assertTrue(doc['sources']['YSscores'].startswith('https://www.ysscores.com/'))

    def test_nothing_banned_survives_as_a_live_reference(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        left = [h for h in pg.find_banned_sources(doc)
                if not h['path'].endswith('value_source_banned_was')
                and not h['path'].startswith('sources_banned_was')]
        self.assertEqual(left, [])


class AMeetingSaysWhenItHasNoSource(unittest.TestCase):
    def test_a_meeting_without_a_source_is_marked_unrecorded(self):
        doc = a_document()
        marked = bms.every_meeting_says_where_it_came_from(doc)
        self.assertEqual(marked, 1)
        meetings = doc['matches'][0]['h2h']['meetings']
        self.assertEqual(meetings[0]['source'], 'unrecorded')

    def test_a_meeting_that_names_its_page_keeps_it(self):
        doc = a_document()
        bms.every_meeting_says_where_it_came_from(doc)
        self.assertEqual(doc['matches'][0]['h2h']['meetings'][1]['source'], 'match_page')

    def test_running_twice_marks_nothing_new(self):
        doc = a_document()
        bms.every_meeting_says_where_it_came_from(doc)
        self.assertEqual(bms.every_meeting_says_where_it_came_from(doc), 0)


class TheGateReadsTheShapeThisFileUses(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_a_recorded_file_is_judged_on_sources_url(self):
        rows = [('k', {'stats': [{'sources': [
            {'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1'}]}]})]
        res = {'errors': [], 'warnings': []}
        V.check_source_banned(res, rows, {'file_name': 'match_stats.json'})
        self.assertEqual(len(res['errors']), 1)
        self.assertIn('stats[0].sources[0].url', res['errors'][0]['detail'])

    def test_a_file_off_the_list_keeps_the_narrow_walk(self):
        rows = [('k', {'stats': [{'sources': [
            {'source': 'FotMob', 'url': 'https://www.fotmob.com/match/1'}]}]})]
        res = {'errors': [], 'warnings': []}
        V.check_source_banned(res, rows, {'file_name': 'match_h2h.json'})
        self.assertEqual(res['errors'], [])

    def test_a_provenance_claim_still_blocks_everywhere(self):
        rows = [('k', {'referee_latin_provenance': {
            'source_url': 'https://www.fotmob.com/match/1'}})]
        res = {'errors': [], 'warnings': []}
        V.check_source_banned(res, rows, {'file_name': 'match_center.json'})
        self.assertEqual(len(res['errors']), 1)

    def test_the_recorded_answer_is_not_counted_as_the_defect(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        rows = [(r['match_key'], r) for r in doc['matches']]
        res = {'errors': [], 'warnings': []}
        V.check_source_banned(res, rows, {'file_name': 'match_stats.json'})
        self.assertEqual(res['errors'], [])

    def test_the_recording_is_counted_one_per_value(self):
        doc = a_document()
        bms.a_forbidden_source_is_recorded_not_erased(doc)
        res = {'errors': [], 'warnings': []}
        V.check_not_permitted_source_recorded(res, [], {'doc': doc})
        self.assertEqual(res['warnings'][0]['check'], 'not_permitted_source')
        self.assertEqual(res['warnings'][0]['count'], 3)


class TheHoleIsCountedOnTheFilesTheAppReads(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_only_read_files_are_counted_as_the_number_to_clear(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            # live_ticks.json is a file the app reads and is not in RECORDED_FILES. match_center.json was the
            # fixture here until it was recorded (2026-12-11), and a recorded file is skipped by the counter -
            # so the warning disappeared and this test fell over on warnings[0] instead of failing.
            with open(os.path.join(d, 'live_ticks.json'), 'w', encoding='utf-8') as f:
                json.dump({'matches': [{'referee_latin_provenance': {
                    'source_url': 'https://www.fotmob.com/match/1'}}]}, f)
            with open(os.path.join(d, 'match_h2h.json'), 'w', encoding='utf-8') as f:
                json.dump({'fixtures': [{'source_url': 'https://www.fotmob.com/match/2'}]}, f)
            with open(os.path.join(d, 'team_crests.json'), 'w', encoding='utf-8') as f:
                json.dump({'teams': [{'crest': 'https://images.fotmob.com/logo/1.png'}]}, f)
            res = V.check_banned_source_coverage(d)
        if not res['warnings']:
            self.fail('no unrecorded-file warning at all: the counter found nothing to report over three files '
                      'that carry a forbidden host, so the number this guard exists to print has gone silent')
        warning = res['warnings'][0]
        self.assertEqual(warning['check'], 'not_permitted_source_unrecorded_files')
        # live_ticks.json is read by the app; match_h2h.json is read by nothing; team_crests.json is images only.
        self.assertEqual(warning['count'], 1)
        self.assertEqual(warning['sample'], ['live_ticks.json'])
        self.assertIn('2 of 3 published file(s)', warning['detail'])
        self.assertIn('1 carry image urls only', warning['detail'])


if __name__ == '__main__':
    unittest.main()

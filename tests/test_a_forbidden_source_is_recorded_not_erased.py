"""A reference to a page we may not read is recorded on the row, not erased and not left standing.

Owner 2026-12-11 (parent): "النضف بيقول إن القيمة كانت من مصدر مش مسموح - مش بيشيلها في صمت." The centre's write
path records the shape (`publish_guard.scrub_provenance_banned_sources`) and the gate reads it back there. The
per-match documents carried the same shape and nothing recorded it: measured on the served tree at 2026-12-11T01:31Z,
51,954 references to `www.fotmob.com` across 1,174 of 1,447 documents, 44,320 of them the only witness the value has.

Three rules, all here:
  * a claim's reference becomes `not_permitted_source`, and what it held stays in `value_source_banned_was` with
    `value_source_banned_host` - erasing it would leave the file claiming the value has no source at all;
  * an image the app draws is left alone: blanking every photograph and crest is the worse defect and the gate has a
    name for it;
  * the record itself holds a forbidden url, so the record is not a claim - reading it as one makes the record the
    defect, and a second run would then have nothing to do but fail.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as b  # noqa: E402
import publish_guard  # noqa: E402

FOTMOB = 'https://www.fotmob.com/match/6580844'
PHOTO = 'https://images.fotmob.com/image_resources/playerimages/664962.png'
PERMITTED = 'https://webws.365scores.com/web/game/?gameId=4735180'


def a_document():
    return {
        'match_key': '2026-11-29|01:30|ys:867280|ys:1427963',
        'venue': {'name_latin': 'BMO Stadium',
                  'provenance': {'name_latin': {'source': 'FotMob match page', 'source_url': FOTMOB,
                                                'read_at_utc': '2026-12-06T21:24:26Z'}},
                  'sources': [{'source': 'FotMob match page', 'source_url': FOTMOB}]},
        'referee': {'name_latin': 'Víctor Rivas',
                    'provenance': {'name_latin': {'source_url': FOTMOB}}},
        'stats': {'rows': [{'key': 'possession', 'sources': [{'url': FOTMOB, 'kind': 'match_page'},
                                                             {'url': PERMITTED, 'kind': 'match_page'}]}]},
        'players': {'home': {'stars': [{'name': 'X', 'photo': PHOTO, 'source_url': FOTMOB}]}},
        'teams': {'home': {'crest': 'https://imgs.ysscores.com/teams/64/4571691410080.png'}},
    }


def _ref_path(url):
    """The path with the host cut off: what the record keeps instead of the url."""
    return '/' + url.split('://', 1)[1].split('/', 1)[1]


class AForbiddenSourceIsRecordedNotErased(unittest.TestCase):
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

    def test_a_claim_becomes_not_permitted_and_keeps_what_it_held(self):
        doc = a_document()
        moved = b.a_forbidden_source_is_recorded_not_erased(doc)
        prov = doc['venue']['provenance']['name_latin']
        self.assertEqual(prov['source_url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(prov['value_source_banned_was']['was'], _ref_path(FOTMOB))
        self.assertEqual(prov['value_source_banned_host'], 'www.fotmob.com')
        # the value itself is untouched: this records the witness, it does not withdraw the value
        self.assertEqual(doc['venue']['name_latin'], 'BMO Stadium')
        self.assertEqual(len(moved), 5)

    def test_every_shape_is_reached_not_only_a_provenance_key(self):
        doc = a_document()
        b.a_forbidden_source_is_recorded_not_erased(doc)
        self.assertEqual(doc['venue']['sources'][0]['source_url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['referee']['provenance']['name_latin']['source_url'],
                         publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['stats']['rows'][0]['sources'][0]['url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['players']['home']['stars'][0]['source_url'], publish_guard.NOT_PERMITTED_SOURCE)

    def test_a_permitted_source_is_left_alone(self):
        doc = a_document()
        b.a_forbidden_source_is_recorded_not_erased(doc)
        self.assertEqual(doc['stats']['rows'][0]['sources'][1]['url'], PERMITTED)
        self.assertEqual(doc['teams']['home']['crest'], 'https://imgs.ysscores.com/teams/64/4571691410080.png')

    def test_an_image_the_app_draws_is_not_blanked(self):
        doc = a_document()
        b.a_forbidden_source_is_recorded_not_erased(doc)
        self.assertEqual(doc['players']['home']['stars'][0]['photo'], PHOTO)

    def test_the_centres_scrub_reaches_a_reference_outside_a_provenance_key(self):
        # Measured on the tree at 2026-12-11T03:57Z: two references sat under `kickoff_evidence.fotmob_read.source_url`.
        # The centre's scrub asked only for `_provenance` keys and the gate skips a path that is not one, so neither
        # saw them. A reference is a claim wherever it sits.
        doc = {'matches': [{'kickoff_evidence': {'fotmob_read': {'source_url': FOTMOB,
                                                                 'read_at_utc': '2026-12-08T04:31:00Z'}}}]}
        moved = publish_guard.scrub_provenance_banned_sources(doc)
        ev = doc['matches'][0]['kickoff_evidence']['fotmob_read']
        self.assertEqual(ev['source_url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(ev['value_source_banned_was']['was'], _ref_path(FOTMOB))
        self.assertEqual(ev['value_source_banned_host'], 'www.fotmob.com')
        self.assertEqual(len(moved), 1)

    def test_the_centres_scrub_leaves_a_permitted_reference_alone(self):
        doc = {'matches': [{'kickoff_evidence': {'fotmob_read': {'source_url': PERMITTED}}}]}
        self.assertEqual(publish_guard.scrub_provenance_banned_sources(doc), [])
        self.assertEqual(doc['matches'][0]['kickoff_evidence']['fotmob_read']['source_url'], PERMITTED)

    def test_nothing_forbidden_survives_the_record(self):
        doc = a_document()
        b.a_forbidden_source_is_recorded_not_erased(doc)
        b.no_forbidden_source_survives_the_record(doc, 'a.json')   # does not raise

    def test_the_record_itself_is_not_read_as_a_claim(self):
        doc = a_document()
        b.a_forbidden_source_is_recorded_not_erased(doc)
        # the record holds the forbidden url on purpose, and a second run must not fail on its own record
        self.assertEqual(b.a_forbidden_source_is_recorded_not_erased(doc), [])
        b.no_forbidden_source_survives_the_record(doc, 'a.json')

    def test_a_shape_the_record_missed_stops_the_write(self):
        doc = a_document()
        with self.assertRaises(publish_guard.BannedSource) as caught:
            b.no_forbidden_source_survives_the_record(doc, 'a.json')
        self.assertIn('a.json', str(caught.exception))
        self.assertIn('www.fotmob.com', str(caught.exception))

    def test_the_predicate_is_the_one_the_write_path_uses(self):
        # not a second opinion about what a banned host is: the same function, so the two cannot drift
        self.assertIs(b.publish_guard.is_banned_source, publish_guard.is_banned_source)
        self.assertTrue(publish_guard.is_banned_source('https://www.fotmob.com/match/1'))
        self.assertFalse(publish_guard.is_banned_source(PERMITTED))


if __name__ == '__main__':
    unittest.main()

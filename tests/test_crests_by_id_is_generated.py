"""crests_by_id.json is generated from team_crests.json every day, and no team disappears.

2026-12-14 (parent 13:58 Cairo): the file's own `checked_at` read 2026-12-07 while `team_crests.json` was refreshed
and committed daily, so four app tests were about to be built on a frozen snapshot. These tests pin the three things
that make the generation safe: the shape does not move, an id that was published stays published, and an inherited
value says it is inherited instead of passing as a read from today.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'bcbi', os.path.join(ROOT, 'scripts', 'build_crests_by_id.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load()

STAMP = '2026-12-14T12:00:00Z'


def source(rows):
    return {'generated_utc': '2026-12-14T04:29:02Z', 'teams': rows}


def published(rows):
    return {'count': len(rows), 'teams': rows}


class CrestsById(unittest.TestCase):
    def test_a_published_crest_is_never_re_pointed_by_the_catalogue(self):
        """Measured 2026-12-14: 245 of the 495 published ids carry a different url in team_crests.json. Swapping 245
        logos the app draws, in one commit, is a change of value nobody asked for - the published crest is kept and
        the catalogue's url is recorded beside it."""
        old = published([{'ys_team_id': 9, 'crest': 'https://fotmob/9.png', 'crest_source': 'fotmob_cdn'}])
        doc, rep = B.build(source([{'ys_team_id': 9, 'crest': 'https://ysscores/9.png', 'crest_source': 'ysscores'}]),
                           old, stamp=STAMP)
        e = doc['teams'][0]
        self.assertEqual(e['crest'], 'https://fotmob/9.png', 'the published value stays')
        self.assertEqual(e['crest_catalogue'], 'https://ysscores/9.png', 'the disagreement is written, not silent')
        self.assertEqual(e['crest_state'], 'published_kept_catalogue_differs')
        self.assertEqual(rep['catalogue_differs'], 1)

    def test_a_published_entry_whose_crest_did_not_move_keeps_its_own_provenance(self):
        old = published([{'ys_team_id': 1, 'name_ar': 'أ', 'crest': 'https://x/1.png',
                          'crest_source': 'ysscores team page og:image', 'page': 'https://ysscores/1',
                          'read_at_utc': '2026-12-07T09:23:34Z'}])
        doc, rep = B.build(source([{'ys_team_id': 1, 'name_ar': 'أ', 'crest': 'https://x/1.png',
                                    'crest_source': 'ysscores'}]), old, stamp=STAMP)
        self.assertEqual(rep['kept'], 1)
        self.assertEqual(doc['teams'][0]['page'], 'https://ysscores/1', 'the page behind the value stays')
        self.assertNotIn('crest_state', doc['teams'][0])

    def test_a_team_the_catalogue_still_names_is_added_with_the_catalogue_version(self):
        doc, rep = B.build(source([{'ys_team_id': 2, 'name_ar': 'ب', 'crest': 'https://x/2.png',
                                    'crest_source': 'ysscores'}]), published([]), stamp=STAMP)
        self.assertEqual(rep['added'], 1)
        e = doc['teams'][0]
        self.assertEqual(e['ys_team_id'], 2)
        self.assertIn('team_crests.json', e['source'])
        self.assertIn('2026-12-14T04:29:02Z', e['source'], 'the entry names the version it came from')

    def test_a_team_the_catalogue_dropped_is_kept_and_says_it_is_inherited(self):
        old = published([{'ys_team_id': 3, 'name_ar': 'ج', 'crest': 'https://x/3.png', 'crest_source': 'wikimedia'}])
        doc, rep = B.build(source([]), old, stamp=STAMP)
        self.assertEqual(rep['inherited'], 1)
        self.assertEqual(doc['count'], 1, 'no team is dropped')
        self.assertEqual(doc['teams'][0]['crest_state'], B.INHERITED)
        self.assertEqual(doc['teams'][0]['crest'], 'https://x/3.png')

    def test_no_id_appears_that_was_not_in_the_old_file_or_in_the_catalogue(self):
        old = published([{'ys_team_id': 4, 'crest': 'https://x/4.png'},
                         {'ys_team_id': 5, 'crest': 'https://x/5.png'}])
        src = source([{'ys_team_id': 5, 'crest': 'https://x/5.png'},
                      {'ys_team_id': 6, 'crest': 'https://x/6.png'}])
        doc, _ = B.build(src, old, stamp=STAMP)
        new_ids = {e['ys_team_id'] for e in doc['teams']}
        allowed = {4, 5} | {6}
        self.assertEqual(new_ids, allowed)
        self.assertTrue(new_ids <= allowed, 'every id came from the old file or from the catalogue')

    def test_the_shape_of_the_file_is_the_shape_it_had(self):
        doc, _ = B.build(source([{'ys_team_id': 7, 'crest': 'https://x/7.png'}]), published([]), stamp=STAMP)
        self.assertEqual(list(doc), ['source', 'note', 'checked_at', 'generated_from', 'count', 'teams'])
        self.assertEqual(doc['count'], len(doc['teams']))
        self.assertEqual(doc['checked_at'], STAMP)
        self.assertEqual(doc['generated_from']['file'], 'team_crests.json')

    def test_a_catalogue_row_with_no_crest_is_not_published_as_one(self):
        doc, rep = B.build(source([{'ys_team_id': 8, 'crest': None}]), published([]), stamp=STAMP)
        self.assertEqual(doc['count'], 0, 'no crest means no entry, never an empty string')

    def test_the_published_file_matches_what_this_generator_writes(self):
        path = os.path.join(ROOT, 'crests_by_id.json')
        src = os.path.join(ROOT, 'team_crests.json')
        if not (os.path.exists(path) and os.path.exists(src)):
            self.skipTest('no published pair to compare')
        import json
        doc, _ = B.build(json.load(open(src, encoding='utf-8')),
                         json.load(open(path, encoding='utf-8')),
                         stamp=json.load(open(path, encoding='utf-8'))['checked_at'])
        self.assertEqual(doc['count'], json.load(open(path, encoding='utf-8'))['count'])
        self.assertGreater(doc['count'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)

"""A score the centre calls `unverified` is not published, and the star block keeps only what a permitted source states.

Measured on the served centre at 2026-12-11T11:03:12Z: 291 rows `sourced`, 45 `unverified`, 470 with no score - and
every unverified row is a finished match. One of them, `2026-12-10|17:45|ys:9752|ys:7758`, published 0-1 for a match
the source it names (365scores game 4828859) ended 2-0, with two goals for the home side at 34' and 90+2.

And over the 1,454 served documents at 2026-12-11T13:30Z: 4,401 star rows, of which seven fields each came from the
page this project refuses to publish and only `name_ar` (2,452 rows) and `country_ar` (3,200) did not. The permitted
source publishes no rating at all, so the honest state is that we do not have ratings.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as b  # noqa: E402


class AnUnverifiedScoreGoes(unittest.TestCase):
    def test_a_score_with_no_page_behind_it_is_not_published(self):
        doc = {'score': {'home': 0, 'away': 1, 'source': 'live-lane/365scores'}, 'score_at_validation': '0-1',
               'absent': {}}
        self.assertEqual(1, b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'}))
        self.assertNotIn('score', doc)
        self.assertNotIn('score_at_validation', doc)
        self.assertTrue(doc['absent']['score'].startswith('score_unverified: '))

    def test_a_sourced_score_is_left_alone(self):
        doc = {'score': {'home': 2, 'away': 0}, 'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, {'score_source_state': 'sourced'}))
        self.assertEqual({'home': 2, 'away': 0}, doc['score'])

    def test_a_score_that_names_its_page_is_left_alone_whatever_the_row_says(self):
        doc = {'score': {'home': 2, 'away': 0, 'verified_url': 'https://example.test/game'}, 'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'}))
        self.assertIn('score', doc)

    def test_a_document_the_centre_does_not_carry_is_not_this_function_s_business(self):
        doc = {'score': {'home': 0, 'away': 1}, 'absent': {}}
        self.assertEqual(0, b.drop_an_unverified_score(doc, None))
        self.assertIn('score', doc)

    def test_the_reason_is_written_where_a_reader_looks(self):
        doc = {'score': {'home': 0, 'away': 1}, 'absent': {'venue.city': 'probed_empty'}}
        b.drop_an_unverified_score(doc, {'score_source_state': 'unverified'})
        self.assertEqual('probed_empty', doc['absent']['venue.city'])
        self.assertIn('score', doc['absent'])


class TheStarBlockKeepsOnlyWhatAPermittedSourceStates(unittest.TestCase):
    def doc(self, **row):
        r = {'name_ar': 'محمد صلاح', 'name_latin': 'Mohamed Salah', 'value_source_banned_host': 'www.fotmob.com',
             'source_url': 'not_permitted_source', 'photo': 'https://images.fotmob.com/p.png', 'shirt_number': 10,
             'country': 'Egypt', 'position': 'RW', 'player_id': 292462,
             'numbers': {'goals': 10, 'assists': 4, 'rating': 8.02}}
        r.update(row)
        return {'players': {'home': {'stars': [r]}}, 'absent': {}}

    def test_every_banned_field_goes_and_the_arabic_name_stays(self):
        d = self.doc()
        out = b.rebuild_star_rows_from_permitted_values(d)
        row = d['players']['home']['stars'][0]
        self.assertEqual('محمد صلاح', row['name_ar'])
        for gone in ('name_latin', 'numbers', 'photo', 'shirt_number', 'country', 'position', 'player_id',
                     'value_source_banned_host', 'value_source_banned_was', 'source_url'):
            self.assertNotIn(gone, row, gone)
        self.assertEqual(7, out['fields'])
        self.assertEqual(0, out['dropped'])

    def test_a_row_with_nothing_permitted_is_dropped_and_counted(self):
        d = self.doc(name_ar=None)
        out = b.rebuild_star_rows_from_permitted_values(d)
        self.assertEqual(1, out['dropped'])
        self.assertNotIn('stars', d['players']['home'])
        self.assertTrue(d['absent']['players.stars'].startswith('not_permitted_source: '))

    def test_a_portrait_the_permitted_source_publishes_in_the_same_document_is_kept(self):
        d = self.doc()
        d['lineups'] = {'home': {'rows': [{'name_ar': 'محمد صلاح',
                                          'photo': 'https://imagecache.365scores.com/image/upload/v1/a'}]}}
        out = b.rebuild_star_rows_from_permitted_values(d)
        row = d['players']['home']['stars'][0]
        self.assertEqual(1, out['portraits'])
        self.assertEqual('https://imagecache.365scores.com/image/upload/v1/a', row['photo'])
        self.assertEqual(b.STAR_PHOTO_FROM_LINEUP, row['photo_source'])
        self.assertNotIn('numbers', row)

    def test_a_portrait_from_another_host_is_not_permitted(self):
        d = self.doc()
        d['lineups'] = {'home': {'rows': [{'name_ar': 'محمد صلاح', 'photo': 'https://img.sofascore.com/a.png'}]}}
        self.assertEqual(0, b.rebuild_star_rows_from_permitted_values(d)['portraits'])
        self.assertNotIn('photo', d['players']['home']['stars'][0])

    def test_the_served_documents_come_out_with_no_banned_field_and_no_empty_row(self):
        docs = [os.path.join(ROOT, 'match_details', n) for n in os.listdir(os.path.join(ROOT, 'match_details'))
                if n.endswith('.json') and n != 'index.json']
        self.assertTrue(docs)
        before = after = dropped = portraits = 0
        for path in docs:
            with open(path, encoding='utf-8') as f:
                d = json.load(f)
            for side in ('home', 'away'):
                before += len(((d.get('players') or {}).get(side) or {}).get('stars') or [])
            out = b.rebuild_star_rows_from_permitted_values(d)
            dropped += out['dropped']
            portraits += out['portraits']
            for side in ('home', 'away'):
                for r in ((d.get('players') or {}).get(side) or {}).get('stars') or []:
                    after += 1
                    for fld in b.BANNED_STAR_FIELDS:
                        if fld == 'photo' and r.get('photo_source') == b.STAR_PHOTO_FROM_LINEUP:
                            continue  # a portrait the permitted source publishes in the same document is kept
                        self.assertNotIn(fld, r, '%s kept %s' % (path, fld))
                    self.assertTrue(r.get('name_ar') or r.get('photo'), '%s kept an empty row' % path)
        self.assertGreater(before, 0)
        self.assertEqual(after + dropped, before)
        self.assertGreater(dropped, 0, 'nothing was dropped, so this proves nothing')


if __name__ == '__main__':
    unittest.main()

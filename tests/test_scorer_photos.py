"""The photo on a scorer row: derived from the athlete id the source gives, never invented, never overwritten.

Owner 2026-12-08 (main): 791 of 825 scorers rows on the served file had no photo while the source was handing us the
athlete id on the same row. These tests pin both ends of the fix: the builder that writes the id now writes the image,
and the builder that merges the three scorer files derives it from the id so the next build fills the file without
waiting for a scorers rebuild.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_league_scorers_ar as A  # noqa: E402
import build_competition_tables as T  # noqa: E402

HAALAND = 65760
CITY = 'مانشستر سيتي'


def table(rows):
    return {'rows': rows}


def a_row(entity, value='12', type_id=1, position=0):
    return {'position': position, 'entity': entity, 'stats': [{'typeId': type_id, 'value': value}]}


class TheBuilderThatWritesTheId(unittest.TestCase):
    def test_the_image_is_built_from_the_athlete_id_the_source_gives(self):
        out = A.rows_of(table([a_row({'id': HAALAND, 'name': 'إيرلينج هالاند', 'competitorId': 110})]),
                        {'110': CITY}, prefer=1)
        self.assertEqual(out[0]['player_365_id'], str(HAALAND))
        self.assertEqual(out[0]['photo'], A.ATHLETE_365 % HAALAND)
        self.assertIn('/v1/Athletes/%d' % HAALAND, out[0]['photo'])
        self.assertIn('imagecache.365scores.com', out[0]['photo'])

    def test_an_entity_with_no_id_gets_no_photo_rather_than_a_guessed_url(self):
        out = A.rows_of(table([a_row({'name': 'بلا رقم', 'competitorId': 110})]), {'110': CITY}, prefer=1)
        self.assertIsNone(out[0]['photo'])
        self.assertEqual(out[0]['player_365_id'], 'None')

    def test_the_row_still_carries_everything_it_carried_before(self):
        out = A.rows_of(table([a_row({'id': HAALAND, 'name': 'إيرلينج هالاند', 'competitorId': 110})]),
                        {'110': CITY}, prefer=1)
        self.assertEqual(set(out[0]), {'rank', 'player_ar', 'player_365_id', 'team_ar', 'photo', 'value'})
        self.assertEqual(out[0]['rank'], 1)
        self.assertEqual(out[0]['team_ar'], CITY)
        self.assertEqual(out[0]['value'], 12)


class TheBuilderThatMergesTheThreeFiles(unittest.TestCase):
    def test_a_365_row_with_an_id_gets_its_photo_without_waiting_for_the_scorers_rebuild(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'إيرلينج هالاند', 'player_365_id': str(HAALAND),
                                'team_ar': CITY, 'value': 12}], '365scores')
        self.assertEqual(rows[0]['photo'], T.ATHLETE_365 % str(HAALAND))

    def test_a_photo_the_row_already_has_is_never_replaced(self):
        fotmob = 'https://images.fotmob.com/image_resources/playerimages/1.png'
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'photo': fotmob, 'player_365_id': str(HAALAND),
                                'team_ar': CITY, 'value': 3}], 'fotmob')
        self.assertEqual(rows[0]['photo'], fotmob)

    def test_a_row_with_neither_a_photo_nor_an_id_stays_without_one(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'team_ar': CITY, 'value': 3}], '365scores')
        self.assertIsNone(rows[0]['photo'])

    def test_a_placeholder_is_not_a_photo(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'team_ar': CITY, 'value': 3,
                                'photo': 'https://imgs.ysscores.com/player/48/no_player.png'}], 'ysscores')
        self.assertIsNone(rows[0]['photo'])

    def test_the_placeholder_rule_does_not_depend_on_case_or_on_the_domain(self):
        for url in ('https://imgs.ysscores.com/player/48/NO_PLAYER.png',
                    'https://cdn.example.com/Placeholder.png',
                    'https://imgs.ysscores.com/player/48/no_player.png?v=2'):
            rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'team_ar': CITY, 'value': 3, 'photo': url}], 'ysscores')
            self.assertIsNone(rows[0]['photo'], url)

    def test_a_real_photo_survives_the_placeholder_rule(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'team_ar': CITY, 'value': 3,
                                'photo': 'https://images.fotmob.com/image_resources/playerimages/1.png'}], 'fotmob')
        self.assertTrue(rows[0]['photo'].startswith('https://images.fotmob.com/'))

    def test_the_derived_athlete_photo_is_not_treated_as_a_placeholder(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'player_365_id': str(HAALAND),
                                'team_ar': CITY, 'value': 3}], '365scores')
        self.assertEqual(rows[0]['photo'], T.ATHLETE_365 % str(HAALAND))

    def test_the_merged_row_shape_does_not_change_for_the_files_that_read_it(self):
        rows = T.scorers_rows([{'rank': 1, 'player_ar': 'x', 'player_365_id': str(HAALAND),
                                'team_ar': CITY, 'value': 3}], '365scores')
        self.assertEqual(set(rows[0]),
                         {'rank', 'player_ar', 'player_en', 'team_ar', 'value', 'penalties', 'matches',
                          'photo', 'source', 'status',
                          # 2026-12-12: the identity the photo path already held, now written as a field
                          'player_id', 'player_id_source'})


if __name__ == '__main__':
    unittest.main()

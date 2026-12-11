"""A star row's Arabic name is a spelling borrowed from the map, labelled, and never an identity.

Owner 2026-12-11 (parent): what crosses this join is the Arabic rendering of a Latin string and nothing else -
`محمد صلاح` is the correct Arabic for "Mohamed Salah" whichever Salah the row belongs to. The identity-bearing thing
was the numbers, and those come off the row's own page. So a name match is allowed and says it was a name match, and
an id match wins when one exists.

The two id spaces do not meet: the star rows carry FotMob player ids and the map holds 365 athlete ids (measured:
1,026 star rows, every one with an id, none of them in the map). The id branch is therefore a door that is closed
today and correct the day it opens.

What must never happen is this function supplying a club, a position, a nationality or a shirt number: that would be
a claim about which man the row belongs to, and it would need an id. The last test pins that the numbers still come
off the row.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as B  # noqa: E402

SALAH_LIVERPOOL = {'ar': 'محمد صلاح', 'source': '365scores',
                   'source_url': 'https://webws.365scores.com/web/athletes/?athletes=111',
                   'athlete_id': '111'}
SALAH_OTHER = {'ar': 'صلاح آخر', 'source': '365scores',
               'source_url': 'https://webws.365scores.com/web/athletes/?athletes=222',
               'athlete_id': '222'}
NAMES = ({'Mohamed Salah': SALAH_LIVERPOOL, 'M. Salah': SALAH_OTHER}, {}, {'111': SALAH_LIVERPOOL,
                                                                          '222': SALAH_OTHER})


def page(**extra):
    row = {'name_latin': 'Mohamed Salah', 'player_id': 111, 'goals': 5, 'source_url': 'u'}
    row.update(extra)
    return row


class AStarRowJoinsOnTheAthleteId(unittest.TestCase):
    def test_the_id_wins_over_a_name_that_belongs_to_someone_else(self):
        e = B.player_entry(page(), NAMES, {'source_url': 'u', 'read_at_utc': 't'})
        self.assertEqual(e['name_ar'], 'محمد صلاح')
        self.assertEqual(e['name_ar_matched_by'], 'athlete_id')

    def test_an_id_the_map_does_not_hold_still_borrows_the_spelling_and_labels_it(self):
        """The star rows are exactly this case: an id the map has never seen, and a Latin string it can spell."""
        e = B.player_entry(page(player_id=999), NAMES, {'source_url': 'u'})
        self.assertEqual(e['name_ar'], 'محمد صلاح')
        self.assertEqual(e['name_ar_matched_by'], 'exact_name')

    def test_a_row_with_no_id_matches_on_the_name_and_says_so(self):
        e = B.player_entry(page(player_id=None), NAMES, {'source_url': 'u'})
        self.assertEqual(e['name_ar'], 'محمد صلاح')
        self.assertEqual(e['name_ar_matched_by'], 'exact_name')

    def test_a_row_with_no_id_and_a_name_the_map_does_not_hold_is_left_absent(self):
        e = B.player_entry(page(player_id=None, name_latin='Nobody Known'), NAMES, {'source_url': 'u'})
        self.assertNotIn('name_ar', e)
        self.assertNotIn('name_ar_matched_by', e)

    def test_the_numbers_still_come_off_the_row_it_was_read_from(self):
        e = B.player_entry(page(), NAMES, {'source_url': 'u'})
        self.assertEqual(e['numbers'], {'goals': 5})


if __name__ == '__main__':
    unittest.main()

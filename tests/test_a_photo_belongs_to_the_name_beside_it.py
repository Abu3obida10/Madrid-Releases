"""A photo is published only when the id inside it resolves to the player the row names.

Owner 2026-12-13 (parent): the first rule asked whether the photo came from the same source as the name, and it
withheld 250 photos of 1,130 to fix four. Sources differ over rights, not identity. The question is whether this
photo is this player's, and the id in the URL answers it: the events lane prints that id beside the name its own
source gave, so the id is resolved there and compared with the name on the row after the spellings are folded.

The fold is normalisation, not tolerance: ج/ك, ب/پ, ف/ڤ and ق/ك are one sound written two ways, and after folding the
two names must be equal character for character. A row that only matches after the fold is recorded in
`name_variant`, because two spellings for one player is a fact the name work needs.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402

YS = 'https://imgs.ysscores.com/player/48/621690289075.png'


def events(name):
    return [{'match_key': 'k', 'events': [
        {'type': 'goal', 'minute': 67, 'team': 'home', 'player_ar': name, 'player_photo': YS}]}]


def rec(name, photo=YS, state='single_source_filgoal_only'):
    return {'match_key': 'k', 'scorers': {'home': [{'player': name, 'minute': 67, 'photo': photo,
                                                    'state': state}], 'away': []}}


class APhotoBelongsToTheNameBesideIt(unittest.TestCase):
    def test_an_id_that_names_another_player_withholds_the_photo(self):
        r = rec('توم بيشوف')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('دايو أوباميكانو')), (1, 0, 0))
        row = r['scorers']['home'][0]
        self.assertIsNone(row['photo'])
        self.assertEqual(row['photo_withheld']['photo_id'], '621690289075')
        self.assertEqual(row['photo_withheld']['id_belongs_to'], ['دايو أوباميكانو'])

    def test_the_same_player_keeps_the_photo(self):
        r = rec('دايو أوباميكانو')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('دايو أوباميكانو')), (0, 0, 0))
        self.assertEqual(r['scorers']['home'][0]['photo'], YS)

    def test_one_sound_two_letters_is_one_player_and_is_recorded(self):
        # بيتر كوركيس / بيتر جورجيس: the same player, and the pair is recorded rather than the photo removed.
        r = rec('بيتر كوركيس')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('بيتر جورجيس')), (0, 0, 1))
        row = r['scorers']['home'][0]
        self.assertEqual(row['photo'], YS)
        self.assertEqual(row['name_variant'], {'row': 'بيتر كوركيس', 'photo_id_name': 'بيتر جورجيس'})

    def test_the_hamza_and_the_ta_are_the_same_letter(self):
        r = rec('دايو أوباميكانو')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('دايو اوباميكانو'))[:2], (0, 0))

    def test_an_id_the_lane_never_names_keeps_the_photo_and_says_so(self):
        r = rec('أحمد', 'https://imgs.ysscores.com/player/48/999999.png')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('دايو أوباميكانو')), (0, 1, 0))
        row = r['scorers']['home'][0]
        self.assertTrue(row['photo'])
        self.assertEqual(row['photo_id_state'], 'unresolved')

    def test_a_photo_with_no_id_in_it_is_untouched(self):
        r = rec('أحمد', 'https://example.test/face.png')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], events('دايو أوباميكانو')), (0, 0, 0))
        self.assertEqual(r['scorers']['home'][0]['photo'], 'https://example.test/face.png')

    def test_no_events_lane_leaves_every_photo_alone(self):
        r = rec('توم بيشوف')
        self.assertEqual(b.a_photo_belongs_to_the_name_beside_it([r], []), (0, 1, 0))
        self.assertTrue(r['scorers']['home'][0]['photo'])


if __name__ == '__main__':
    unittest.main()

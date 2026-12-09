"""The canon tags a number the centre publishes as its own ys id with `ys:`, not `fm:`.

Owner 2026-12-09 (parent 10:58). `tag_fallback` already decided the tag by the id space and not by the field the
number arrived in, but the map it decided from was built only from team_crests.json. A club with no row there was
unknown, so a number the centre publishes as `ys:1799393` was tagged `fm:1799393` - and match_channels.json ended up
holding the same fixture twice, once under each prefix.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_canon as C  # noqa: E402


class TheCentreIdsAreYsIds(unittest.TestCase):
    def test_a_centre_team_id_is_registered_as_a_ys_id(self):
        teams = C.register_centre_ids([{'home_team_id': 1799393, 'away_team_id': 101668}], {})
        self.assertIn('ys:1799393', teams)
        self.assertIn('ys:101668', teams)

    def test_tag_fallback_recognises_it_and_returns_ys(self):
        teams = C.register_centre_ids([{'home_team_id': 1799393, 'away_team_id': 101668}], {})
        self.assertEqual(C.tag_fallback('1799393', {}, teams), 'ys:1799393')

    def test_without_the_registration_the_number_is_tagged_fm(self):
        # the defect as it stood: an empty map means the number's space is unknown and fm is the fallback
        self.assertEqual(C.tag_fallback('1799393', {}, {}), 'fm:1799393')

    def test_a_known_fotmob_mapping_still_wins(self):
        teams = C.register_centre_ids([{'home_team_id': 1799393}], {})
        self.assertEqual(C.tag_fallback('1799393', {'1799393': 'ys:555'}, teams), 'ys:555')

    def test_empty_and_missing_ids_are_skipped(self):
        self.assertEqual(C.register_centre_ids([{'home_team_id': None, 'away_team_id': ''}], {}), {})


if __name__ == '__main__':
    unittest.main()

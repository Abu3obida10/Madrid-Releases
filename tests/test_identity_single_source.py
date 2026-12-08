"""One fixture identity: one implementation, and the key format written in exactly one place.

Owner 2026-12-07: six builders formatted a fixture key themselves and the served files ended up disagreeing
about the same fixture. These tests hold the line the refactor drew: the format lives in match_identity.py, the
builders call it, and the bytes it produces are the bytes the old inline expression produced.
"""
import glob
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import match_identity as M  # noqa: E402

KEY_FORMAT = "'%s|%s|%s|%s'"


class OneImplementation(unittest.TestCase):
    def test_one_fixture_gets_one_key_from_every_spelling(self):
        # the claim behind "one implementation" is that the same fixture cannot come out with two keys. Two spellings
        # that are never a different club, and a key that reads back to the parts it was built from.
        self.assertEqual(M.fixture_key('2026-12-07', 'فينيسيا', 'ساسولو'),
                         M.fixture_key('2026-12-07', 'فِينِيسِيا', 'ساسولو'),
                         'harakat alone must not make a second fixture')
        key = M.match_key('2026-12-07', '19:00', 'ys:101614', 'ys:7070')
        self.assertEqual(key, '2026-12-07|19:00|ys:101614|ys:7070')
        self.assertEqual(M.key_parts(key), ('2026-12-07', '19:00', 'ys:101614', 'ys:7070'))

    def test_fill_channels_from_centre_formats_through_match_identity(self):
        # the row this builder writes carries the key every other lane writes for the same fixture: asked of the
        # builder, not of its source text, because the defect was the string it published
        import fill_channels_from_centre as F
        row = {'kickoff_utc': '2026-12-07T19:00:00Z', 'home_ar': 'فينيسيا', 'away_ar': 'ساسولو',
               'home_team_id': 101614, 'away_team_id': 7070, 'competition_ar': 'دوري'}
        out = F.from_centre(row)
        self.assertEqual(out['match_key'], '2026-12-07|19:00|ys:101614|ys:7070')
        self.assertEqual(out['canon'], '2026-12-07T19:00:00Z|ys:101614|ys:7070')
        self.assertEqual(out['match_key'], M.match_key('2026-12-07', '19:00', 'ys:101614', 'ys:7070'))

    def test_no_published_favourite_carries_a_canon_as_its_key(self):
        # the defect was a canon string (kickoff|home|away) published in the match_key field, where no reader can join
        # it. This reads the published file, which is where a reader would meet it.
        import json
        with open(os.path.join(ROOT, 'favorites_fixtures.json'), encoding='utf-8') as f:
            rows = (json.load(f).get('matches') or [])
        keyed = [m for m in rows if m.get('match_key')]
        self.assertTrue(keyed, 'no published favourite carries a match_key, so this test would check nothing')
        for m in keyed:
            parts = m['match_key'].split('|')
            self.assertEqual(len(parts), 4,
                             'a match_key with %d parts is a canon string, not a key: %r' % (len(parts), m['match_key']))
            self.assertNotEqual(m['match_key'], m.get('canon'), 'the canon was published as the key')


class SameBytes(unittest.TestCase):
    """The shared function produces the string the inline expression produced, part for part."""

    def test_ids(self):
        parts = ('2026-12-07', '18:15', 'ys:101614', 'ys:102145')
        self.assertEqual(M.match_key(*parts), '%s|%s|%s|%s' % parts)

    def test_name_placeholders(self):
        parts = ('2026-12-05', '15:00', 'n:الاهلي', 'n:الزمالك')
        self.assertEqual(M.match_key(*parts), '%s|%s|%s|%s' % parts)

    def test_an_iso_time_is_read(self):
        self.assertEqual(M.match_key('2026-12-07', '2026-12-07T18:15:00Z', 'ys:1', 'ys:2'),
                         '2026-12-07|18:15|ys:1|ys:2')

    def test_missing_time_stays_missing(self):
        self.assertEqual(M.match_key('2026-12-08', '', 'a', 'b'), '2026-12-08||a|b')

    def test_canon_is_the_kickoff_and_two_sides(self):
        self.assertEqual(M.canon_key('2026-12-07T18:15:00Z', 'ys:101614', 'ys:102145'),
                         '%s|%s|%s' % ('2026-12-07T18:15:00Z', 'ys:101614', 'ys:102145'))

    def test_key_parts_reads_back(self):
        key = M.match_key('2026-12-07', '18:15', 'ys:101614', 'ys:102145')
        self.assertEqual(M.key_parts(key), ('2026-12-07', '18:15', 'ys:101614', 'ys:102145'))
        self.assertIsNone(M.key_parts('2026-12-07T18:15:00Z|ys:1|ys:2'))
        self.assertIsNone(M.key_parts(''))


if __name__ == '__main__':
    unittest.main()

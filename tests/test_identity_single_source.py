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
    def test_the_four_part_key_format_is_written_in_one_file(self):
        hits = []
        for path in glob.glob(os.path.join(ROOT, 'scripts', '**', '*.py'), recursive=True):
            with open(path, encoding='utf-8') as f:
                if KEY_FORMAT in f.read():
                    hits.append(os.path.basename(path))
        self.assertEqual(hits, ['match_identity.py'],
                         'the key format belongs in match_identity.match_key only; found in %r' % (hits,))

    def test_fill_channels_from_centre_formats_through_match_identity(self):
        with open(os.path.join(ROOT, 'scripts', 'fill_channels_from_centre.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('M.match_key(', src)
        self.assertIn('M.canon_key(', src)

    def test_build_favorites_formats_through_match_identity(self):
        with open(os.path.join(ROOT, 'scripts', 'build_favorites.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('M.match_key(', src)
        # the canon fallback that published a canon-shaped string as a match_key is gone
        self.assertNotIn("r.get('match_key') or can", src)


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

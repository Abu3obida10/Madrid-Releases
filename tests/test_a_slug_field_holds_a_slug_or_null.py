"""A field named slug holds a slug or null, never the match key.

Owner 2026-12-19 (parent 12:47 EET): home_slug/away_slug carried `ys:<team id>` - the key parts - under a field
named slug. A reader that built a URL from them asked for /ar/match/<team id> and got a 404, which the code itself
records: "340 of the 342 seeded rows asked for /ar/match/<team id>/x and got a 404 that read like a dead source".
"""
import os
import re
import unittest

SRC = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'build_match_scorers.py'),
           encoding='utf-8').read()


class TheSlugIsNotTheKey(unittest.TestCase):
    def test_the_row_no_longer_writes_a_key_part_as_a_slug(self):
        self.assertNotIn("'home_slug': parts[2]", SRC)
        self.assertNotIn("'away_slug': parts[3]", SRC)
        self.assertIn("'home_slug': None", SRC)
        self.assertIn("'away_slug': None", SRC)

    def test_the_reason_is_written_where_the_field_is_written(self):
        self.assertIn('the `ys:` TEAM ids', SRC)


if __name__ == '__main__':
    unittest.main()

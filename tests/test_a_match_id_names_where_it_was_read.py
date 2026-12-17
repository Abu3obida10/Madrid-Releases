#!/usr/bin/env python3
"""A 365 number that came from match_live says so.

2026-12-17, measured on the served `match_scorers.json` at 12:52Z: 218 rows published `s365_match_id` with no
`s365_match_id_source`. 190 of them carried `ys_match_id_note` - the sentence written at the site that replaces a
team id with the match id `match_live.json` carries - so the value had a known origin that the row never stated.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(os.path.join(ROOT, 'scripts', 'build_match_scorers.py'), encoding='utf-8').read()


class TheValueNamesItsOrigin(unittest.TestCase):
    def test_the_match_live_site_writes_the_source_beside_the_value(self):
        # the assignment and the source have to be in the same branch: a value set on one path and named on another
        # is how 190 rows ended up with a number and no origin.
        block = SRC[SRC.index("row['ys_match_id'] = real"):]
        block = block[:block.index("counts['team_id_cleared']")]
        self.assertIn("row['ys_match_id_source'] = 'match_live.json'", block)

    def test_the_source_is_not_written_when_there_is_no_value(self):
        block = SRC[SRC.index("row['ys_match_id'] = real"):]
        block = block[:block.index("counts['team_id_cleared']")]
        self.assertRegex(block, r"if real:\s*\n\s*row\['ys_match_id_source'\] = 'match_live\.json'")


if __name__ == '__main__':
    unittest.main()

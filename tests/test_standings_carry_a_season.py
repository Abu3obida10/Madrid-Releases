#!/usr/bin/env python3
"""A standings table says which season it is.

Every table we published until 2026-12-10 could not answer that. The 365 standings answer carries the season on
the same GET the lane already makes - `standings[].seasonNum` and `competitions[].seasons[{num, name}]` where the
name is "2026/2027" - and no writer read it. Measured on the live response for competition 17 on 2026-12-10:

    standings[0].seasonNum = 125
    competitions[0].currentSeasonNum = 125
    competitions[0].seasons[] = [{"num": 125, "name": "2026/2027", "hasStandings": true, ...}]

The tests below measure the rule on that shape, not a count on the published file: the number of tables moves
every cycle, and a test pinned to it would be a test of the data, not of the writer.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_competition_tables as tables_mod  # noqa: E402
import build_match_table as table_mod  # noqa: E402


def answer(season_num=125, seasons=((125, "2026/2027"),), current=125):
    """One 365 standings answer in the shape the live one has, trimmed to what the writer reads."""
    return {
        "standings": [{
            "seasonNum": season_num,
            "stageNum": 1,
            "isCurrentStage": True,
            "rows": [
                {"position": 1, "competitor": {"id": 9770, "name": "فلامينغو"},
                 "gamePlayed": 38, "gamesWon": 24, "gamesEven": 10, "gamesLost": 4,
                 "for": 76, "against": 33, "points": 82},
                {"position": 2, "competitor": {"id": 9811, "name": "بالميراس"},
                 "gamePlayed": 38, "gamesWon": 22, "gamesEven": 9, "gamesLost": 7,
                 "for": 68, "against": 39, "points": 75},
            ],
        }],
        "competitions": [{
            "currentSeasonNum": current,
            "currentStageNum": 1,
            "seasons": [{"num": num, "name": name, "hasStandings": True, "stages": []}
                        for num, name in seasons],
        }],
    }


class TheSeasonIsOnTheRow(unittest.TestCase):

    def test_the_name_is_read_from_the_answer_that_carried_the_table(self):
        self.assertEqual(table_mod.season_name(answer()), "2026/2027")

    def test_a_season_number_the_list_does_not_carry_is_not_guessed(self):
        # the number on the block is the only thing that binds a name to a table; without it there is no answer
        self.assertIsNone(table_mod.season_name(answer(season_num=999)))

    def test_the_two_writers_share_one_reader(self):
        # build_match_table makes its own standings GET; a second copy of this rule is how the two files drift
        self.assertIs(tables_mod.season_name, table_mod.season_name)

    def test_the_block_number_is_used_when_the_competition_block_is_missing(self):
        d = answer()
        d.pop("competitions")
        self.assertIsNone(table_mod.season_name(d),
                          "with no seasons list there is no name to read, and None is the honest answer")

    def test_every_table_and_every_row_carries_it(self):
        tables, status, reason, excluded = tables_mod.tables_of(answer(), {})
        self.assertEqual(status, "league")
        self.assertTrue(tables)
        for t in tables:
            self.assertEqual(t.get("season"), "2026/2027")
            self.assertGreaterEqual(len(t.get("rows") or []), 1)
            for r in t["rows"]:
                self.assertEqual(r.get("season"), "2026/2027",
                                 "a standings row with no season cannot say which season it belongs to")

    def test_a_table_with_no_season_says_why_instead_of_carrying_a_bare_null(self):
        tables, _status, _reason, _excluded = tables_mod.tables_of(answer(season_num=999), {})
        for t in tables:
            self.assertIsNone(t.get("season"))
            self.assertTrue(t.get("season_absent"),
                            "an absent season is stated on the table, not left as a null nobody can explain")
            for r in t["rows"]:
                self.assertIsNone(r.get("season"))


if __name__ == "__main__":
    unittest.main()

"""A goal the lane cannot name is published by its team, not blank.

331 of 783 published goals carried no name: the card showed a minute and a side and nothing else, which reads as a
broken screen. A goal with the team's name reads as a source that has not named the scorer yet. The field keeps its
shape, so the meaning travels in the text ("هدف <team>"), which no player name starts with.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import live_from_lane as L  # noqa: E402


def _tick(*events):
    return {"events": list(events), "status_source": "365scores"}


class GoalNameTest(unittest.TestCase):
    def test_a_nameless_goal_is_published_by_its_team(self):
        gs, why = L.lane_goals(_tick({"type": "goal", "minute": 34, "team": "home"}), "يابلونك", "سبارتاك")
        self.assertIsNone(why)
        self.assertEqual(gs[0]["player_ar"], "هدف يابلونك")

    def test_the_away_side_takes_the_away_name(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 12, "team": "away"}), "يابلونك", "سبارتاك")
        self.assertEqual(gs[0]["player_ar"], "هدف سبارتاك")

    def test_a_named_goal_keeps_its_name(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 9, "team": "home", "player_name": "أحمد سيد"}),
                             "يابلونك", "سبارتاك")
        self.assertEqual(gs[0]["player_ar"], "أحمد سيد")

    def test_a_fallback_name_has_no_script_because_it_is_not_a_name(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 34, "team": "home"}), "يابلونك", "سبارتاك")
        self.assertIsNone(gs[0]["player_script"])

    def test_a_latin_name_says_latin_and_an_arabic_one_says_ar(self):
        # the map is held empty here: a Latin name the map does NOT hold keeps its Latin spelling and says so.
        # The case below is the owner rule of 2026-12-11 - a name the map holds is published in Arabic.
        with mock.patch.object(L.names_rule, "arabic_from_map", return_value=None):
            gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 5, "team": "home", "player_name": "Fiston Mayele"},
                                       {"type": "goal", "minute": 6, "team": "away", "player_name": "أحمد سيد"}),
                                 "يابلونك", "سبارتاك")
        self.assertEqual([g["player_script"] for g in gs], ["latin", "ar"])

    def test_a_latin_name_the_map_holds_is_published_in_arabic(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 5, "team": "home", "player_name": "Fiston Mayele"}),
                             "يابلونك", "سبارتاك")
        self.assertEqual(gs[0]["player_ar"], "فيستون ماييلي")
        self.assertEqual(gs[0]["player_script"], "ar")

    def test_the_row_keeps_the_one_shape(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 34, "team": "home"}), "يابلونك", "سبارتاك")
        self.assertEqual(sorted(gs[0]), sorted(["minute", "team", "player_ar", "player_script", "player_photo",
                                                "type", "assist_ar", "assist_script", "state", "source_urls",
                                                "source"]))

    def test_a_goal_with_no_team_name_stays_null_rather_than_inventing_one(self):
        gs, _ = L.lane_goals(_tick({"type": "goal", "minute": 34, "team": "home"}), None, None)
        self.assertIsNone(gs[0]["player_ar"])


if __name__ == "__main__":
    unittest.main()

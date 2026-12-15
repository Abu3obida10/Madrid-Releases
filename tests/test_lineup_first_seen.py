"""`first_seen_utc` describes the sheet on the screen now; the oldest sighting is kept beside it and never reset.

Owner 2026-12-09 08:09 (parent): two Egyptian fixtures had a SofaScore sheet at 00:07, the source answered empty at
04:59 (the carry was withdrawn), and the XI was published again at 06:08. The screen would have told the user a
two-minute-old sheet had been sitting there for six hours. One field cannot carry both facts: the sheet's own first
sighting has to reset when a withdrawn sheet comes back, and the club's oldest sighting has to survive it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_expected_lineups as B  # noqa: E402
import export_lineups as E  # noqa: E402

OLD = '2026-12-09T00:07:25.109Z'
NEW = '2026-12-09T06:08:33.535Z'


def roster():
    """The game's member list, which is where `player()` reads a man's name from - a side with no names cannot
    publish at all (owner 2026-12-15: eleven named players or nothing)."""
    return [{'id': i, 'name': 'لاعب %d' % i, 'athleteId': 100 + i} for i in range(11)]


def competitor(team='فريق'):
    members = [{'id': i, 'position': {'id': 1}, 'statusText': 'starting'} for i in range(11)]
    members.append({'id': 99, 'position': {'id': 1}, 'statusText': 'substitute'})
    return {'id': 5, 'name': team,
            'lineups': {'members': members, 'formation': '4-4-2', 'status': 'ليس مؤكد',
                        'hasFieldPositions': False}}


class TheSheetKeepsItsOwnFirstSighting(unittest.TestCase):

    def test_a_side_that_was_already_there_keeps_its_stamp(self):
        prev = {'first_seen_utc': OLD}
        got, how = B.side(competitor(), roster(), prev)
        self.assertEqual(got['first_seen_utc'], OLD)
        self.assertEqual(got['first_seen_ever_utc'], OLD)

    def test_a_sheet_that_comes_back_after_a_withdrawal_starts_a_new_sighting(self):
        # no `prev`: the side was absent from the last build. The oldest sighting comes from the row.
        got, how = B.side(competitor(), roster(), None, OLD)
        self.assertNotEqual(got['first_seen_utc'], OLD)
        self.assertEqual(got['first_seen_ever_utc'], OLD)

    def test_a_side_seen_for_the_first_time_has_one_stamp_for_both(self):
        got, how = B.side(competitor(), roster(), None)
        self.assertEqual(got['first_seen_utc'], got['first_seen_ever_utc'])

    def test_the_oldest_sighting_wins_over_the_previous_sheet_stamp(self):
        got, how = B.side(competitor(), roster(), {'first_seen_utc': NEW}, OLD)
        self.assertEqual(got['first_seen_utc'], NEW)
        self.assertEqual(got['first_seen_ever_utc'], OLD)


class TheExportCarriesBothStamps(unittest.TestCase):

    def test_both_fields_reach_the_served_side(self):
        block = E.side_block({'team_name_ar': 'فريق', 'first_seen_utc': NEW, 'first_seen_ever_utc': OLD,
                              'starters': [], 'bench': []})
        self.assertEqual(block['first_seen_utc'], NEW)
        self.assertEqual(block['first_seen_ever_utc'], OLD)

    def test_a_side_with_no_oldest_sighting_is_not_given_one(self):
        block = E.side_block({'team_name_ar': 'فريق', 'first_seen_utc': NEW, 'starters': [], 'bench': []})
        self.assertIsNone(block['first_seen_ever_utc'])

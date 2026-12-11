"""A team's `next_match` whose kickoff has passed is dropped from the document that ships, carried or rebuilt.

`f3fee03` put the rule inside `team_info_block`, which only runs when the team page is read again. Measured on the
served set at 2026-12-10T08:03:47Z: all 1175 `teams.*.next_match` blocks carried a read from 2026-12-06 or
2026-12-09, none from that day, so no team block was rebuilt and 452 blocks naming a passed kickoff stayed on the
wire in 340 documents. Those fixtures sit outside the read window and will never be rebuilt, so a guard in the
builder would never see them again.

The document is the thing that ships, so the rule runs there, last, on whatever block it carries.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as b  # noqa: E402

NOW = 1796889600.0  # 2026-12-10T08:00:00Z, the same value _epoch reads off the stamp


def doc(home=None, away=None):
    teams = {}
    if home is not None:
        teams['home'] = home
    if away is not None:
        teams['away'] = away
    return {'match_key': '2026-11-29|11:30|ys:8600|ys:8535', 'teams': teams}


def team(date, provenance=True):
    tb = {'name_latin': 'Al Ahly', 'next_match': {'date': date, 'home': 'A', 'away': 'B'}}
    if provenance:
        tb['provenance'] = {'name_latin': {'read_at_utc': '2026-12-06T21:23:15Z'},
                            'next_match': {'read_at_utc': '2026-12-06T21:23:15Z'}}
    return tb


class ThePassDropsAPassedBlock(unittest.TestCase):
    def test_a_carried_block_whose_kickoff_passed_is_not_published(self):
        d = doc(home=team('2026-12-07T19:45:00.000Z'))
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 1)
        self.assertNotIn('next_match', d['teams']['home'])
        self.assertEqual(d['teams']['home']['next_match_absent'], 'kickoff_passed')

    def test_its_provenance_entry_goes_with_it(self):
        d = doc(home=team('2026-12-07T19:45:00.000Z'))
        b.drop_past_next_match(d, now=NOW)
        self.assertNotIn('next_match', d['teams']['home']['provenance'])
        self.assertIn('name_latin', d['teams']['home']['provenance'])

    def test_both_sides_are_reached(self):
        d = doc(home=team('2026-12-07T19:45:00.000Z'), away=team('2026-12-09T20:00:00.000Z'))
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 2)
        self.assertNotIn('next_match', d['teams']['home'])
        self.assertNotIn('next_match', d['teams']['away'])

    def test_the_kickoff_itself_is_not_next(self):
        d = doc(home=team('2026-12-10T08:00:00Z'))
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 1)


class WhatThePassLeavesAlone(unittest.TestCase):
    def test_a_future_block_ships_unchanged(self):
        d = doc(home=team('2027-02-22T00:00:00.000Z'))
        before = {'teams': {'home': dict(d['teams']['home'])}}
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 0)
        self.assertEqual(d['teams']['home'], before['teams']['home'])
        self.assertNotIn('next_match_absent', d['teams']['home'])

    def test_a_date_that_does_not_read_as_a_time_is_not_a_past_date(self):
        for value in ('', None, 'TBD', '2026-13-45'):
            d = doc(home=team(value))
            self.assertEqual(b.drop_past_next_match(d, now=NOW), 0, value)
            self.assertIn('next_match', d['teams']['home'], value)

    def test_a_document_with_no_teams_is_left_alone(self):
        self.assertEqual(b.drop_past_next_match({'match_key': 'k'}, now=NOW), 0)
        self.assertEqual(b.drop_past_next_match({}, now=NOW), 0)
        self.assertEqual(b.drop_past_next_match(None, now=NOW), 0)

    def test_a_block_that_is_not_a_mapping_is_not_touched(self):
        d = doc(home={'next_match': 'unknown'})
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 0)
        self.assertEqual(d['teams']['home']['next_match'], 'unknown')

    def test_running_twice_changes_nothing_the_second_time(self):
        d = doc(home=team('2026-12-07T19:45:00.000Z'))
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 1)
        once = repr(d)
        self.assertEqual(b.drop_past_next_match(d, now=NOW), 0)
        self.assertEqual(repr(d), once)


class ItRunsOnTheDocumentThatIsWritten(unittest.TestCase):
    def test_the_call_sits_in_the_write_loop_next_to_the_other_document_passes(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            source = f.read()
        write = source.index("doc['h2h'] = h2h_block_stated(doc.get('h2h'))")
        # the window ends where the loop stamps the document, not after a fixed number of characters: the loop grew
        # past the 900 the first cut counted, and the call was still there - a test that fails because a neighbour
        # got longer says nothing about the drop.
        stamp = source.index("doc['written_at'] = _stamp", write)
        tail = source[write:stamp]
        self.assertIn('apply_form_absence(doc)', tail)
        self.assertIn('drop_past_next_match(doc)', tail)


if __name__ == '__main__':
    unittest.main()

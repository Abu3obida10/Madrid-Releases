"""A pin is weighed by how many pages state it, not by which reading is newer.

A pin is the lane's correction: a time two independent pages state (data/kickoff_pins.json, its own `note`). The
retirement path used to close a pin the moment the row carried one newer read that agreed with the row's own time,
counting neither side's sources and telling a day listing from the fixture's own page. Measured on زد × بتروجيت:
a pin stating two pages (a match page plus a day list of a second feed) was retired by one listing read taken eight
hours later, and the row moved three hours off the time both of the pin's pages state.

So the questions are: is the read that contradicts the pin a read of THIS fixture's page, and does the row state
more pages than the pin does? A tie keeps the pin - the pin is the hand decision, and a tie is not a majority.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, 'scripts'))
import repair_kickoff_records as R  # noqa: E402

PIN_KEY = '2026-12-14|15:00|ys:585662|ys:103017'
ROW_KEY = '2026-12-14|18:00|ys:585662|ys:103017'
PIN_TIME = '2026-12-14T15:00:00Z'
ROW_TIME = '2026-12-14T18:00:00Z'
PIN_READ = '2026-12-08T04:31:00Z'
LISTING_URL = 'https://www.ysscores.com/ar/match_date_to?December 14,2026'
PAGE_URL = 'https://www.ysscores.com/ar/match/5996784/x'
MOVED = [{'from': PIN_KEY, 'to': ROW_KEY}]


def a_pin(corroborations=1):
    """The زد pin: a match page read, plus the second feed's day list that agrees with it."""
    return {'home_team_id': 585662, 'away_team_id': 103017, 'date': '2026-12-14',
            'kickoff_utc': PIN_TIME,
            'note_ar': 'الصح 17:00 بتوقيت القاهرة (15:00 UTC)',
            'evidence': {'source_url': 'https://www.fotmob.com/match/5996784', 'read_at_utc': PIN_READ,
                         'says': 'FotMob 5996784: 2026-12-14 15:00 UTC',
                         'corroborated_by': ['365scores day list 14/12/2026: 17:00 Cairo'] * corroborations},
            'match_key_before': ROW_KEY}


def listing_read(read_at='2026-12-08T12:32:25Z'):
    return {'kind': 'listing_read', 'url': LISTING_URL, 'read_at_utc': read_at, 'value_utc': ROW_TIME}


def page_read(read_at):
    return {'kind': 'own_read', 'url': PAGE_URL, 'read_at_utc': read_at, 'value_utc': ROW_TIME}


def a_centre(sources, kickoff_state='unrecorded', kickoff_utc=ROW_TIME):
    return {'matches': [{'match_key': ROW_KEY, 'home_team_id': 585662, 'away_team_id': 103017,
                         'date': '2026-12-14', 'kickoff_utc': kickoff_utc,
                         'kickoff_state': kickoff_state, 'kickoff_sources': sources}]}


def pins_doc(*pins):
    return {'corrections': list(pins)}


class APinIsWeighedByItsPages(unittest.TestCase):

    def test_a_newer_listing_read_does_not_retire_a_pin(self):
        """The measured case: one day listing, eight hours newer than the pin, and the pin stays."""
        retired = R.retire_contradicted_pins(
            pins_doc(a_pin()), a_centre([listing_read()]), MOVED)
        self.assertEqual(retired, [], 'a day listing is not a page of this fixture')

    def test_one_newer_page_read_is_not_more_than_two_pages(self):
        retired = R.retire_contradicted_pins(
            pins_doc(a_pin()), a_centre([page_read('2026-12-10T22:49:36Z')]), MOVED)
        self.assertEqual(retired, [])

    def test_a_tie_keeps_the_pin(self):
        retired = R.retire_contradicted_pins(
            pins_doc(a_pin()), a_centre([page_read('2026-12-10T22:49:36Z'), page_read('2026-12-10T23:10:00Z')]),
            MOVED)
        self.assertEqual(retired, [], 'a tie is not a majority')

    def test_more_pages_than_the_pin_states_retire_it(self):
        retired = R.retire_contradicted_pins(
            pins_doc(a_pin()),
            a_centre([page_read('2026-12-10T22:49:36Z'), page_read('2026-12-10T23:10:00Z'),
                      page_read('2026-12-11T00:01:00Z')]), MOVED)
        self.assertEqual(len(retired), 1)
        self.assertTrue(retired[0].get('retired_why'), 'a retirement names the reading that replaced it')
        self.assertEqual(retired[0].get('retired_match_key'), ROW_KEY)
        self.assertIn(PIN_TIME, retired[0]['retired_why'])

    def test_a_pin_with_no_corroboration_is_weighed_as_one_read(self):
        self.assertEqual(R._pin_strength(a_pin(0)), 1)
        self.assertEqual(R._pin_strength(a_pin(1)), 2)
        self.assertEqual(R.retire_contradicted_pins(pins_doc(a_pin(0)), a_centre([page_read('2026-12-10T22:49:36Z')]),
                                                    MOVED), [])
        self.assertEqual(len(R.retire_contradicted_pins(
            pins_doc(a_pin(0)),
            a_centre([page_read('2026-12-10T22:49:36Z'), page_read('2026-12-10T23:10:00Z')]), MOVED)), 1)

    def test_a_read_older_than_the_pin_never_weighs(self):
        retired = R.retire_contradicted_pins(
            pins_doc(a_pin()),
            a_centre([page_read('2026-12-07T00:00:00Z'), page_read('2026-12-07T01:00:00Z'),
                      page_read('2026-12-07T02:00:00Z')]), MOVED)
        self.assertEqual(retired, [])


class TheListingIsNotTheFixturesPage(unittest.TestCase):

    def test_a_day_listing_is_refused(self):
        self.assertFalse(R._read_is_the_fixtures_own_page(listing_read()))

    def test_the_fixtures_own_page_is_read(self):
        self.assertTrue(R._read_is_the_fixtures_own_page(page_read('2026-12-10T22:49:36Z')))

    def test_an_espn_day_scoreboard_is_a_listing_too(self):
        self.assertFalse(R._read_is_the_fixtures_own_page(
            {'kind': 'own_read', 'url': 'https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard'
                                        '?dates=20261214', 'read_at_utc': '2026-12-10T22:49:36Z'}))


class ThePinsEvidenceLandsOnTheRow(unittest.TestCase):

    def test_the_row_carries_the_pin_evidence_and_stops_calling_itself_unrecorded(self):
        centre = a_centre([], kickoff_utc=PIN_TIME)
        carried = R.carry_pin_evidence(pins_doc(a_pin()), centre)
        self.assertEqual(len(carried), 1)
        row = centre['matches'][0]
        self.assertEqual(row['kickoff_evidence']['source_url'], 'https://www.fotmob.com/match/5996784')
        self.assertEqual(row['kickoff_evidence']['pin_evidence_from'], 'data/kickoff_pins.json')
        self.assertEqual(row['kickoff_evidence']['pin_note_ar'], a_pin()['note_ar'])
        self.assertEqual(row['kickoff_state'], 'recorded', 'a row with a pin behind it is not unsourced')

    def test_a_row_that_already_carries_its_evidence_is_left_alone(self):
        centre = a_centre([], kickoff_utc=PIN_TIME)
        centre['matches'][0]['kickoff_evidence'] = {'source_url': 'https://example.test/page', 'read_at_utc': 'x'}
        centre['matches'][0]['kickoff_state'] = 'recorded'
        self.assertEqual(R.carry_pin_evidence(pins_doc(a_pin()), centre), [])
        self.assertEqual(centre['matches'][0]['kickoff_evidence']['source_url'], 'https://example.test/page')

    def test_a_pin_whose_time_the_row_does_not_publish_writes_nothing(self):
        centre = a_centre([])
        centre['matches'][0]['kickoff_utc'] = '2026-12-14T19:00:00Z'
        self.assertEqual(R.carry_pin_evidence(pins_doc(a_pin()), centre), [])
        self.assertNotIn('kickoff_evidence', centre['matches'][0])


if __name__ == '__main__':
    unittest.main()

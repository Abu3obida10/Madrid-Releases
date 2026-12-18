"""A broadcaster can change or carry many fixtures; it is not a live row ID."""
import json
import unittest

from scripts.guard_content_not_lost import compare, row_identity

LIVE = 'match_live.json'
A = '2026-12-18|18:00|ys:101|ys:102'
B = '2026-12-18|19:00|ys:201|ys:202'


def row(key, channel='beinsports1'):
    return {'match_key': key, 'channel_id': channel, 'status': 'scheduled'}


def document(*rows):
    return json.dumps({'rows': rows})


class LiveContentGuardNamesTheMatch(unittest.TestCase):
    def test_second_fixture_on_same_channel_leaves_by_match_key(self):
        out = compare(LIVE, document(row(A), row(B)), document(row(A)))
        self.assertEqual(['match_key=' + B], out['missing'])

    def test_changing_the_channel_does_not_remove_the_match(self):
        out = compare(LIVE, document(row(A)), document(row(A, 'beinsports2')))
        self.assertEqual([], out['missing'])

    def test_channel_only_row_is_unnamed(self):
        out = compare(LIVE, document(row(A)), document({'channel_id': 'beinsports1'}))
        self.assertEqual(1, out['unnamed']['count'])

    def test_absolute_and_relative_inputs_keep_the_right_registered_identity(self):
        for path in ('match_live.json', '/checkout/match_live.json'):
            self.assertEqual('match_key=' + A, row_identity(row(A), 0, path))
        satellite = {'channel': 'TEST', 'satellite': 'Badr 8', 'position': '26.0E', 'frequency_mhz': 11786.0}
        expected = 'channel=TEST|satellite=Badr 8|position=26.0E|frequency_mhz=11786.0'
        for path in ('pipeline/kingofsat_channels.json', '/checkout/pipeline/kingofsat_channels.json'):
            self.assertEqual(expected, row_identity(satellite, 0, path))

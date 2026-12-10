"""A read the centre has no fixture for is stored, not dropped.

Owner 2026-12-10 (parent, relaying the publisher): «ماتش المركز لسه مافيهوش بقى مش قادر يشيل سطر قناة، حتى لو
لاير القنوات قراه» - so the read is kept whole and the centre filter runs at publish time. A row that shares the
kickoff and names other teams is a different thing and stays a refusal: the two used to share one list, which is
how a stored read looked like a failed one.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import channel_listing_layer as cl  # noqa: E402

FIXTURE = os.path.join(HERE, 'fixtures', 'tvguide_excerpt.html')
KICK = '2026-12-07T17:30:00Z'


def page():
    with open(FIXTURE, encoding='utf-8') as f:
        return f.read()


def fixture(key, home, away, kick=KICK):
    return {'match_key': key, 'legacy_keys': [], 'kickoff_utc': kick, 'home_name_ar': home,
            'away_name_ar': away, 'home': home, 'away': away, 'competition': 'الدوري الإيطالي',
            'pairs': [], 'channel': None, 'channel_state': 'not_yet', 'date': (kick or '')[:10]}


class AReadWithNoFixtureIsKept(unittest.TestCase):
    def setUp(self):
        self.rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')

    def test_the_centre_has_no_fixture_at_all_and_the_rows_are_stored_whole(self):
        layer, stats = cl.build_layer(self.rows, [])
        self.assertEqual(stats['mapped'], 0)
        self.assertEqual(stats['dropped'], 0)
        self.assertEqual(stats['out_of_scope'], len(self.rows))
        for rec in layer['out_of_scope']:
            self.assertEqual(rec['state'], 'out_of_scope')
            self.assertEqual(rec['page_url'], 'https://example/tv-guide')
            self.assertEqual(rec['read_at'], '2026-12-07T01:05:00Z')
            self.assertIn('channels', rec)
        self.assertEqual(layer['counts']['out_of_scope'], len(self.rows))

    def test_the_stored_row_carries_the_channel_the_page_named(self):
        layer, _ = cl.build_layer(self.rows, [])
        venezia = [r for r in layer['out_of_scope'] if r['home'] == 'Venezia'][0]
        self.assertEqual(venezia['channels'][0]['name'], 'Starzplay')
        self.assertEqual(venezia['channels'][0]['commentator'], 'فيصل الهندي')

    def test_a_row_the_centre_carries_at_another_kickoff_is_still_a_refusal(self):
        # the centre carries Venezia-Sassolo, but at 19:30Z: the names are ours and the time is the disagreement, so
        # the row is refused rather than stored. The three cards at kickoffs the centre has no fixture for are reads
        # of matches we do not carry yet and are stored.
        layer, stats = cl.build_layer(self.rows, [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T19:30:00Z')])
        self.assertEqual(stats['mapped'], 0)
        self.assertEqual(stats['out_of_scope'], 3)
        self.assertEqual(stats['dropped'], 1)
        self.assertEqual(layer['dropped'][0]['state'], 'refused')
        self.assertTrue(layer['dropped'][0]['reason'])

    def test_a_match_the_centre_does_not_carry_at_all_is_stored_even_at_a_busy_kickoff(self):
        # a fixture sits at the same minute and is not this match: the row is a read of a match we do not carry
        _layer, stats = cl.build_layer(self.rows, [fixture('k1', 'روما', 'لاتسيو')])
        self.assertEqual(stats['dropped'], 0)
        self.assertEqual(stats['out_of_scope'], 4)

    def test_a_matched_row_is_neither_stored_nor_refused(self):
        layer, stats = cl.build_layer(self.rows, [fixture('k1', 'فينيسيا', 'ساسولو')])
        self.assertEqual(stats['mapped'], 1)
        self.assertEqual(layer['matches'][0]['match_key'], 'k1')


class AStoredReadIsMeasuredUntilItArrives(unittest.TestCase):
    """The stored read has to be countable: how long it waited, and the cycle it came into scope."""

    def setUp(self):
        self.rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')

    def test_a_read_seen_twice_keeps_its_first_sighting(self):
        first, _ = cl.build_layer(self.rows, [], at='2026-12-07T01:05:00Z')
        second, stats = cl.build_layer(self.rows, [], previous=first['out_of_scope'], at='2026-12-07T02:05:00Z')
        self.assertEqual(0, stats['out_of_scope_new'])
        for rec in second['out_of_scope']:
            self.assertEqual('2026-12-07T01:05:00Z', rec['first_seen_at'])
            self.assertEqual(2, rec['cycles'])

    def test_the_cycle_the_match_enters_the_centre_is_the_cycle_it_is_marked(self):
        first, _ = cl.build_layer(self.rows, [], at='2026-12-07T01:05:00Z')
        centre = [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T17:30:00Z')]
        second, stats = cl.build_layer(self.rows, centre, previous=first['out_of_scope'],
                                       at='2026-12-07T02:05:00Z')
        self.assertEqual(1, stats['entered_scope'])
        arrived = second['entered_scope']
        self.assertEqual(1, len(arrived))
        self.assertEqual('2026-12-07T02:05:00Z', arrived[0]['entered_scope_at'])
        self.assertNotIn(arrived[0], second['out_of_scope'])
        self.assertEqual(1, stats['mapped'])

    def test_a_read_that_never_arrives_is_still_waiting_and_still_counted(self):
        first, _ = cl.build_layer(self.rows, [], at='2026-12-07T01:05:00Z')
        second, stats = cl.build_layer(self.rows, [], previous=first['out_of_scope'], at='2026-12-07T02:05:00Z')
        self.assertEqual(0, stats['entered_scope'])
        self.assertEqual(len(self.rows), stats['waiting'])


if __name__ == '__main__':
    unittest.main()

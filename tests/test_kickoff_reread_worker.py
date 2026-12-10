"""The re-read worker: what it picks, what it reads, and where the read lands.

Owner 2026-12-09 03:14 (parent): the queue was written every cycle and read by nothing. These tests hold the three
things that make a worker worth having - it picks the oldest deadline first under a hard cap, it reads the day
listing the fixture is actually printed on, and the read lands on both the published row and the layer row.
"""
import datetime as dt
import json
import os
import tempfile
import unittest
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))

import kickoff_reread_worker as w

DAY_URL = w.ydf.DATE_URL + '?' + w.ydf.locale_date(dt.date(2026, 12, 10))


def day_html(fixtures, zone='America/Los_Angeles'):
    blocks = []
    for f in fixtures:
        blocks.append(
            '<div class="mb-row-shell"><a href="/ar/match/%s/x">m</a>'
            '<span home_name="%s" away_name="%s"></span>'
            '<span class="match-date">%s:%s<i class="mb-meridiem">%s</i></span>'
            '<a href="/ar/team/%s/"></a><a href="/ar/team/%s/"></a></div>'
            % (f['mid'], f.get('home', 'أ'), f.get('away', 'ب'), f['hh'], f['mm'], f.get('mer', 'م'),
               f['ids'][0], f['ids'][1]))
    settings = ('<h6>منطقتك الزمنية</h6><div class="action"><span>%s</span></div>' % zone) if zone else ''
    return ('<div class="matches-wrapper x" id="7" champ_title="دوري">' + ''.join(blocks)
            + '</div>' + settings)


def qrow(key, ko, due, sources=None):
    row = {'match_key': key, 'date': ko[:10], 'kickoff_utc': ko, 'due_in_days': due,
           'why': 'no source recorded for the time'}
    if sources:
        row['kickoff_sources'] = sources
    return row


class Pick(unittest.TestCase):
    def test_the_listing_day_is_the_pacific_day_not_the_utc_day(self):
        self.assertEqual(w.listing_day({'kickoff_utc': '2026-12-10T17:30:00Z'}), '2026-12-10')
        self.assertEqual(w.listing_day({'kickoff_utc': '2026-12-11T01:45:00Z'}), '2026-12-10',
                         'a late Pacific kickoff is the next UTC day but the same listing day')
        self.assertIsNone(w.listing_day({}))

    def test_oldest_deadline_first_and_capped(self):
        queue = {'rows': [qrow('2026-12-12|18:00|ys:1|ys:2', '2026-12-12T18:00:00Z', 3),
                          qrow('2026-12-10|18:00|ys:3|ys:4', '2026-12-10T18:00:00Z', -1),
                          qrow('2026-12-11|18:00|ys:5|ys:6', '2026-12-11T18:00:00Z', 0)]}
        got = [r['match_key'] for r in w.due_rows(queue, {}, limit=2, today='2026-12-09')]
        self.assertEqual(got, ['2026-12-10|18:00|ys:3|ys:4', '2026-12-11|18:00|ys:5|ys:6'])
        self.assertEqual(len(w.due_rows(queue, {}, limit=12, today='2026-12-09')), 2,
                         'a row that is not due yet is not picked at all')

    def test_a_past_refusal_stands_and_an_upcoming_one_is_retried(self):
        past = qrow('2026-12-08|18:00|ys:1|ys:2', '2026-12-08T18:00:00Z', -3)
        future = qrow('2026-12-20|18:00|ys:3|ys:4', '2026-12-20T18:00:00Z', 0)
        state = {'refused': {past['match_key']: {'why': 'not on the listing', 'at': '2026-12-09T00:00:00Z',
                                                 'date': '2026-12-08'},
                             future['match_key']: {'why': 'not on the listing', 'at': '2026-12-09T00:00:00Z',
                                                   'date': '2026-12-20'}}}
        got = [r['match_key'] for r in w.due_rows({'rows': [past, future]}, state, today='2026-12-09')]
        self.assertEqual(got, [future['match_key']])

    def test_the_listing_row_is_found_with_the_sides_swapped(self):
        listed = [{'ids': ['4', '3'], 'clock': ('5', '45', 'م')}]
        self.assertIsNotNone(w.find_listed(listed, '2026-12-11|01:45|ys:3|ys:4'))
        self.assertIsNone(w.find_listed(listed, '2026-12-11|01:45|ys:3|ys:9'))


class Decide(unittest.TestCase):
    def listings(self):
        html = day_html([dict(mid='1', hh='20', mm='00', mer='م', ids=['1', '2']),
                         dict(mid='2', hh='17', mm='45', mer='م', ids=['3', '4'])])
        return {'2026-12-10': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                               'read_at_utc': '2026-12-09T00:00:00Z',
                               'zone': w.ydf.listing_zone(html)}}

    def test_agreeing_time_is_recorded_and_a_different_one_is_a_correction(self):
        # Owner 2026-12-09 (parent 07:41): a correction carries a reason, and the only name this lane has is the move
        # back to a value the row's own kickoff_sources[] records. So the row below carries 04:00Z as a recorded read.
        rows = [qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1),
                qrow('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', -1,
                     sources=[{'kind': 'listing_read', 'url': 'u0', 'read_at_utc': '2026-12-08T00:00:00Z',
                               'value_utc': '2026-12-11T04:00:00Z'}])]
        out = w.plan(rows, self.listings())
        self.assertEqual([r['match_key'] for r in out['recorded']], ['2026-12-11|01:45|ys:3|ys:4'])
        self.assertEqual(len(out['corrections']), 1)
        c = out['corrections'][0]
        self.assertEqual(c['new_key'], '2026-12-11|04:00|ys:1|ys:2')
        self.assertEqual(c['entry']['value_utc'], '2026-12-11T04:00:00Z')
        self.assertEqual(c['entry']['kind'], 'listing_read')
        self.assertTrue(c['entry']['url'] and c['entry']['read_at_utc'])
        self.assertEqual(c['reason'], w.kp.SLOT_RESTORED, 'a moved time leaves with its reason or not at all')

    def test_a_fixture_the_listing_does_not_carry_is_refused_not_guessed(self):
        rows = [qrow('2026-12-11|01:45|ys:8|ys:9', '2026-12-11T01:45:00Z', -1)]
        out = w.plan(rows, self.listings())
        self.assertEqual(out['recorded'], [])
        self.assertEqual(out['corrections'], [])
        self.assertEqual(len(out['refused']), 1)
        self.assertIn('not on the day listing', out['refused'][0]['why'])

    def test_the_read_says_which_zone_it_converted_in_and_what_clock_the_page_printed(self):
        """Pipeline parent 2026-12-10 (0226): twelve entries came from one read and every one was two hours from its
        row, and the record could not say which side was wrong because it did not say which zone the conversion used.
        A value with no origin can only be believed, never reviewed."""
        rows = [qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1)]
        out = w.plan(rows, self.listings())
        entry = out['recorded'][0]['entry']
        self.assertEqual('America/Los_Angeles', entry['clock_zone'], 'the zone the page itself printed')
        self.assertEqual('17:45 \u0645', entry['raw_clock'], 'the clock on the page, before any conversion')
        self.assertEqual('2026-12-10', entry['listing_day'])
        self.assertEqual('2026-12-11T01:45:00Z', entry['value_utc'])

    def test_a_listing_that_names_no_zone_moves_nothing(self):
        """The POST that prints the clocks is a fragment and names no zone; the zone comes from the session page.
        When it names none, the clock on it is a number, not a time, and nothing is converted from it."""
        html = day_html([dict(mid='1', hh='20', mm='00', mer='\u0645', ids=['1', '2'])], zone=None)
        listings = {'2026-12-10': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                                   'read_at_utc': '2026-12-09T00:00:00Z', 'zone': None}}
        rows = [qrow('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', -1)]
        out = w.plan(rows, listings)
        self.assertEqual(out['recorded'], [])
        self.assertEqual(out['corrections'], [])
        self.assertEqual(len(out['refused']), 1)
        self.assertIn('does not print the zone', out['refused'][0]['why'])

    def test_a_day_that_was_not_read_is_not_a_refusal(self):
        rows = [qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1)]
        out = w.plan(rows, {})
        self.assertEqual(len(out['unread']), 1)
        self.assertEqual(out['refused'], [], 'a page that failed to load says nothing about the fixture')


class Land(unittest.TestCase):
    def test_the_read_lands_on_the_published_row_and_on_the_layer_row(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, 'data'))
            keys = ['2026-12-11|01:45|ys:3|ys:4', '2026-12-10|18:00|ys:1|ys:2']
            queue = {'rows': [qrow(keys[0], '2026-12-11T01:45:00Z', -1),
                              qrow(keys[1], '2026-12-10T18:00:00Z', -1,
                                   sources=[{'kind': 'listing_read', 'url': 'u0',
                                             'read_at_utc': '2026-12-08T00:00:00Z',
                                             'value_utc': '2026-12-11T04:00:00Z'}])]}
            channels = {'schema': 1, 'matches': [
                {'match_key': keys[0], 'date': '2026-12-11', 'kickoff_utc': '2026-12-11T01:45:00Z',
                 'home': 'ج', 'away': 'د'},
                {'match_key': keys[1], 'date': '2026-12-10', 'kickoff_utc': '2026-12-10T18:00:00Z',
                 'home': 'أ', 'away': 'ب'}]}
            layer = {'schema': 1, 'rows': [{'match_key': keys[0], 'kickoff_utc': '2026-12-11T01:45:00Z'},
                                           {'match_key': keys[1], 'kickoff_utc': '2026-12-10T18:00:00Z'}]}
            centre = {'matches': [{'match_key': keys[0]}, {'match_key': keys[1]}]}
            for name, doc in (('data/kickoff_reread_queue.json', queue), ('match_channels.json', channels),
                              ('fixture_layer.json', layer), ('match_center.json', centre)):
                with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                    json.dump(doc, f, ensure_ascii=False)
            html = day_html([dict(mid='1', hh='20', mm='00', mer='م', ids=['1', '2']),
                             dict(mid='2', hh='17', mm='45', mer='م', ids=['3', '4'])])
            old = w.ydf.fetch
            w.ydf.fetch = lambda url, data=None, **kw: html
            try:
                rc = w.main(['--root', d, '--gap', '0', '--now', '2026-12-09T00:00:00Z'])
            finally:
                w.ydf.fetch = old
            self.assertEqual(rc, 0)
            with open(os.path.join(d, 'match_channels.json'), encoding='utf-8') as f:
                ch = json.load(f)
            with open(os.path.join(d, 'fixture_layer.json'), encoding='utf-8') as f:
                ly = json.load(f)
            with open(os.path.join(d, 'data/kickoff_reread_worker.json'), encoding='utf-8') as f:
                st = json.load(f)
            with open(os.path.join(d, 'match_center.json'), encoding='utf-8') as f:
                ctr = json.load(f)

        by = {m['match_key']: m for m in ch['matches']}
        agreed = by[keys[0]]
        self.assertEqual(agreed['kickoff_source'], DAY_URL)
        self.assertEqual(agreed['kickoff_source_read_at'], '2026-12-09T00:00:00Z')
        self.assertEqual(agreed['kickoff_sources'][0]['value_utc'], '2026-12-11T01:45:00Z')

        moved_key = '2026-12-11|04:00|ys:1|ys:2'
        self.assertIn(moved_key, by, 'a different time on the listing must re-key the row, not add one')
        self.assertNotIn(keys[1], by)
        self.assertEqual(by[moved_key]['kickoff_utc'], '2026-12-11T04:00:00Z')
        # the retired key names the old time, so it is not a legacy key: it lands in rekeyed_from and in
        # rejected_legacy_keys with the reason (apply_match_channels_patch's own rule)
        self.assertEqual(by[moved_key].get('rekeyed_from'), keys[1])
        self.assertIn(keys[1], [j.get('key') for j in by[moved_key].get('rejected_legacy_keys') or []])

        rows = {r['match_key']: r for r in ly['rows']}
        self.assertEqual(rows[keys[0]]['source']['url'], DAY_URL)
        self.assertIn(moved_key, rows, 'the layer row moves with the correction')
        self.assertEqual(rows[moved_key]['source']['value_utc'], '2026-12-11T04:00:00Z')
        self.assertEqual(st['counts']['recorded'], 1)
        self.assertEqual(st['counts']['corrected'], 1)
        # a correction that stops at match_channels leaves the app's detail screen on a key nothing carries
        centre_keys = {r['match_key'] for r in ctr['matches']}
        self.assertIn(moved_key, centre_keys)
        self.assertNotIn(keys[1], centre_keys)
        self.assertEqual(st['counts']['moved_downstream'], {'match_center.json': 1})
        self.assertEqual(st['remaining_due'], 0)
        self.assertEqual(st['refused'], {})


class Record(unittest.TestCase):
    """A re-read that finds the same value: the page stays, the read time moves, the reads are all kept."""

    def test_the_newest_read_moves_the_read_time_and_the_page_stays(self):
        row = {'kickoff_source': 'https://page/1', 'kickoff_source_read_at': '2026-12-08T00:00:00Z',
               'kickoff_sources': [{'url': 'https://page/1', 'value_utc': 'V',
                                    'read_at_utc': '2026-12-08T00:00:00Z'}]}
        entry = w.read_entry('https://list?d', '2026-12-09T01:16:27Z', 'V')
        self.assertTrue(w.record_on_row(row, entry))
        self.assertEqual(row['kickoff_source'], 'https://page/1',
                         'a listing read must not replace the page the row already names')
        self.assertEqual(row['kickoff_source_read_at'], '2026-12-09T01:16:27Z')
        self.assertEqual(row['kickoff_sources'][0]['read_at_utc'], '2026-12-09T01:16:27Z')
        self.assertEqual(len(row['kickoff_sources']), 2)

    def test_the_same_read_twice_is_not_two_entries(self):
        row = {}
        entry = w.read_entry('https://l', '2026-12-09T01:16:27Z', 'V')
        w.record_on_row(row, entry)
        w.record_on_row(row, dict(entry))
        self.assertEqual(len(row['kickoff_sources']), 1)
        self.assertEqual(row['kickoff_source_read_at'], '2026-12-09T01:16:27Z')


class AnNAKeyStillNamesItsFixture(unittest.TestCase):
    """Owner 2026-12-09 (parent): pair_of returned (None, None) for `date|NA|...`, find_listed read that as "not in
    today's listing", and a fixture whose kickoff was never announced could never be re-read or learn its time."""

    def test_the_pair_comes_out_of_an_na_key(self):
        self.assertEqual(w.pair_of("2026-12-10|NA|ys:101752|ys:101745"), ("101752", "101745"))

    def test_a_timed_key_still_gives_its_pair(self):
        self.assertEqual(w.pair_of("2026-12-10|18:00|ys:101752|ys:101745"), ("101752", "101745"))

    def test_a_key_that_is_neither_shape_has_no_pair(self):
        self.assertEqual(w.pair_of("not a key"), (None, None))


if __name__ == '__main__':
    unittest.main()

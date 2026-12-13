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


def anchor_row(key, utc):
    """A row whose published time has a source behind it: the anchor a read measures its own zone on.

    Owner 2026-12-13 (parent): the display zone is measured per read on the rows whose time another source already
    fixes, so a read that is expected to convert anything needs at least two of these.
    """
    return {'match_key': key, 'kickoff_utc': utc,
            'kickoff_sources': [{'kind': 'listing_read', 'url': 'u0', 'read_at_utc': '2026-12-08T00:00:00Z',
                                 'value_utc': utc}]}


LA_ANCHORS = [anchor_row('2026-12-11|04:00|ys:1|ys:2', '2026-12-11T04:00:00Z'),
              anchor_row('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z')]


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
        out = w.plan(rows, self.listings(), published=LA_ANCHORS)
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
        out = w.plan(rows, self.listings(), published=LA_ANCHORS)
        self.assertEqual(out['recorded'], [])
        self.assertEqual(out['corrections'], [])
        self.assertEqual(len(out['refused']), 1)
        self.assertIn('not on the day listing', out['refused'][0]['why'])

    def test_the_read_says_which_zone_it_converted_in_and_what_clock_the_page_printed(self):
        """Pipeline parent 2026-12-10 (0226): twelve entries came from one read and every one was two hours from its
        row, and the record could not say which side was wrong because it did not say which zone the conversion used.
        A value with no origin can only be believed, never reviewed."""
        rows = [qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1)]
        out = w.plan(rows, self.listings(), published=LA_ANCHORS)
        entry = out['recorded'][0]['entry']
        self.assertEqual('America/Los_Angeles', entry['source_display_zone'], 'the zone the page itself printed')
        self.assertEqual('17:45 \u0645', entry['raw_clock'], 'the clock on the page, before any conversion')
        self.assertEqual('2026-12-10', entry['listing_day'])
        self.assertEqual('2026-12-11T01:45:00Z', entry['value_utc'])

    def test_a_listing_that_names_no_zone_is_recorded_as_zone_unknown(self):
        """A listing with no zone at all is a read that happened and a time nobody can convert.

        Owner 2026-12-12 (parent 22:17): a listing with no zone used to stop the read entirely, so the worker
        recorded 0 reads every cycle and the queue showed no read on any row - "no read happened" and "no read was
        recorded" looked the same for two days.

        Owner 2026-12-13 (parent): the zone is measured on the read, not assumed. A zone this project kept in its own
        clocks (Africa/Cairo) was written on such a read for one day, and the measurement showed it described nothing
        the page printed. A read with no zone and no rows to measure one on is now recorded as `zone_unknown`: it is
        a read that happened, it is on the queue and in the state, and no time is taken from it. What this test holds
        is unchanged - nothing is converted onto the row.
        """
        html = day_html([dict(mid='1', hh='20', mm='00', mer='\u0645', ids=['1', '2'])], zone=None)
        listings = {'2026-12-10': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                                   'read_at_utc': '2026-12-09T00:00:00Z', 'zone': None}}
        rows = [qrow('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', -1)]
        out = w.plan(rows, listings)
        self.assertEqual(out['corrections'], [], 'nothing is converted onto the row')
        self.assertEqual(out['recorded'], [], 'a read with no zone is not a recorded time')
        self.assertEqual(len(out['zone_unknown']), 1, 'the read is recorded, and says why it carried no zone')
        entry = out['zone_unknown'][0]['entry']
        self.assertEqual('zone_unknown', entry['source_display_zone_kind'])
        self.assertIsNone(entry['value_utc'], 'a clock with no zone is a number, not a time')
        self.assertEqual('20:00 \u0645', entry['raw_clock'], 'the clock the page printed is still recorded')
        self.assertIn('no zone that can be measured', entry['zone_unknown_why'])

    def test_a_day_that_was_not_read_is_not_a_refusal(self):
        rows = [qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1)]
        out = w.plan(rows, {})
        self.assertEqual(len(out['unread']), 1)
        self.assertEqual(out['refused'], [], 'a page that failed to load says nothing about the fixture')


class ShiftReplay(unittest.TestCase):
    url = w.ydf.DATE_URL + '?' + w.ydf.locale_date(dt.date(2026, 12, 12))
    first = '2026-12-08T12:32:24Z'
    second = '2026-12-10T16:18:34Z'
    key = '2026-12-12|17:00|ys:9888|ys:7943'
    ko = '2026-12-12T17:00:00Z'

    anchor_clocks = (('08', '00', 'م'), ('07', '00', 'م'))

    def listing(self, hour='12', zone='Asia/Riyadh'):
        # Owner 2026-12-13 (parent): the zone is measured on the read, so a test that expects the read to convert
        # anything carries two fixtures whose published times fix the zone this test declares. A read with no anchors
        # records nothing and moves nothing, and that is all a test without anchors can assert.
        self.anchors = []
        rows = [{'ids': ['9888', '7943'], 'clock': (hour, '00', 'م')}]
        for n, clock in enumerate(self.anchor_clocks):
            utc = w.ydf.kickoff_utc(dt.date(2026, 12, 12), clock, zone).strftime('%Y-%m-%dT%H:%M:%SZ')
            ids = [str(1111 * (n + 1)), str(2222 * (n + 1))]
            rows.append({'ids': ids, 'clock': clock})
            self.anchors.append(anchor_row('2026-12-12|00:00|ys:%s|ys:%s' % tuple(ids), utc))
        return {'2026-12-12': {'rows': rows, 'url': self.url, 'zone': zone, 'read_at_utc': self.second}}

    def test_thin_lecce_queue_uses_an_exact_published_fixture(self):
        q = qrow(self.key, self.ko, 0)
        src = w.read_entry(self.url, self.first, self.ko, 'America/Los_Angeles', '09:00 ص')
        published = dict(q, fixture_layer_source=src)
        unrelated = dict(published, match_key=self.key.replace('12-12', '12-19'))
        self.assertNotIn('fixture_layer_source', w.attach_source_history([q], {'matches': [unrelated]})[0])
        self.assertNotIn('fixture_layer_source', w.attach_source_history([q], {'matches': [published] * 2})[0])
        # Actual input shape: the queued row alone allows the bad move. The exact row has the previous reading.
        self.assertEqual('2026-12-12T09:00:00Z', w.plan([q], self.listing(), published=self.anchors)['corrections'][0]['kickoff_utc'])
        got = w.plan(w.attach_source_history([q], {'matches': [published, unrelated]}), self.listing(), published=self.anchors)
        # Owner 2026-12-12 (parent): the newest read wins. This used to assert that nothing was corrected and that
        # the 8-hour gap was a refusal - which made the OLDEST read the one that decided, and locked 33 rows whose
        # first read recorded the wrong display zone. The gap still means one of the two reads is a display zone; it
        # is the older one, and it is dropped here and named on the correction instead of blocking it.
        self.assertEqual(1, len(got['corrections']))
        self.assertEqual('2026-12-12T09:00:00Z', got['corrections'][0]['kickoff_utc'])
        self.assertEqual([], got['refused'])
        dropped = got['corrections'][0]['discarded_readings']
        self.assertEqual(1, len(dropped))
        self.assertEqual('2026-12-12T17:00:00Z', dropped[0]['value_utc'])
        self.assertEqual('America/Los_Angeles', dropped[0]['source_display_zone'])
        self.assertEqual(8, dropped[0]['zone_offset_hours'])
        self.assertIn('display zone', dropped[0]['why'])

    def test_repair_does_not_invent_a_read_for_either_correct_1730_row(self):
        for ids in ('ys:8456|ys:8455', 'ys:9864|ys:8634'):
            with self.subTest(ids=ids):
                current = '2026-12-12T17:30:00Z'
                old = '2026-12-12T09:30:00Z'
                row = {'match_key': '2026-12-12|17:30|' + ids, 'kickoff_utc': current,
                       'kickoff_corrected_from': old,
                       'fixture_layer_source': w.read_entry(self.url, self.first, current, 'America/Los_Angeles'),
                       'kickoff_sources': [w.read_entry(self.url, self.second, old, 'Asia/Riyadh')]}
                self.assertEqual([], w.repair_zone_shifted({'matches': [row]}))
                self.assertEqual(current, row['kickoff_utc'])

    def test_an_implausible_replacement_is_refused(self):
        q = dict(qrow(self.key, self.ko, 0), competition_ar='Serie A')
        hours = {'Serie A': ['13:00', '14:00', '15:00', '17:00', '19:45']}
        got = w.plan([q], self.listing(), competition_hours=hours, published=self.anchors)
        self.assertEqual([], got['corrections'])
        self.assertEqual('2026-12-12T09:00:00Z', got['refused'][0]['entry']['value_utc'])

    def test_verified_reschedule_has_a_pin_path_even_on_a_whole_hour(self):
        q = qrow(self.key, self.ko, 0)
        src = w.read_entry(self.url, self.first, self.ko, 'America/Los_Angeles', '09:00 ص')
        q['fixture_layer_source'] = src
        new = '2026-12-12T18:00:00Z'
        pin = {'home_team_id': 9888, 'away_team_id': 7943, 'date': '2026-12-12', 'kickoff_utc': new,
               'evidence': {'source_url': 'https://league.example/dated-fixture', 'read_at_utc': self.second,
                            'corroborated_by': ['https://club.example/dated-fixture']}}
        pins = {'corrections': [pin]}
        self.assertEqual(1, w.kp.apply([q], pins=pins)['corrected'])
        self.assertEqual(new, q['kickoff_utc'])
        got = w.plan([q], self.listing(hour='09', zone='America/Los_Angeles'), pins=pins, published=self.anchors)
        self.assertEqual([], got['corrections'])
        self.assertEqual(1, len(got['refused']))


class TheWindowIsReadNotApplied(unittest.TestCase):
    """Pipeline parent 2026-12-10 (0227): the queue's floor used to stop the read as well as the write, so a match
    kicking off today was never read - and today's matches are the ones whose time moves most. Inside 48h the read is
    recorded and the published time is kept; a disagreement is written on the row as a conflict."""

    def listings(self):
        html = day_html([dict(mid='1', hh='20', mm='00', mer='\u0645', ids=['1', '2']),
                         dict(mid='2', hh='17', mm='45', mer='\u0645', ids=['3', '4'])])
        return {'2026-12-10': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                               'read_at_utc': '2026-12-09T00:00:00Z',
                               'zone': w.ydf.listing_zone(html)}}

    def published_row(self, ko='2026-12-11T03:45:00Z', source=True, prev=None):
        """A row inside the publish window. `source` says whether the published time has anything behind it: with a
        source a disagreement is a conflict (nobody is above the other), without one it is a seed nobody read and
        the read corrects it."""
        sources = [{'kind': 'listing_read', 'url': 'https://old', 'read_at_utc': '2026-12-08T00:00:00Z',
                    'value_utc': prev or ko, 'source_display_zone': 'America/Los_Angeles',
                    'raw_clock': '07:45 \u0645'}] if source else None
        row = dict(qrow('2026-12-11|03:45|ys:3|ys:4', ko, -1), window='published')
        if sources:
            row['kickoff_sources'] = sources
            row['kickoff_source'] = 'https://old'
        return row

    def test_a_disagreement_inside_the_window_is_a_conflict_not_a_correction(self):
        # Pipeline parent 2026-12-10: the previous read sits 04:15Z, two and a half hours from this listing's 01:45Z,
        # because a whole-hour gap between two reads of one page is now refused as a display zone before it can
        # become a conflict. The conflict path is what this test is about.
        out = w.plan([self.published_row(prev='2026-12-11T04:15:00Z')], self.listings(), published=LA_ANCHORS)
        self.assertEqual([], out['corrections'], 'inside the window nothing re-keys and no time moves')
        self.assertEqual(1, len(out['conflicts']))
        c = out['conflicts'][0]
        self.assertEqual('2026-12-11|03:45|ys:3|ys:4', c['match_key'])
        self.assertEqual({'value_utc': '2026-12-11T01:45:00Z'}, c['rejected_reading'])
        self.assertEqual('2026-12-11T03:45:00Z', c['kept_time_utc'])
        self.assertEqual(-120, c['gap_minutes'], 'the read is two hours earlier; the gap is recorded, not judged')
        self.assertEqual('the_listing_states_another_minute_inside_the_publish_window', c['why'])
        self.assertEqual('America/Los_Angeles', c['entry']['source_display_zone'], 'the read still carries its zone')

    def test_an_agreeing_read_inside_the_window_is_recorded_as_before(self):
        row = dict(qrow('2026-12-11|01:45|ys:3|ys:4', '2026-12-11T01:45:00Z', -1), window='published')
        out = w.plan([row], self.listings(), published=LA_ANCHORS)
        self.assertEqual(['2026-12-11|01:45|ys:3|ys:4'], [r['match_key'] for r in out['recorded']])
        self.assertEqual([], out['conflicts'])

    def test_a_time_with_no_source_is_corrected_even_inside_the_window(self):
        """Pipeline parent 2026-12-10 (0227): a conflict means two readings, neither above the other. A row whose
        published time has no source is not that case - the other side is a seed nobody read - so the read corrects
        it, at any gap, and the row carries what it left and how far it moved."""
        out = w.plan([self.published_row(source=False)], self.listings(), published=LA_ANCHORS)
        self.assertEqual([], out['conflicts'], 'nothing to conflict with: the old time has no source')
        self.assertEqual(1, len(out['corrections']))
        c = out['corrections'][0]
        self.assertEqual('2026-12-11|01:45|ys:3|ys:4', c['new_key'])
        self.assertEqual(-120, c['gap_minutes'])
        self.assertEqual('published', c['window'])
        self.assertEqual(w.kp.REASON_REPLACED_BY_NEWER_READ, c['reason'])
        patched = w.correction_patch(c)['corrections'][0]['row']
        self.assertEqual('2026-12-11T03:45:00Z', patched['kickoff_corrected_from'], 'the value it left')
        self.assertEqual(-120, patched['kickoff_corrected_gap_minutes'], 'and how far it moved')
        self.assertEqual('2026-12-11T01:45:00Z', patched['kickoff_utc'])

    def test_a_name_is_not_a_source_behind_the_time(self):
        row = self.published_row(source=False)
        row['kickoff_source_names'] = ['filgoal']
        row['kickoff_source_times'] = {'filgoal': '2026-12-11T03:45:00Z'}
        self.assertFalse(w.has_a_source(row))
        row['kickoff_source'] = 'match_center'
        self.assertTrue(w.has_a_source(row))

    def test_the_conflict_lands_on_the_row_and_the_time_does_not_move(self):
        row = self.published_row(prev='2026-12-11T04:15:00Z')
        channels = {'matches': [row]}
        layer = {'rows': [{'match_key': row['match_key'], 'source': {}}]}
        c = w.plan([dict(row)], self.listings(), published=LA_ANCHORS)['conflicts'][0]
        counts, refusals, _landed = w.apply_plan({'recorded': [], 'conflicts': [c], 'corrections': [],
                                                  'refused': [], 'unread': []}, channels, layer)
        self.assertEqual(1, counts['conflicted'])
        self.assertEqual([], refusals)
        self.assertEqual('2026-12-11T03:45:00Z', row['kickoff_utc'], 'the published time is not touched')
        self.assertEqual('the_listing_states_another_minute_inside_the_publish_window',
                         row['kickoff_conflict']['why'])
        self.assertEqual(-120, row['kickoff_conflict']['gap_minutes'])
        self.assertEqual('2026-12-11T01:45:00Z', row['kickoff_sources'][0]['value_utc'],
                         'the read that disagreed is on the row, not thrown away')
        self.assertEqual('America/Los_Angeles', layer['rows'][0]['source']['source_display_zone'])

    def test_a_fresh_zoned_read_that_agrees_settles_the_conflict(self):
        row = self.published_row()
        row['kickoff_conflict'] = {'rejected_reading': {'value_utc': '2026-12-11T01:45:00Z'},
                                   'why': 'the_listing_states_another_minute_inside_the_publish_window',
                                   'kept_time_utc': '2026-12-11T03:45:00Z', 'gap_minutes': -120}
        entry = {'kind': 'listing_read', 'url': 'https://l', 'read_at_utc': '2026-12-10T01:00:00Z',
                 'value_utc': '2026-12-11T03:45:00Z', 'source_display_zone': 'America/Los_Angeles', 'raw_clock': '07:45 \u0645'}
        counts, _r, _l = w.apply_plan({'recorded': [{'match_key': row['match_key'], 'entry': entry}],
                                       'conflicts': [], 'corrections': [], 'refused': [], 'unread': []},
                                      {'matches': [row]}, {'rows': []})
        self.assertNotIn('kickoff_conflict', row, 'the read the doubt was waiting for arrived')
        self.assertEqual(1, counts['doubt_cleared'])

    def test_a_read_with_no_zone_does_not_clear_it(self):
        row = self.published_row()
        row['kickoff_conflict'] = {'rejected_reading': {'value_utc': 'x'}, 'why': 'the_read_states_a_time_and_names_no_zone',
                                   'kept_time_utc': '2026-12-11T03:45:00Z'}
        entry = {'kind': 'listing_read', 'url': 'https://l', 'read_at_utc': '2026-12-10T01:00:00Z',
                 'value_utc': '2026-12-11T03:45:00Z'}
        w.apply_plan({'recorded': [{'match_key': row['match_key'], 'entry': entry}],
                      'conflicts': [], 'corrections': [], 'refused': [], 'unread': []},
                     {'matches': [row]}, {'rows': []})
        self.assertIn('kickoff_conflict', row, 'a number with no zone cannot settle a doubt about a time')

    def test_the_window_rows_have_their_own_cap(self):
        published = [dict(qrow('2026-12-10|1%d:00|ys:%d|ys:%d' % (i, 10 + i, 20 + i),
                               '2026-12-10T1%d:00:00Z' % i, -1), window='published') for i in range(8)]
        ahead = [qrow('2026-12-2%d|15:00|ys:%d|ys:%d' % (i % 9, 40 + i, 50 + i),
                      '2026-12-2%dT15:00:00Z' % (i % 9), -1) for i in range(20)]
        got = w.due_rows({'rows': published + ahead}, {}, limit=12, today='2026-12-09')
        self.assertEqual(4, sum(1 for r in got if r.get('window') == 'published'))
        self.assertEqual(12, sum(1 for r in got if r.get('window') != 'published'),
                         'the 2..18 day queue keeps its full budget beside the window')


class ACorrectionIntoThePastIsMarked(unittest.TestCase):
    """Pipeline parent 2026-12-10 (0227): a read that moves an unfinished fixture to a time that has already passed
    is not refused - it is the only evidence there is - but it is counted and said out loud, because a page handing
    back a past kickoff for a match that has not finished is usually wrong about which fixture it is showing."""

    def row(self, state='scheduled'):
        return {'match_key': '2026-12-10|08:00|ys:1|ys:2', 'date': '2026-12-10',
                'kickoff_utc': '2026-12-10T08:00:00Z', 'match_state': state}

    def correction(self, ko):
        return {'retired_key': '2026-12-10|08:00|ys:1|ys:2', 'new_key': '2026-12-10|06:00|ys:1|ys:2',
                'kickoff_utc': ko, 'date': '2026-12-10', 'gap_minutes': -120, 'window': 'published',
                'entry': {'kind': 'listing_read', 'url': 'https://l', 'read_at_utc': '2026-12-10T10:00:00Z',
                          'value_utc': ko, 'source_display_zone': 'America/Los_Angeles', 'raw_clock': '10:00 \u0645'},
                'row_sources': [], 'reason': 'replaced_by_newer_read'}

    def run_plan(self, ko, state, now):
        row = self.row(state)
        counts, refusals, _ = w.apply_plan({'recorded': [], 'conflicts': [],
                                            'corrections': [self.correction(ko)],
                                            'refused': [], 'unread': []},
                                           {'matches': [row]}, {'rows': []},
                                           now=dt.datetime.strptime(now, '%Y-%m-%dT%H:%M:%SZ'))
        return counts, refusals

    def test_a_past_time_on_an_unfinished_fixture_is_counted_and_kept(self):
        counts, refusals = self.run_plan('2026-12-10T06:00:00Z', 'scheduled', '2026-12-10T10:00:00Z')
        self.assertEqual(1, counts['corrected'], 'the correction still lands')
        self.assertEqual(1, counts['corrected_into_the_past'])
        self.assertTrue(any('has already passed' in (r.get('why') or '') for r in refusals))

    def test_a_finished_fixture_has_a_result_and_its_time_is_history(self):
        counts, _ = self.run_plan('2026-12-10T06:00:00Z', 'finished', '2026-12-10T10:00:00Z')
        self.assertEqual(0, counts['corrected_into_the_past'])

    def test_a_future_time_is_not_marked(self):
        counts, _ = self.run_plan('2026-12-10T18:00:00Z', 'scheduled', '2026-12-10T10:00:00Z')
        self.assertEqual(0, counts['corrected_into_the_past'])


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
            centre = {'matches': [dict(anchor_row(keys[0], '2026-12-11T01:45:00Z')),
                                  dict(anchor_row('2026-12-10|22:00|ys:5|ys:6', '2026-12-10T22:00:00Z')),
                                  {'match_key': keys[1], 'kickoff_utc': '2026-12-10T18:00:00Z'}]}
            for name, doc in (('data/kickoff_reread_queue.json', queue), ('match_channels.json', channels),
                              ('fixture_layer.json', layer), ('match_center.json', centre)):
                with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                    json.dump(doc, f, ensure_ascii=False)
            html = day_html([dict(mid='1', hh='20', mm='00', mer='م', ids=['1', '2']),
                             dict(mid='2', hh='17', mm='45', mer='م', ids=['3', '4']),
                             dict(mid='3', hh='14', mm='00', mer='م', ids=['5', '6'])])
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


class TheZoneIsMeasuredPerRead(unittest.TestCase):
    """Owner 2026-12-13 (parent): the display zone is a property of the read, not of the site.

    Measured on the published file: the same listing printed its clocks in UTC-8 on 2026-12-08, UTC-6 on 2026-12-10
    and UTC-5 on 2026-12-13, while the zone it declared was Asia/Riyadh - so all 21 entries converted in the declared
    zone sat 4-8 hours from the time the centre holds for the same fixture. The zone is now measured on the rows whose
    time another source already fixes: the median offset, kept only when more than half the anchors agree within half
    an hour. No majority -> the read is recorded as zone_unknown and no time is taken from it.
    """
    day = dt.date(2026, 12, 13)

    def listing(self, clocks, zone='Asia/Riyadh'):
        fixtures = [dict(mid=str(n), hh=hh, mm=mm, mer=mer, ids=ids)
                    for n, ((hh, mm, mer), ids) in enumerate(clocks)]
        html = day_html(fixtures, zone=zone)
        return {'2026-12-13': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                               'read_at_utc': '2026-12-13T02:55:17Z', 'zone': w.ydf.listing_zone(html)}}

    def anchor(self, key, utc):
        return {'match_key': key, 'kickoff_utc': utc,
                'kickoff_sources': [{'kind': 'listing_read', 'url': 'u0', 'read_at_utc': '2026-12-08T00:00:00Z',
                                     'value_utc': utc}]}

    def test_four_rows_printed_in_utc_minus_five_are_read_in_utc_minus_five(self):
        clocks = [(('06', '30', '\u0635'), ['8543', '8686']),
                  (('07', '30', '\u0635'), ['1068865', '74659']),
                  (('08', '00', '\u0635'), ['9906', '10267']),
                  (('09', '00', '\u0635'), ['10204', '8668'])]
        rows = [qrow('2026-12-13|11:30|ys:8543|ys:8686', '2026-12-13T11:30:00Z', 0),
                qrow('2026-12-13|12:30|ys:1068865|ys:74659', '2026-12-13T12:30:00Z', 0),
                qrow('2026-12-13|13:00|ys:9906|ys:10267', '2026-12-13T13:00:00Z', 0),
                qrow('2026-12-13|14:00|ys:10204|ys:8668', '2026-12-13T14:00:00Z', 0)]
        published = [self.anchor(r['match_key'], r['kickoff_utc']) for r in rows]
        out = w.plan(rows, self.listing(clocks), published=published)
        self.assertEqual([], out['refused'], 'the four clocks convert to the time the centre already holds')
        self.assertEqual([], out['corrections'], 'a read that agrees with the published time moves nothing')
        self.assertEqual(sorted(r['match_key'] for r in out['recorded']), sorted(r['match_key'] for r in rows))
        entry = out['recorded'][0]['entry']
        self.assertEqual(5.0, entry['zone_offsets']['offset_hours'],
                         'the median of the four anchors: hours the printed clock is behind UTC')
        self.assertEqual(4, entry['zone_offsets']['anchors'])
        self.assertEqual(4, entry['zone_offsets']['agree'])
        self.assertEqual('UTC-05:00', entry['source_display_zone'], 'the clocks win over the declared label')
        self.assertEqual('measured_offset', entry['source_display_zone_kind'])
        self.assertEqual('Asia/Riyadh', entry['declared_zone_disagreed'])
        self.assertEqual({'2026-12-13T11:30:00Z', '2026-12-13T12:30:00Z', '2026-12-13T13:00:00Z',
                          '2026-12-13T14:00:00Z'}, {r['entry']['value_utc'] for r in out['recorded']})

    def test_the_anchors_come_from_the_centre_because_the_channel_row_carries_no_sources(self):
        """The queue row and the channel row carry the key and the time; the sources behind the time are on the centre.

        Owner 2026-12-13: the first run of this rule measured 0 anchors on every read - the anchor list was read off
        match_channels.json, whose rows carry no kickoff_sources at all - and the lane fell back to the declared zone
        it was meant to replace. The zone is measured on the centre, where the sources are.
        """
        clocks = [(('06', '30', '\u0635'), ['8543', '8686']), (('07', '30', '\u0635'), ['1068865', '74659'])]
        rows = [qrow('2026-12-13|11:30|ys:8543|ys:8686', '2026-12-13T11:30:00Z', 0),
                qrow('2026-12-13|12:30|ys:1068865|ys:74659', '2026-12-13T12:30:00Z', 0)]
        published = [self.anchor(r['match_key'], r['kickoff_utc']) for r in rows]
        out = w.plan(rows, self.listing(clocks), published=published)
        self.assertEqual([], out['refused'], 'the anchors on the centre measure the zone for rows that carry none')
        self.assertEqual(2, len(out['recorded']))
        entry = out['recorded'][0]['entry']
        self.assertEqual(5.0, entry['zone_offsets']['offset_hours'])
        self.assertEqual(2, entry['zone_offsets']['anchors'])
        self.assertEqual('UTC-05:00', entry['source_display_zone'])

    def test_no_offset_holds_for_more_than_half_the_anchors_so_the_read_carries_no_time(self):
        clocks = [(('06', '30', '\u0635'), ['8543', '8686']),
                  (('07', '30', '\u0635'), ['1068865', '74659']),
                  (('08', '00', '\u0635'), ['9906', '10267'])]
        rows = [qrow('2026-12-13|11:30|ys:8543|ys:8686', '2026-12-13T11:30:00Z', 0),
                qrow('2026-12-13|12:30|ys:1068865|ys:74659', '2026-12-13T14:30:00Z', 0),
                qrow('2026-12-13|13:00|ys:9906|ys:10267', '2026-12-13T09:00:00Z', 0)]
        published = [self.anchor(r['match_key'], r['kickoff_utc']) for r in rows]
        out = w.plan(rows, self.listing(clocks, zone=None), published=published)
        self.assertEqual([], out['corrections'])
        self.assertEqual([], out['recorded'])
        self.assertEqual(3, len(out['zone_unknown']))
        self.assertIn('no single offset holds for more than half', out['zone_unknown'][0]['why'])

    def test_a_read_with_no_measurable_zone_counts_zero_anchors_on_the_entry(self):
        """Owner 2026-12-13 (parent): the weak rule has to be countable from the published file.

        A read with fewer than two anchors falls back to the zone the page declares. The entry says so with
        `rule: declared_zone_no_measurement` and `anchors: 0`, so the number of reads that used the weak rule can be
        counted without opening a run log.
        """
        clocks = [(('06', '30', '\u0635'), ['8543', '8686'])]
        rows = [qrow('2026-12-13|11:30|ys:8543|ys:8686', '2026-12-13T11:30:00Z', 0)]
        out = w.plan(rows, self.listing(clocks))
        self.assertEqual([], out['corrections'], 'the weak rule moves nothing')
        self.assertEqual([], out['recorded'], 'a read with no measured zone is not a recorded time')
        entry = out['zone_unknown'][0]['entry']
        self.assertEqual('declared_zone_no_measurement', entry['zone_offsets']['rule'])
        self.assertEqual(0, entry['zone_offsets']['anchors'])
        self.assertEqual(0, entry['zone_offsets']['agree'])

    def test_a_page_that_declares_gmt_is_taken_as_it_stands(self):
        clocks = [(('07', '00', '\u0645'), ['9826', '10260'])]
        rows = [qrow('2026-12-13|19:00|ys:9826|ys:10260', '2026-12-13T19:00:00Z', 0)]
        out = w.plan(rows, self.listing(clocks, zone='UTC'), published=[self.anchor(rows[0]['match_key'], rows[0]['kickoff_utc'])])
        self.assertEqual(1, len(out['recorded']))
        entry = out['recorded'][0]['entry']
        self.assertEqual('2026-12-13T19:00:00Z', entry['value_utc'])
        self.assertEqual('page_declared_utc', entry['zone_offsets']['rule'])


class AZoneThatChangedWithTheSameClock(unittest.TestCase):
    """One fixture keeps one display zone: the same printed clock converted somewhere else is not a new reading.

    2026-12-12 17:42Z, commit 8174b733 moved seven fixtures nine hours earlier (18:00Z to 09:00Z twice, 20:00Z to
    11:00Z, 19:45Z to 10:45Z, 14:50Z to 05:50Z, 17:30Z to 08:30Z, 15:00Z to 06:00Z). Six of the seven rows were
    `kickoff_state: recorded` - a time more than one source recorded - and one read with source_count 1 replaced it.
    The clock the page printed never moved: `raw_clock` stayed `10:00 ص` through both reads while
    `source_display_zone` went America/Los_Angeles to Asia/Riyadh. 09:00Z is 11:00 in Cairo for a match in the
    Egyptian league, and no zone turns 12:00 into 18:00Z, so the reading came from somewhere other than the page it
    claimed. A read that changes the zone while the page says exactly what it said last time does not move the time.
    """
    url = w.ydf.DATE_URL + '?' + w.ydf.locale_date(dt.date(2026, 12, 14))
    first = '2026-12-10T22:14:55Z'
    second = '2026-12-12T17:42:00Z'
    key = '2026-12-14|18:00|ys:101745|ys:139526'
    ko = '2026-12-14T18:00:00Z'

    anchor_clocks = (('01', '00', 'م'), ('02', '00', 'م'))

    def listing(self):
        # Owner 2026-12-13 (parent): the zone is measured, so the read carries two fixtures whose published times fix
        # it in the zone this test declares; a read with no anchors moves nothing and would test nothing here.
        self.anchors = []
        rows = [{'ids': ['101745', '139526'], 'clock': ('10', '00', 'ص')}]
        for n, clock in enumerate(self.anchor_clocks):
            utc = w.ydf.kickoff_utc(dt.date(2026, 12, 14), clock, 'Asia/Riyadh').strftime('%Y-%m-%dT%H:%M:%SZ')
            ids = [str(1111 * (n + 1)), str(2222 * (n + 1))]
            rows.append({'ids': ids, 'clock': clock})
            self.anchors.append(anchor_row('2026-12-14|00:00|ys:%s|ys:%s' % tuple(ids), utc))
        return {'2026-12-14': {'rows': rows, 'url': self.url, 'zone': 'Asia/Riyadh', 'read_at_utc': self.second}}

    def test_a_zone_change_with_the_same_clock_does_not_move_the_time(self):
        q = qrow(self.key, self.ko, 0)
        src = w.read_entry(self.url, self.first, self.ko, 'America/Los_Angeles', '10:00 ص')
        published = dict(q, fixture_layer_source=src)
        got = w.plan(w.attach_source_history([q], {'matches': [published]}), self.listing(), published=self.anchors)
        self.assertEqual([], got['corrections'], 'the time must not move on a zone change alone')
        self.assertEqual(1, len(got['refused']))
        self.assertIn('Asia/Riyadh', got['refused'][0]['why'])
        self.assertIn('America/Los_Angeles', got['refused'][0]['why'])

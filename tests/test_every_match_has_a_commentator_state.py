#!/usr/bin/env python3
"""Every match carries a commentator state, and no state is written without the read behind it.

03:52 Cairo (parent): `pipeline/commentator_absent.json` is the only place that tells "we read
the source and it printed no commentator" apart from "nobody ever asked", and nothing in the repo wrote it - it
stopped at 2026-12-09T00:33. These tests hold the writer to three things: one row per match, a closed state set,
and a provenance on every state that makes a claim about a source.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('write_commentator_absent',
                                               os.path.join(ROOT, 'scripts', 'write_commentator_absent.py'))
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)


def centre(*matches):
    return {'built_from_sha': 'abc123', 'matches': list(matches)}


def match(key, **kw):
    rec = {'match_key': key, 'followed': True, 'kickoff_utc': '2026-12-10T15:45:00Z',
           'competition_ar': 'الدوري الإنجليزي', 'commentator_ar': ''}
    rec.update(kw)
    return rec


class OneRowPerMatch(unittest.TestCase):
    def test_every_match_gets_exactly_one_row(self):
        doc = W.build(centre(match('a'), match('b'), match('c')), {}, {}, [], {})
        self.assertEqual(len(doc['rows']), 3)
        self.assertEqual([r['match_key'] for r in doc['rows']], ['a', 'b', 'c'])
        self.assertEqual(doc['counts']['matches'], 3)
        self.assertEqual(sum(doc['counts']['by_state'].values()), 3)

    def test_a_state_nobody_declared_stops_the_writer(self):
        orig = W.state_for
        W.state_for = lambda rec, reads, resolved: ('invented_state', None, None)
        try:
            with self.assertRaises(SystemExit):
                W.build(centre(match('a')), {}, {}, [], {})
        finally:
            W.state_for = orig

    def test_an_empty_centre_never_writes_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'centre.json')
            out = os.path.join(d, 'absent.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump({'matches': []}, f)
            rc = W.main(['--centre', p, '--out', out])
            self.assertEqual(rc, 2)
            self.assertFalse(os.path.exists(out), 'an empty centre wrote an absent file')


class States(unittest.TestCase):
    def test_a_named_row_carries_no_reason(self):
        doc = W.build(centre(match('a', commentator_ar='عصام الشوالي')), {}, {}, [], {})
        row = doc['rows'][0]
        self.assertEqual(row['state'], 'named')
        self.assertNotIn('reason', row, 'a reason beside a name is a contradiction')
        self.assertEqual(row['commentator_ar'], 'عصام الشوالي')

    def test_a_page_that_printed_a_name_the_row_lacks_is_our_gap(self):
        fg = {'matches': {'a': {'source_url': 'https://www.filgoal.com/matches/1',
                                'read_at_utc': '2026-12-07T00:48:58Z',
                                'aux': {'commentator': 'خليل البلوشي'}}}}
        doc = W.build(centre(match('a')), {}, {}, [], fg)
        row = doc['rows'][0]
        self.assertEqual(row['state'], 'read_not_delivered')
        self.assertEqual(row['provenance']['name_read'], 'خليل البلوشي')
        self.assertEqual(row['provenance']['source_url'], 'https://www.filgoal.com/matches/1')

    def test_a_channel_with_no_commentator_says_exactly_that(self):
        ev = {'channels': [{'match_key': 'a', 'channel_ar': 'beIN Xtra 5', 'commentator_ar': 'غير مدرج',
                            'source_url': 'https://www.ysscores.com/ar/match/1',
                            'read_at_utc': '2026-12-10T12:00:00Z'}]}
        row = W.build(centre(match('a')), {}, ev, [], {})['rows'][0]
        self.assertEqual(row['state'], 'read_zero')
        self.assertEqual(row['reason'], 'channel_listed_commentator_not_listed')

    def test_a_page_with_no_broadcast_block_is_a_different_reason(self):
        fg = {'matches': {'a': {'source_url': 'https://www.filgoal.com/matches/2',
                                'read_at_utc': '2026-12-07T00:48:58Z',
                                'aux': {'datetime': '10 ديسمبر 2026 17:45'}}}}
        row = W.build(centre(match('a')), {}, {}, [], fg)['rows'][0]
        self.assertEqual(row['state'], 'read_zero')
        self.assertEqual(row['reason'], 'page_has_no_broadcast_block')

    def test_a_page_that_says_not_announced_yet_keeps_its_own_words(self):
        early = [{'match_key': 'a', 'read_at_utc': '2026-12-10T12:00:00Z', 'channel_state': 'named',
                  'channel_ar': 'beIN 1', 'commentator_raw': 'لم يعلن بعد',
                  'source_url': 'https://www.ysscores.com/ar/match/3', 'http_status': 200}]
        row = W.build(centre(match('a')), {}, {}, early, {})['rows'][0]
        self.assertEqual(row['reason'], 'source_says_not_announced_yet')

    def test_no_page_for_the_fixture_is_not_published(self):
        urls = {'matches': {'a': {'no_candidate': 'no page for this fixture in the day list'}}}
        row = W.build(centre(match('a')), urls, {}, [], {})['rows'][0]
        self.assertEqual(row['state'], 'not_published')
        self.assertEqual(row['reason'], 'not_published')

    def test_a_page_read_that_kept_only_the_channel_box_is_our_gap_not_a_verdict(self):
        early = [{'match_key': 'a', 'read_at_utc': '2026-12-09T22:12:44Z', 'channel_state': 'named',
                  'channel_ar': 'beIN Xtra 5', 'channel_raw': 'beIN Xtra 5', 'http_status': 200,
                  'source_url': 'https://www.ysscores.com/ar/match/9'}]
        row = W.build(centre(match('a')), {}, {}, early, {})['rows'][0]
        self.assertEqual(row['state'], 'read_no_commentator_field')
        self.assertEqual(row['reason'], 'read_no_commentator_field')
        self.assertTrue(row['provenance'].get('read_at_utc'))

    def test_nothing_read_at_all_is_never_read(self):
        row = W.build(centre(match('a')), {}, {}, [], {})['rows'][0]
        self.assertEqual(row['state'], 'never_read')
        self.assertEqual(row['reason'], 'not_read_in_window')

    def test_a_match_off_the_followed_list_needs_no_commentator(self):
        row = W.build(centre(match('a', followed=False)), {}, {}, [], {})['rows'][0]
        self.assertEqual(row['state'], 'outside_the_34')
        self.assertFalse(row['in_scope_34'])

    def test_every_claiming_state_carries_a_provenance(self):
        ev = {'channels': [{'match_key': 'a', 'channel_ar': 'beIN 1', 'commentator_ar': 'غير مدرج',
                            'source_url': 'u', 'read_at_utc': '2026-12-10T12:00:00Z'}]}
        urls = {'matches': {'b': {'no_candidate': 'x'}}}
        doc = W.build(centre(match('a'), match('b')), urls, ev, [], {})
        for row in doc['rows']:
            if row['state'] in ('read_zero', 'not_published', 'read_not_delivered',
                                'read_no_commentator_field'):
                self.assertTrue(row.get('provenance'), row['match_key'])


class Placeholders(unittest.TestCase):
    def test_a_placeholder_is_never_a_name(self):
        for v in ('غير مدرج', 'غير معروف', 'لم يعلن بعد', '', '   ', '-'):
            self.assertIsNone(W.real_name(v), v)
        self.assertEqual(W.real_name('عصام الشوالي'), 'عصام الشوالي')


if __name__ == '__main__':
    unittest.main()

"""The channels pass's per-match answer replaces what the satellite layer derived, for the matches it covers.

Owner 2026-12-11 (parent). The pass publishes `channels[]` per match_key with the pages each satellite line was read
from, and five rules: it replaces what the match carried; matches it does not carry are untouched; the order is
arabic, then local, then world; a line one reader saw is never presented as confirmed; and a match it could not find
keeps a not_found block with the sources that were read instead of disappearing.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import derive_match_satellite as D  # noqa: E402


def chan(name, scope, state, lines, cid='c1', commentator=None, access='satellite'):
    return {'channel': name, 'channel_ar': name, 'channel_id': cid, 'scope': scope, 'state': state,
            'access': access, 'commentator': commentator, 'satellites': lines}


def line(sat, pos, mhz, wits, state='confirmed'):
    return {'satellite': sat, 'position': pos, 'frequency_mhz': mhz, 'polarity': 'H', 'symbol_rate': 27500,
            'witnesses': wits, 'state': state}


class TheFeedReplacesWhatTheMatchCarried(unittest.TestCase):
    def test_a_channel_on_two_satellites_is_two_rows_with_their_witnesses(self):
        fm = {'match_key': 'k', 'channels_state': 'ok', 'channels': [chan('بي إن سبورت 1', 'arabic', 'confirmed', [
            line("Es'hail-2", '26.0E', 10810, [{'source': 'live-feed.net/tv-guide', 'url': 'u1', 'read_at_utc': 't1'},
                                               {'source': 'channels_frequencies.json', 'url': 'u2', 'read_at_utc': 't2'}]),
            line('Eutelsat 8 West B', '8.0W', 11013, [{'source': 'live-feed.net/tv-guide', 'url': 'u1',
                                                       'read_at_utc': 't1'}], 'single_witness')])]}
        rows, why = D.feed_broadcasts(fm)
        self.assertIsNone(why)
        self.assertEqual([(r['satellite'], r['frequency_mhz']) for r in rows],
                         [("Es'hail-2", 10810), ('Eutelsat 8 West B', 11013)])
        self.assertEqual(rows[0]['satellite_source_count'], 2)
        self.assertEqual(rows[1]['line_state'], 'single_witness')
        self.assertEqual(rows[1]['channel_state'], 'confirmed')
        # the witnesses are kept as they were read, not summarised
        self.assertEqual(rows[0]['witnesses'][1], {'source': 'channels_frequencies.json', 'url': 'u2',
                                                   'read_at_utc': 't2'})
        self.assertTrue(rows[0]['primary_line'])
        self.assertFalse(rows[1]['primary_line'])

    def test_the_order_is_arabic_then_local_then_world(self):
        fm = {'match_key': 'k', 'channels': [
            chan('World TV', 'world', 'confirmed', [line('A', '26.0E', 1, [{'source': 'x'}])], cid='w'),
            chan('Local TV', 'local', 'confirmed', [line('B', '26.0E', 2, [{'source': 'x'}])], cid='l'),
            chan('عربية', 'arabic', 'confirmed', [line('C', '26.0E', 3, [{'source': 'x'}])], cid='a')]}
        rows, _ = D.feed_broadcasts(fm)
        self.assertEqual([r['channel'] for r in rows], ['عربية', 'Local TV', 'World TV'])
        self.assertEqual([r['scope'] for r in rows], ['arabic', 'local', 'world'])

    def test_an_app_only_channel_carries_no_frequency_and_says_why(self):
        fm = {'match_key': 'k', 'channels': [chan('تطبيق ثمانية', 'arabic', 'app_only', [], cid=None, access='app')]}
        rows, _ = D.feed_broadcasts(fm)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['access'], 'app')
        self.assertIsNone(rows[0]['frequency_mhz'])
        self.assertIn('app_only', rows[0]['access_evidence'])

    def test_a_match_with_no_channel_is_not_found_and_not_a_list(self):
        rows, why = D.feed_broadcasts({'match_key': 'k', 'channels': [], 'channels_state': 'not_found'})
        self.assertIsNone(rows)
        self.assertEqual(why, 'not_found')

    def test_the_feed_file_on_disk_carries_the_five_rules(self):
        d = json.load(open(os.path.join(ROOT, 'pipeline', 'channels_freq_feed.json'), encoding='utf-8'))
        self.assertEqual(d.get('schema'), 'channels-freq-feed/1')
        self.assertEqual(len(d.get('matches') or []), 44)
        found = [m for m in d['matches'] if m.get('channels')]
        notfound = [m for m in d['matches'] if m.get('channels_state') == 'not_found']
        # the 14:51 pass: 35 matches carry a channel (27 of them a satellite line), 9 were read and had none
        self.assertEqual(len(found), 35)
        self.assertEqual(len(notfound), 9)
        self.assertEqual(sum(1 for m in found for c in m['channels'] if c.get('state') == 'app_only') > 0, True)
        for m in notfound:
            self.assertTrue(m.get('sources_read'), m['match_key'])   # a written reason, never an empty row
        # every satellite line keeps its witnesses
        for m in found:
            for c in m['channels']:
                for s in c.get('satellites') or []:
                    self.assertTrue(s.get('witnesses'), m['match_key'])

    def test_a_feed_with_broken_encoding_is_refused_rather_than_repaired_in_the_way(self):
        """Owner 2026-12-11 (parent): the pass repairs its own writer and fails its build on mojibake. This side does
        not repair it on the way in - a file that arrives double-encoded is refused, because a silent repair here
        would keep a broken writer alive on the other side."""
        raw = open(os.path.join(ROOT, 'pipeline', 'channels_freq_feed.json'), encoding='utf-8').read()
        for marker in ('Ø', 'Ã', 'â€'):
            self.assertNotIn(marker, raw, 'the feed file carries broken encoding; refuse it and report it')
        d = json.loads(raw)
        for m in d['matches']:
            for c in m.get('channels') or []:
                self.assertNotIn('commentator_encoding_note', c, m['match_key'])


if __name__ == '__main__':
    unittest.main()

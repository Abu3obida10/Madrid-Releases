"""The frequency review's decisions are applied by the builder, on every build.

Owner 2026-12-13 (parent): the review found 11 corrections and 7 conflicts over 68 channels. `main` is rebuilt every
few minutes, so a correction applied to the published file is undone by the next build; the rules live in
`build_kingofsat_channels.apply_sat_review` and the evidence in `pipeline/sat_freq_corrections.json`.

Four actions: replace a line (old values kept in `replaced_from`), remove a line (kept in `removed_lines`), add a
location, and publish a conflict's alternative beside the primary line instead of choosing between them. watania-1/2
are deferred by the parent's own words and are not applied.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('bk', os.path.join(ROOT, 'scripts', 'build_kingofsat_channels.py'))
bk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bk)


def line(position='7.3W', frequency=11514.0, polarity='V', satellite='Eutelsat 7 West A', **kw):
    out = {'satellite': satellite, 'position': position, 'frequency': frequency, 'polarity': polarity,
           'symbol_rate': 27500, 'fec': '2/3', 'system': 'DVB-S2 8PSK', 'encryption': 'clear'}
    out.update(kw)
    return out


def doc(*channels):
    return {'channels': [{'channel_id': cid, 'channel_ar': cid, 'kind': 'tv', 'satellites': lines}
                         for cid, lines in channels]}


def review(corrections, deferred=None):
    by = {}
    for c in corrections:
        by.setdefault(c['channel_id'], []).append(c)
    return by, [], '2026-12-13T09:20:00Z', deferred or []


class TheReviewIsApplied(unittest.TestCase):
    def test_a_line_is_replaced_and_the_old_values_stay_on_the_row(self):
        d = doc(('arryadia', [line(), line(position='25.5E', frequency=11180, satellite="Es'hail-1")]))
        corr = {'channel_id': 'arryadia', 'action': 'replace_line',
                'current': {'position': '7.3W', 'frequency': 11514, 'polarity': 'V'},
                'corrected': {'satellite': 'Eutelsat 7 West A', 'position': '7.0W', 'frequency': 11470.9,
                              'polarity': 'V', 'symbol_rate': 29950, 'fec': '3/4'},
                'reason': 'contradicted', 'sources': [{'source': 'KingOfSat', 'url': 'u', 'read_at_utc': 't',
                                                       'what': 'w'}]}
        counts = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(counts['replace_line'], 1)
        lines = d['channels'][0]['satellites']
        self.assertEqual(len(lines), 2, 'a replacement must not change how many lines the channel has')
        new = [l for l in lines if l['frequency'] == 11470.9][0]
        self.assertEqual(new['replaced_from']['frequency'], 11514)
        self.assertEqual(new['replaced_from']['position'], '7.3W')
        self.assertEqual(new['replaced_reason'], 'contradicted')
        self.assertTrue(new['replaced_sources'])

    def test_a_line_is_removed_and_kept_readable_on_the_channel(self):
        d = doc(('alkassfour', [line(position='26.0E', frequency=10770, satellite="Es'hail-2")]))
        corr = {'channel_id': 'alkassfour', 'action': 'remove_line',
                'current': {'position': '26.0E', 'frequency': 10770, 'polarity': 'V'},
                'reason': 'contradicted: 10770 V carries Alkass Nine and Ten only',
                'removal_reason_code': None, 'sources': [{'source': 'KingOfSat', 'url': 'u'}]}
        counts = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(counts['remove_line'], 1)
        ch = d['channels'][0]
        self.assertEqual(ch['satellites'], [])
        self.assertEqual(ch['removed_lines'][0]['frequency'], 10770)
        self.assertIn('Alkass Nine', ch['removed_lines'][0]['reason'])

    def test_a_location_is_added_once(self):
        d = doc(('saudisport1', [line(position='26.0E', frequency=12131, satellite='Arabsat Badr 8')]))
        corr = {'channel_id': 'saudisport1', 'action': 'add_location',
                'corrected': {'satellite': 'Nilesat 201', 'position': '7.0W', 'frequency': 12148.8,
                              'polarity': 'H', 'symbol_rate': 27500, 'fec': '3/4'},
                'reason': 'incomplete', 'sources': [{'source': 'KingOfSat', 'url': 'u'}]}
        first = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(first['add_location'], 1)
        second = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(second['add_location'], 0)
        self.assertEqual(second['skipped_already_there'], 1, 'a second build added the same line again')
        self.assertEqual(len(d['channels'][0]['satellites']), 2)

    def test_a_conflict_publishes_both_values_and_chooses_neither(self):
        d = doc(('mbcaction', [line(frequency=11559, fec='5/6', primary_line=True)]))
        corr = {'channel_id': 'mbcaction', 'action': 'add_alternative', 'conflict_id': 'C12',
                'current': {'position': '7.3W', 'frequency': 11559, 'polarity': 'V'},
                'corrected': {'satellite': 'Eutelsat 7 West A', 'position': '7.3W', 'frequency': 11553.9,
                              'polarity': 'V', 'symbol_rate': 29949, 'fec': '3/4'},
                'reason': 'conflict C12', 'sources': [{'source': 'KingOfSat', 'url': 'u'}]}
        counts = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(counts['add_alternative'], 1)
        lines = d['channels'][0]['satellites']
        self.assertEqual(len(lines), 2, 'both values have to reach the screen')
        primary = [l for l in lines if l['frequency'] == 11559][0]
        alternative = [l for l in lines if l['frequency'] == 11553.9][0]
        self.assertTrue(primary.get('primary_line'), 'the recorded line keeps being the primary one')
        self.assertEqual(alternative['status'], 'open_alternative')
        self.assertFalse(alternative['primary_line'])
        self.assertEqual(alternative['conflict_id'], 'C12')

    def test_a_deferred_channel_is_not_touched(self):
        d = doc(('watania-1', [line(position='8.0W', frequency=12687.5, polarity='H')]))
        counts = bk.apply_sat_review(d, review([], deferred=[{'channel_id': 'watania-1', 'why': 'parent said so'}]))
        self.assertEqual(sum(v for k, v in counts.items() if not k.startswith('skipped')), 0)
        self.assertEqual(len(d['channels'][0]['satellites']), 1)
        self.assertEqual(d['sat_review']['deferred'][0]['channel_id'], 'watania-1')

    def test_a_line_that_is_not_there_is_counted_not_guessed(self):
        d = doc(('arryadia', [line()]))
        corr = {'channel_id': 'arryadia', 'action': 'remove_line',
                'current': {'position': '13.0E', 'frequency': 10872.5, 'polarity': 'V'}, 'reason': 'x'}
        counts = bk.apply_sat_review(d, review([corr]))
        self.assertEqual(counts['skipped_no_line'], 1)
        self.assertEqual(len(d['channels'][0]['satellites']), 1)

    def test_a_decimal_off_is_the_same_transponder_and_a_whole_mhz_is_not(self):
        self.assertTrue(bk._same_line(line(frequency=12245.2), {'position': '7.3W', 'frequency': 12245, 'polarity': 'V'}))
        self.assertFalse(bk._same_line(line(frequency=12246.3), {'position': '7.3W', 'frequency': 12245, 'polarity': 'V'}))

    def test_the_review_file_names_the_deferred_channels(self):
        review_doc = json.load(open(os.path.join(ROOT, 'pipeline', 'sat_freq_corrections.json'), encoding='utf-8'))
        deferred = {d['channel_id'] for d in review_doc.get('deferred') or []}
        self.assertEqual(deferred, {'watania-1', 'watania-2'},
                         'the two channels the parent said not to touch must not be in the applied set')
        applied = {c['channel_id'] for c in review_doc['corrections']}
        self.assertFalse(applied & deferred)


if __name__ == '__main__':
    unittest.main()

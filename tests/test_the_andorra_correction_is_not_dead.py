"""The أندورا kickoff correction has to point at a row that exists and at a time the layer itself read.

A correction file is a claim about a row and a kickoff. It goes stale silently: the row is re-keyed by another
lane, or the listing is re-read and the patch now carries a time nothing agrees with, and the applier reports
`absent` into a log while the fixture keeps the wrong day. So the two halves are checked here - the retired key is
in the file the applier reads, and the new key is the one the day layer read for the same match id.
"""
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PATCH = os.path.join(REPO, 'data', 'match_channels_patch_20261210_andorra.json')


class TheCorrectionIsNotDead(unittest.TestCase):

    def setUp(self):
        with open(PATCH, encoding='utf-8') as f:
            self.patch = json.load(f)
        self.corrections = self.patch['corrections']

    def test_the_retired_key_is_a_row_the_applier_will_find(self):
        # before the applier runs the retired key is a row; after it runs the same row carries the new key and
        # names the retired one in rekeyed_from (or legacy_keys), which is how a client holding the old key still
        # resolves. Both are the key being findable, which is what this guard is for: it fails only when the
        # retired key is nowhere in the file, the state where the correction has gone dead.
        with open(os.path.join(REPO, 'match_channels.json'), encoding='utf-8') as f:
            rows = json.load(f).get('matches') or []
        keys = {r.get('match_key') for r in rows}
        for c in self.corrections:
            retired = c['retired_key']
            carried = [r for r in rows
                       if r.get('rekeyed_from') == retired or retired in (r.get('legacy_keys') or [])]
            self.assertTrue(retired in keys or carried,
                            'the retired key is nowhere in the file: %s' % retired)
            for r in carried:
                self.assertEqual(r.get('match_key'), c['new_key'],
                                 'the retired key is carried by a row that is not the new key: %s' % r.get('match_key'))

    def test_the_new_time_is_what_the_day_layer_read_for_the_same_match_id(self):
        with open(os.path.join(REPO, 'pipeline', 'ys_day_layer.json'), encoding='utf-8') as f:
            layer = json.load(f)
        read = {}
        for s in (layer.get('skipped') or []) + (layer.get('rows') or []):
            if s.get('match_id') and s.get('match_key'):
                read.setdefault(str(s['match_id']), set()).add(s['match_key'])
        for c in self.corrections:
            mid = str((c['row'].get('kickoff_sources') or [{}])[-1].get('match_id') or '')
            if not mid or mid not in read:
                continue
            self.assertIn(c['new_key'], read[mid],
                          'the layer read %s for match %s, the patch says %s'
                          % (sorted(read[mid]), mid, c['new_key']))

    def test_the_correction_states_the_value_it_left(self):
        for c in self.corrections:
            self.assertTrue(c['row'].get('kickoff_corrected_from'))
            self.assertNotEqual(c['row']['kickoff_corrected_from'], c['row']['kickoff_utc'])


if __name__ == '__main__':
    unittest.main()

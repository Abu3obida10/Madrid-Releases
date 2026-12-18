"""A repeated key is a count, not a duplicate to drop.

Owner via main 2026-12-18 09:00 EET, after the frequencies lane was refused at the push (run 50242460784,
06:50:34Z): "the third test has to cover the case that scares me - two rows with the same key, one of them changes
(not removed). It must pass, because that is a content change, not a lost row. If the guard refuses it, the guard
blocks real updates."

pipeline/kingofsat_channels.json lists some rows twice: `TEST` on Badr 8 8 / 26.0E / 11786.0 / V appears twice,
identical in every field. Measured on the file at 06:50Z: 7,913 rows, 7,628 keys from
channel+satellite+position+frequency_mhz, 238 of those keys carrying more than one row. A guard that kept one row per
key would have read the second one as never having existed, so a list that lost a row looked like a list that was
always that size.
"""
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import guard_content_not_lost as guard

PATH = 'pipeline/kingofsat_channels.json'


def row(channel, freq, packages='X'):
    return {'channel': channel, 'satellite': 'Badr 8 8', 'position': '26.0E',
            'frequency_mhz': freq, 'polarity': 'V', 'symbol_rate_ksps': 27500,
            'packages': packages, 'encryption': 'Clear', 'country': 'Egypt'}


def doc(rows):
    return json.dumps({'schema': 'x', 'directory': rows}, ensure_ascii=False)


class TheGuardCountsWhatAKeyHolds(unittest.TestCase):

    def test_a_key_that_held_two_rows_and_now_holds_one_is_a_removal_named_by_that_key(self):
        base = doc([row('TEST', 11786.0), row('TEST', 11786.0), row('Sudan TV', 11842.3)])
        local = doc([row('TEST', 11786.0), row('Sudan TV', 11842.3)])
        out = guard.compare(PATH, base, local)
        self.assertEqual('rows:directory', out['kind'])
        self.assertEqual(1, len(out['missing']), out['missing'])
        self.assertIn('channel=TEST', out['missing'][0])
        self.assertIn('11786.0', out['missing'][0])
        self.assertTrue(out['missing'][0].endswith('#2'), out['missing'][0])

    def test_a_second_row_under_one_key_that_changes_a_field_outside_the_key_is_not_a_loss(self):
        base = doc([row('TEST', 11786.0, packages='OVERON'), row('TEST', 11786.0, packages='OVERON')])
        local = doc([row('TEST', 11786.0, packages='OVERON'), row('TEST', 11786.0, packages='NILESAT')])
        out = guard.compare(PATH, base, local)
        self.assertEqual([], out['missing'])
        self.assertEqual({'base_rows': 2, 'local_rows': 2, 'missing_rows': 0},
                         {k: out['counts'].get(k) for k in ('base_rows', 'local_rows', 'missing_rows')})

    def test_both_rows_under_one_key_are_indexed_not_one(self):
        rows = [row('TEST', 11786.0), row('TEST', 11786.0), row('Sudan TV', 11842.3)]
        _name, index = guard.rows_of(json.loads(doc(rows)), PATH)
        self.assertEqual(3, len(index))
        self.assertEqual(0, sum(1 for name in index if name.startswith('row#')), list(index))

if __name__ == '__main__':
    unittest.main()

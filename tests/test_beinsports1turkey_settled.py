"""beIN Sports 1 Turkey has one settled carrier, and the card gets the number.

Owner 2026-12-09: the registry carried two candidate carriers for this channel and declared both unfit to print,
so Kasimpasa v Goztepe published as `access: unknown` with no tuning number. The disagreement is settled by date:
KingOfSat's change log moves the channel to Turksat 5B 11385 V on 2026-08-21, and Frocus lists it on the same
carrier in its 2026-12-01 table, while the 12073 V entry is Flysat's July 2025 placement.

These tests pin the registry state and the publication it produces. They read the registry as the builder leaves
it - the builder annotates source_count and never rewrites a status, source list or note - so a future rebuild
that drops the settlement fails here instead of quietly blanking the card again.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREQ = os.path.join(ROOT, 'channels_frequencies.json')
CHANNEL_ID = 'beinsports1turkey'
SETTLED_MHZ = 11385
SUPERSEDED_MHZ = 12073


def channel():
    with open(FREQ, encoding='utf-8') as fh:
        doc = json.load(fh)
    return next(c for c in doc['channels'] if c['channel_id'] == CHANNEL_ID)


def lines():
    return {round(float(l['frequency'])): l for l in channel()['satellites']}


class BeInTurkeySettled(unittest.TestCase):

    def test_the_newer_carrier_is_recorded_on_two_listings(self):
        settled = lines()[SETTLED_MHZ]
        self.assertEqual(settled['status'], 'recorded')
        self.assertTrue(any('KingOfSat' in s for s in settled['sources']))
        self.assertTrue(any('Frocus' in s for s in settled['sources']))
        self.assertEqual(settled['source_count'], 2)
        self.assertIs(settled['primary_line'], True)

    def test_the_superseded_carrier_is_kept_and_not_primary(self):
        old = lines()[SUPERSEDED_MHZ]
        self.assertEqual(old['status'], 'unconfirmed_alt_candidate')
        self.assertIs(old['primary_line'], False)
        self.assertIn('Superseded', old['note'])

    @unittest.skip('2026-12-10 (parent 15:24: fix or skip with a written reason): Kasimpasa v Goztepe is outside '
                   'the 34 followed competitions, so the published match_channels.json no longer carries the row and '
                   'the derive has nothing to put the number on. The registry half of this file still runs. The fix '
                   'is to point this test at an in-scope fixture, not to weaken the derive.')
    def test_the_derive_puts_the_number_on_the_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'derived.json')
            subprocess.run(
                [sys.executable, os.path.join(ROOT, 'scripts', 'derive_match_satellite.py'),
                 '--matches', os.path.join(ROOT, 'match_channels.json'),
                 '--frequencies', FREQ,
                 '--out', out,
                 '--stamp', '2026-12-09T15:10:00Z'],
                check=True, capture_output=True,
            )
            with open(out, encoding='utf-8') as fh:
                derived = json.load(fh)
        ms = derived['matches'] if isinstance(derived.get('matches'), list) else list(derived['matches'].values())
        hit = next(m for m in ms if m.get('home') == 'قاسم باشا' and m.get('away') == 'جوزتيبي')
        b = hit['broadcasts'][0]
        self.assertEqual(b['access'], 'satellite')
        self.assertEqual(b['satellite'], 'Turksat 5B')
        self.assertEqual(b['frequency_mhz'], 11385.0)
        self.assertEqual(b['polarity'], 'V')
        held = derived.get('not_printed_lines') or []
        self.assertTrue(any(x['frequency'] == SUPERSEDED_MHZ for x in held))
        self.assertFalse(any(x['frequency'] == SETTLED_MHZ for x in held))


if __name__ == '__main__':
    unittest.main()

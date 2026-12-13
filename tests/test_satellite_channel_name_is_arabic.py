"""The card's channel name is Arabic or absent, never the source's Latin spelling.

eighteen channels reached the served satellite layer with the name the source wrote
(BEIN SPORTS 7, On Sport Plus, STC TV, beIN Sports HD 1 TR) although channels_frequencies.json carries the Arabic
name for every one of them. The cause was the substitution running only on a row that had just been resolved by
name: a row that arrived with a channel_id the registry already knew kept the source spelling. A Latin name that
resolves to no registry channel is dropped instead of printed.
"""
import shutil
import atexit
import json
import atexit
import os
import shutil
import tempfile
import write_attempt as wt  # noqa: E402

# the attempt record for a run belongs in a throwaway directory here, not in the repo's health/write_attempts/
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AR = lambda v: any('\u0600' <= ch <= '\u06ff' for ch in str(v or ''))  # noqa: E731


def derive(matches, freq, tmp):
    out = os.path.join(tmp, 'derived.json')
    subprocess.run(
        [sys.executable, os.path.join(ROOT, 'scripts', 'derive_match_satellite.py'),
         '--matches', matches, '--frequencies', freq, '--out', out, '--stamp', '2026-12-09T19:00:00Z',
         '--keep-empty-matches'],
        check=True, capture_output=True, env=CHILD_ENV,
    )
    with open(out, encoding='utf-8') as fh:
        return json.load(fh)


def broadcasts(doc):
    ms = doc['matches'] if isinstance(doc.get('matches'), list) else list(doc['matches'].values())
    for m in ms:
        for b in m.get('broadcasts') or []:
            yield m, b


class ChannelNameIsArabic(unittest.TestCase):

    def test_the_served_layer_carries_no_latin_channel_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = derive(os.path.join(ROOT, 'match_channels.json'),
                         os.path.join(ROOT, 'channels_frequencies.json'), tmp)
        latin = [(m.get('home'), b.get('channel')) for m, b in broadcasts(doc)
                 if b.get('channel') and not AR(b['channel'])]
        self.assertEqual(latin, [], 'a Latin channel name reached a match row: %r' % latin[:5])

    def test_a_known_id_takes_the_registry_arabic_name(self):
        reg = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
        bein = next(c for c in reg['channels'] if c['channel_id'] == 'beinsports7')
        with tempfile.TemporaryDirectory() as tmp:
            matches = os.path.join(tmp, 'matches.json')
            json.dump({'matches': [{
                'match_key': '2026-12-10|18:00|ys:1|ys:2', 'home_name_ar': 'أ', 'away_name_ar': 'ب',
                'kickoff_utc': '2026-12-10T18:00:00Z',
                'broadcasts': [{'channel': 'BEIN SPORTS 7', 'channel_id': 'beinsports7',
                                'commentator_ar': 'فلان'}],
            }]}, open(matches, 'w', encoding='utf-8'), ensure_ascii=False)
            doc = derive(matches, os.path.join(ROOT, 'channels_frequencies.json'), tmp)
        _m, b = next(iter(broadcasts(doc)))
        self.assertEqual(b['channel'], bein['channel_ar'])
        self.assertTrue(AR(b['channel']))
        # the source spelling is kept as evidence, not as the name
        self.assertEqual(b['channel_source_name'], 'BEIN SPORTS 7')

    def test_a_latin_name_with_no_registry_entry_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            matches = os.path.join(tmp, 'matches.json')
            json.dump({'matches': [{
                'match_key': '2026-12-10|18:00|ys:1|ys:2', 'home_name_ar': 'أ', 'away_name_ar': 'ب',
                'kickoff_utc': '2026-12-10T18:00:00Z',
                'broadcasts': [{'channel': 'Some Channel', 'channel_id': 'not-in-registry'}],
            }]}, open(matches, 'w', encoding='utf-8'), ensure_ascii=False)
            doc = derive(matches, os.path.join(ROOT, 'channels_frequencies.json'), tmp)
        _m, b = next(iter(broadcasts(doc)))
        self.assertIsNone(b['channel'])

    def test_an_arabic_source_name_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            matches = os.path.join(tmp, 'matches.json')
            json.dump({'matches': [{
                'match_key': '2026-12-10|18:00|ys:1|ys:2', 'home_name_ar': 'أ', 'away_name_ar': 'ب',
                'kickoff_utc': '2026-12-10T18:00:00Z',
                'broadcasts': [{'channel': 'بي إن سبورت 1', 'channel_id': 'beinsports1'}],
            }]}, open(matches, 'w', encoding='utf-8'), ensure_ascii=False)
            doc = derive(matches, os.path.join(ROOT, 'channels_frequencies.json'), tmp)
        _m, b = next(iter(broadcasts(doc)))
        self.assertEqual(b['channel'], 'بي إن سبورت 1')


if __name__ == '__main__':
    unittest.main()

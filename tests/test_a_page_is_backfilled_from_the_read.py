#!/usr/bin/env python3
"""A page that was already read is put back on the pair that carries its name - and only that page, only once.

2026-12-10: the ys lane writes a pair only when the row does not already carry the channel, so the
pairs written on earlier cycles kept `sources: ['ysscores']` while `channel_ys_layer.json` held the `url` and
`fetched_at` of the read that produced the name. Copying them back is recovering dropped evidence, not building
new evidence - which is why a heuristic candidate URL is not read here at all.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('backfill_pair_pages', os.path.join(ROOT, 'scripts',
                                                                                  'backfill_pair_pages.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

URL = 'https://www.ysscores.com/ar/match/6106292/x'
AT = '2026-12-06T01:19:42Z'
NAME = 'علي محمد علي'


def layer_row(**kw):
    r = {'match_key': 'k1', 'url': URL, 'fetched_at': AT, 'commentator': NAME, 'channel': 'بي إن سبورت 4'}
    r.update(kw)
    return r


def channels_row(pairs=None, key='k1'):
    return {'matches': [{'match_key': key, 'pairs': pairs if pairs is not None else
                         [{'channel': 'بي إن سبورت 4', 'commentator': NAME, 'sources': ['ysscores']}]}]}


def run(layer_rows, channels):
    return B.run({'matches': layer_rows}, channels)


class TheReadIsPutBack(unittest.TestCase):
    def test_an_empty_pair_takes_the_page_and_the_moment(self):
        ch = channels_row()
        c = run([layer_row()], ch)
        self.assertEqual(c['filled'], 1)
        p = ch['matches'][0]['pairs'][0]
        self.assertEqual(p['source_url'], URL)
        self.assertEqual(p['checked_at'], AT)
        self.assertEqual(p['commentator_read_at_utc'], AT)

    def test_a_second_run_writes_nothing(self):
        ch = channels_row()
        run([layer_row()], ch)
        c = run([layer_row()], ch)
        self.assertEqual(c['filled'], 0)
        self.assertEqual(c['kept_existing'], 1)

    def test_a_page_already_there_is_never_replaced(self):
        ch = channels_row([{'channel': 'بي إن سبورت 4', 'commentator': NAME, 'sources': ['ysscores'],
                            'source_url': 'https://elsewhere/1', 'checked_at': '2026-12-01T00:00:00Z'}])
        c = run([layer_row()], ch)
        self.assertEqual(ch['matches'][0]['pairs'][0]['source_url'], 'https://elsewhere/1')
        self.assertEqual(c['kept_existing'], 1)

    def test_another_mans_name_is_not_this_page(self):
        ch = channels_row([{'channel': 'بي إن سبورت 4', 'commentator': 'حفيظ دراجي', 'sources': ['ysscores']}])
        c = run([layer_row()], ch)
        self.assertEqual(c['filled'], 0)
        self.assertNotIn('source_url', ch['matches'][0]['pairs'][0])

    def test_a_pair_for_another_channel_is_not_filled(self):
        ch = channels_row([{'channel': 'بي إن سبورت 1', 'commentator': NAME, 'sources': ['ysscores']}])
        c = run([layer_row()], ch)
        self.assertEqual(c['filled'], 0)
        self.assertEqual(c['other_channel'], 1)

    def test_a_read_with_no_page_fills_nothing(self):
        c = run([layer_row(url=None)], channels_row())
        self.assertEqual(c['filled'], 0)
        self.assertEqual(c['no_page_on_the_read'], 1)

    def test_a_fixture_that_is_not_on_the_row_is_counted_not_filled(self):
        c = run([layer_row()], channels_row(key='k2'))
        self.assertEqual(c['filled'], 0)
        self.assertEqual(c['no_pair'], 1)

    def test_legacy_keys_find_the_row(self):
        ch = channels_row()
        ch['matches'][0]['legacy_keys'] = ['old-k1']
        self.assertEqual(run([layer_row(match_key='old-k1')], ch)['filled'], 1)


if __name__ == '__main__':
    unittest.main()

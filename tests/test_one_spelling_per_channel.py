"""One channel is one string in match_channels.json, keyed the way the registry keys it.

Pipeline parent 2026-12-11: the served file carried 2 keys with two spellings each - one casing difference
alone, one punctuation difference. A consumer that keys a channel by the string it reads sees one channel as
two. The rule is frequency, then first appearance, so no channel is named by hand.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_display as cd  # noqa: E402


def row(*channels):
    return {'channel': channels[0] if channels else None,
            'pairs': [{'channel': c} for c in channels]}


class OneSpellingPerKey(unittest.TestCase):
    def test_a_casing_difference_is_one_channel(self):
        rows = [row('BEIN SPORTS XTRA 1', 'BEIN SPORTS XTRA 1'), row('beIN SPORTS XTRA 1')]
        stats = cd.one_spelling(rows)
        self.assertEqual(stats['keys_with_more_than_one_spelling'], 1)
        self.assertEqual(stats['keys_with_more_than_one_spelling_after'], 0)
        got = {p['channel'] for r in rows for p in r['pairs']}
        self.assertEqual(len(got), 1, got)

    def test_the_more_used_spelling_wins(self):
        rows = [row('MBC شاهد رياضة'), row('MBC شاهد رياضة'), row('MBC شاهد | رياضة')]
        cd.one_spelling(rows)
        got = {p['channel'] for r in rows for p in r['pairs']}
        self.assertEqual(got, {'MBC شاهد رياضة'})

    def test_a_tie_keeps_the_first_seen_and_is_stable(self):
        rows = [row('beIN 1'), row('BEIN 1')]
        cd.one_spelling(rows)
        first = {p['channel'] for r in rows for p in r['pairs']}
        cd.one_spelling(rows)
        second = {p['channel'] for r in rows for p in r['pairs']}
        self.assertEqual(first, second)
        self.assertEqual(len(first), 1)

    def test_two_different_channels_are_not_merged(self):
        rows = [row('beIN SPORTS 1'), row('beIN SPORTS 2')]
        stats = cd.one_spelling(rows)
        self.assertEqual(stats['keys_with_more_than_one_spelling'], 0)
        self.assertEqual(stats['pairs_rewritten'], 0)

    def test_the_published_file_has_one_spelling_per_key(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
        rows = doc.get('matches') or []
        dup = [k for k, s in cd._spellings(rows).items() if len(s) > 1]
        self.assertEqual(dup, [])


if __name__ == '__main__':
    unittest.main()

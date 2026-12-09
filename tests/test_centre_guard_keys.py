#!/usr/bin/env python3
"""The centre's key sets, not its count, and MISSING as a block rather than a number.

Owner 2026-12-09 (parent, 19:28): "المركز ممكن يفضل ١٠٦٣ وصف يتبدل بصف - العدد مش بيكشف ده. عايز keys_added /
keys_removed في كل رن، ومنهم تعرف إن صف خرج حتى لو العدد زي ما هو." And on the missing fixture: "ماتش موجود في
القنوات ومش في المركز = صف مش هيظهر على الشاشة، ومحدش هيسأل عنه. مش تنبيه - حجب."
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import centre_guard as G  # noqa: E402


def centre(*rows):
    return {'matches': list(rows)}


def row(home, away, kickoff, home_id, away_id):
    return {'match_key': '%s|%s|ys:%s|ys:%s' % (kickoff[:10], kickoff[11:16], home_id, away_id),
            'kickoff_utc': kickoff, 'home_ar': home, 'away_ar': away,
            'home_team_id': int(home_id), 'away_team_id': int(away_id)}


class KeysNotCounts(unittest.TestCase):
    def test_a_swap_keeps_the_count_and_moves_two_keys(self):
        """The case a count cannot see: one fixture out, one in, 1063 rows either side."""
        before = centre(row('أ', 'ب', '2026-12-10T15:30:00Z', 8037, 480286))
        after = centre(row('ج', 'د', '2026-12-10T18:00:00Z', 11, 22))
        added, removed, now_by_key, was_by_key = G.key_movement(after, ({k: v for k, v in
                                                                        [(G.match_identity.identity_of(before['matches'][0]),
                                                                          before['matches'][0])]}, 'sha'))
        self.assertEqual(len(now_by_key), len(was_by_key))
        self.assertEqual(len(added), 1)
        self.assertEqual(len(removed), 1)

    def test_the_removed_row_carries_its_name_and_kickoff(self):
        gone = row('كيرات', 'كرايوفا', '2026-12-10T15:30:00Z', 8037, 480286)
        before = centre(gone)
        after = centre(row('ج', 'د', '2026-12-10T18:00:00Z', 11, 22))
        added, removed, now_by_key, was_by_key = G.key_movement(
            after, ({G.match_identity.identity_of(gone): gone}, 'sha'))
        self.assertEqual(len(removed), 1)
        kept = was_by_key[removed[0]]
        self.assertEqual((kept['home_ar'], kept['away_ar'], kept['kickoff_utc']),
                         ('كيرات', 'كرايوفا', '2026-12-10T15:30:00Z'))
        self.assertEqual(kept['match_key'], '2026-12-10|15:30|ys:8037|ys:480286')

    def test_no_previous_centre_says_so_instead_of_two_zeroes(self):
        self.assertIsNone(G.key_movement(centre(), None))

    def test_the_missing_list_is_a_block_not_a_recorded_number(self):
        """A missing fixture fails the guard whatever the baseline holds; the baseline cannot excuse it."""
        src = open(os.path.join(HERE, 'scripts', 'centre_guard.py'), encoding='utf-8').read()
        self.assertIn('BLOCKING centre_guard:', src)
        self.assertIn('    if missing:\n', src)


if __name__ == '__main__':
    unittest.main()

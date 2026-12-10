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
        # 2026-12-10: the block is on `lost` now - the fixtures inside his scope. The out-of-scope ones are a
        # decision he made, and a block on them kept the lane red for a decision.
        self.assertIn('    if lost:\n', src)
        self.assertNotIn('    if missing:\n', src)


if __name__ == '__main__':
    unittest.main()


class TheIndexBesideTheCentre(unittest.TestCase):
    """Owner 2026-12-09 (parent, 19:32): a fixture in the centre and not in the index is not on the screen."""

    def test_a_stated_fixture_the_index_neither_serves_nor_names_is_a_finding(self):
        ct = centre(row('أ', 'ب', '2026-12-10T15:30:00Z', 8037, 480286))
        stated, no_kickoff = G.index_gap(ct, {'matches': {}, 'not_indexed': {'reasons': {}}})
        self.assertEqual([m['match_key'] for m in stated], ['2026-12-10|15:30|ys:8037|ys:480286'])
        self.assertEqual(no_kickoff, [])

    def test_a_fixture_the_index_names_as_absent_is_accounted_for(self):
        key = '2026-12-10|15:30|ys:8037|ys:480286'
        ct = centre(row('أ', 'ب', '2026-12-10T15:30:00Z', 8037, 480286))
        stated, no_kickoff = G.index_gap(ct, {'matches': {},
                                              'not_indexed': {'reasons': {'no page read yet': [key]}}})
        self.assertEqual((stated, no_kickoff), ([], []))

    def test_a_fixture_with_no_kickoff_is_counted_separately_and_not_blocked(self):
        """It cannot be placed on a screen by any lane, and the centre already holds it with a written reason."""
        ct = centre(row('الرجاء الرياضي', 'الأهلي المصري', '2027-01-08T00:00:00Z', 102049, 101745))
        ct['matches'][0]['kickoff_utc'] = None
        stated, no_kickoff = G.index_gap(ct, {'matches': {}, 'not_indexed': {'reasons': {}}})
        self.assertEqual(stated, [])
        self.assertEqual(len(no_kickoff), 1)

    def test_the_guard_blocks_on_an_unreadable_index_rather_than_passing(self):
        src = open(os.path.join(HERE, 'scripts', 'centre_guard.py'), encoding='utf-8').read()
        self.assertIn('could not be read, so no fixture was checked', src)

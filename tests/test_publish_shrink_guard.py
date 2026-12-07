"""A publish is refused when a value the live copy carries exists nowhere in the local copy, and a removed
duplicate is not a loss.

Owner 2026-12-07. The publisher's shrink guard compared a COUNT of non-null values, and a count cannot tell a
value that was lost from a duplicate that was removed. team_canon.json carried the same merged_from name 14-15
times for 21 teams, accumulated across cycles, so a clean rebuild of the same 746 teams with the same content
held 3563 values against the live 3845 and the guard refused to publish it.

The comparison is now on the parsed values: {"a": 1, "b": 2} and {"b": 2, "a": 1} are one value, 1 and "1" are
two, and a value repeated in the live copy that survives once locally is still there. A stamp or a content
digest is bookkeeping, not data, so those keys are not compared at all.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'publish'))
import pub_api  # noqa: E402


def canon_live():
    return {'teams': [{'cid': 'ys:101668', 'names_ar': ['بيترو أتلتيكو'],
                       'merged_from': ['fm:101668'] * 15}]}


class ShrinkGuard(unittest.TestCase):
    def test_removing_a_repeated_value_is_not_a_loss(self):
        local = {'teams': [{'cid': 'ys:101668', 'names_ar': ['بيترو أتلتيكو'],
                            'merged_from': ['fm:101668']}]}
        self.assertEqual(pub_api.values_lost(local, canon_live()), [])

    def test_the_live_counts_are_kept_for_the_report(self):
        live = {'x': ['a', 'a', 'a']}
        self.assertEqual(pub_api.value_counts(live)[pub_api.value_key('a')], ['a', 3])

    def test_a_value_that_exists_nowhere_locally_is_a_loss(self):
        local = {'teams': [{'cid': 'ys:101668', 'names_ar': [], 'merged_from': ['fm:101668']}]}
        lost = pub_api.values_lost(local, canon_live())
        self.assertEqual([v for v, _ in lost], ['بيترو أتلتيكو'])
        self.assertEqual(lost[0][1], 1)

    def test_a_dropped_team_is_a_loss_even_when_the_totals_look_close(self):
        self.assertTrue(pub_api.values_lost({'teams': []}, canon_live()))

    def test_a_value_that_differs_only_in_type_is_a_loss(self):
        self.assertEqual(pub_api.values_lost({'n': '1'}, {'n': 1}), [(1, 1)])
        self.assertEqual(pub_api.values_lost({'n': 1}, {'n': '1'}), [('1', 1)])

    def test_key_order_is_not_part_of_a_value(self):
        self.assertEqual(pub_api.values_lost({'r': {'a': 1, 'b': 2}}, {'r': {'b': 2, 'a': 1}}), [])

    def test_a_moved_stamp_or_digest_is_not_a_lost_value(self):
        live = {'teams': [], 'generated_at': '2026-12-06T01:00:00Z', 'content_sha256': 'a' * 64,
                'updated_at': '2026-12-06 01:00'}
        local = {'teams': [], 'generated_at': '2026-12-07T09:00:00Z', 'content_sha256': 'b' * 64,
                 'updated_at': '2026-12-07 09:00'}
        self.assertEqual(pub_api.values_lost(local, live), [])

    def test_a_null_leaf_is_not_a_value(self):
        self.assertEqual(pub_api.values_lost({}, {'x': None}), [])
        self.assertEqual(pub_api.values_lost({'x': None}, {}), [])

    def test_a_value_moved_to_another_row_is_not_a_loss(self):
        # the value still exists in the file; where it sits is the key check's business, not this one's
        live = {'teams': [{'cid': 'ys:1', 'names_ar': ['أ']}, {'cid': 'ys:2', 'names_ar': []}]}
        local = {'teams': [{'cid': 'ys:1', 'names_ar': []}, {'cid': 'ys:2', 'names_ar': ['أ']}]}
        self.assertEqual(pub_api.values_lost(local, live), [])


if __name__ == '__main__':
    unittest.main()

"""A run that registers nothing says which kind of nothing it was.

Owner 2026-12-19 (parent 21:17 EET): «`0 registered` نتيجة أو عطل، والاتنين بيطبعوا نفس السطر — فلما أشوف صفر مش
ممكن أعرف أنهي واحد» and «`names_filtered_out` معاه عدد كل فلتر على حدة».

The step ran on 2026-12-19T19:07:37Z with `132 name(s) on the cards, 0 registered` and a healthy exit code. Nothing
on that line said whether the source had nothing new or a filter was eating every name, so the lane was read as dead
and stayed dead in the reader's mind until the record was opened by hand.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import register_discovered_channels as rdc  # noqa: E402


class A_Zero_Registered_Says_Why(unittest.TestCase):
    def test_no_names_on_the_cards(self):
        out = rdc.registered_reason([], [], {'empty_key': 0, 'already_known': 0, 'clash': 0}, [])
        self.assertEqual(out['registered_reason'], 'nothing_on_the_cards')

    def test_every_name_already_known_carries_the_oldest_registry_date(self):
        rows = [{'channel_id': 'a', 'discovered': {'first_seen': '2026-01-02T00:00:00Z'}},
                {'channel_id': 'b', 'discovered': {'first_seen': '2025-11-30T00:00:00Z'}}]
        out = rdc.registered_reason(['x', 'y'], [], {'empty_key': 0, 'already_known': 2, 'clash': 0}, rows)
        self.assertEqual(out['registered_reason'], 'all_names_already_known')
        self.assertEqual(out['registry_oldest_first_seen'], '2025-11-30T00:00:00Z')

    def test_a_filter_that_ate_the_names_is_named_with_its_count(self):
        out = rdc.registered_reason(['x'], [], {'empty_key': 1, 'already_known': 0, 'clash': 0}, [])
        self.assertEqual(out['registered_reason'], 'names_filtered_out')
        self.assertEqual(out['dropped']['empty_key'], 1)

    def test_a_run_that_registered_something_says_so(self):
        out = rdc.registered_reason(['x'], [{'channel_id': 'x'}], {'empty_key': 0, 'already_known': 1, 'clash': 0}, [])
        self.assertEqual(out['registered_reason'], 'names_registered')


if __name__ == '__main__':
    unittest.main()

"""The h2h builder does not carry a marker for a ban the owner retired.

Owner 2026-12-17 (parent 10:22 Cairo): the one-shot unblock at 08:24Z was overwritten by the 08:32Z rebuild, because
the builder carries the previous document's rows forward and re-writes them whole. Measured on origin/main after that
rebuild: 226 of 446 rows carried `value_source_banned_host: www.fotmob.com` again, and 0 carried `unblocked_at`.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))


class ARetiredBanIsNotCarriedForward(unittest.TestCase):
    def test_the_builder_unblocks_the_rows_it_carries(self):
        with open(os.path.join(HERE, 'scripts', 'build_match_h2h.py'), encoding='utf-8') as f:
            src = f.read()
        kept = re.search(r"^\s*kept = \{.*$", src, re.M)
        self.assertIsNotNone(kept, 'the builder still builds its carried rows in `kept`')
        after = src[kept.end():kept.end() + 1200]
        self.assertIn('unblock_the_values_a_retired_policy_marked', after,
                      'the carried rows go through the one unblock rule before they are written')
        self.assertLess(src.index('kept = {'), src.index('unblock_the_values_a_retired_policy_marked'),
                        'the unblock runs on the carried rows, before the write')

    def test_the_shared_rule_clears_a_row_the_policy_no_longer_bans(self):
        import unblock_the_values_a_retired_policy_marked as U
        row = {'match_key': 'k', 'value_source_banned_host': 'www.fotmob.com',
               'value_source_banned_was': {'was': '/match/1'}}
        n, hosts = U.unblock({'fixtures': [row]})
        self.assertEqual((n, hosts), (1, {'www.fotmob.com': 1}))
        self.assertNotIn('value_source_banned_host', row)
        self.assertEqual(row['source_url'], 'https://www.fotmob.com/match/1')


if __name__ == '__main__':
    unittest.main()

"""The kickoff_source block publishes two numbers, each named for what it counts.

Owner 2026-12-11 (parent): the block carried one key called `count`, and it counted the rows that break the
source-versus-kind rule. A row whose kind is `conflicted` passes that rule, so a row that read 1 beside a counter
that read 0 was two different questions being read as one lie. The block now names both, and nothing is called
`count` on its own.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as C  # noqa: E402
import kickoff_policy as K  # noqa: E402


ROWS = [
    {'match_key': '2026-12-14|18:00|ys:1|ys:2', 'kickoff_source_kind': K.KIND_CONFLICTED},
    {'match_key': '2026-12-14|20:00|ys:3|ys:4', 'kickoff_source_kind': 'own_read'},
]


class TheBlockNamesBothNumbers(unittest.TestCase):
    def test_a_conflicted_row_is_not_counted_as_a_rule_break(self):
        out = C.kickoff_conflict_counts(ROWS, [])
        self.assertEqual(out['kind_conflicted']['count'], 1)
        self.assertEqual(out['rule_breaks']['count'], 0)

    def test_a_rule_break_is_not_counted_as_conflicted(self):
        breaks = [{'match_key': '2026-12-14|20:00|ys:3|ys:4', 'why': 'a value that is not a URL'}]
        out = C.kickoff_conflict_counts(ROWS, breaks)
        self.assertEqual(out['rule_breaks']['count'], 1)
        self.assertEqual(out['kind_conflicted']['count'], 1)
        self.assertEqual(out['rule_breaks']['first'][0]['match_key'], '2026-12-14|20:00|ys:3|ys:4')

    def test_neither_number_is_a_bare_count(self):
        out = C.kickoff_conflict_counts(ROWS, [])
        self.assertNotIn('count', out)
        for key in ('rule_breaks', 'kind_conflicted'):
            self.assertIn('counts', out[key], '%s has to say what it counts' % key)
            self.assertTrue(out[key]['counts'].strip())

    def test_the_numbers_name_their_rows(self):
        out = C.kickoff_conflict_counts(ROWS, [])
        self.assertEqual(out['kind_conflicted']['first'][0]['match_key'], '2026-12-14|18:00|ys:1|ys:2')


if __name__ == '__main__':
    unittest.main()

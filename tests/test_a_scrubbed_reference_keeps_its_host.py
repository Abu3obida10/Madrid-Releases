#!/usr/bin/env python3
"""A reference that was scrubbed still says which host it came from.

2026-12-17 (parent 11:53 Cairo). Measured on the served `match_h2h.json`: 226 rows published
`source_url: not_permitted_source` and `value_source_banned_host: None`. The scrub had done its job in the page file;
the build copied `source_url` alone, so the row said "not permitted" and named nobody. The marker travels with the
value or it is a word with nothing behind it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import publish_guard


class TheMarkerTravelsWithTheValue(unittest.TestCase):
    def test_a_carried_row_keeps_the_host_that_was_scrubbed(self):
        src = {'source_url': publish_guard.NOT_PERMITTED_SOURCE,
               'value_source_banned_host': 'www.fotmob.com',
               'value_source_banned_was': 'https://www.fotmob.com/match/1'}
        dst = publish_guard.carry_banned_marker({'source_url': src['source_url']}, src)
        self.assertEqual(dst['value_source_banned_host'], 'www.fotmob.com')
        self.assertEqual(dst['value_source_banned_was'], 'https://www.fotmob.com/match/1')

    def test_a_source_with_no_marker_does_not_gain_a_null(self):
        dst = publish_guard.carry_banned_marker({'source_url': 'x'}, {'source_url': 'x'})
        self.assertNotIn('value_source_banned_host', dst)

    def test_the_value_is_not_changed_by_carrying_the_marker(self):
        dst = publish_guard.carry_banned_marker({'source_url': 'kept'}, {'value_source_banned_host': 'h'})
        self.assertEqual(dst['source_url'], 'kept')


if __name__ == '__main__':
    unittest.main()

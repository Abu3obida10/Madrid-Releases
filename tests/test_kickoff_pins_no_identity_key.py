"""A pin's key is the key BEFORE the correction, and nothing may read it as an identity.

Owner 2026-12-09 (parent 09:58). `data/kickoff_pins.json` carried a field named `match_key` whose value was the key
being corrected, not the corrected one: 6 of 11 pins disagreed with their own `kickoff_utc`, one by two days, and two
pins were mirror images of each other (one moving 2026-12-13 to 12-14, one moving 12-14 to 12-13) with nothing in the
record to say which was the correction except `kickoff_utc`. `_pin_matches` used that key as a matching fallback, so
the field named "the match key" was also load-bearing identity.

It is `match_key_before` now and it is not an identity. A pin names its fixture by its two sides and its date, or by
its two sides inside a published window. Measured on the served centre with the fallback removed: 11 corrections, 0
unmatched - the same as with it, so it was never carrying a match on its own.
"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_policy as K  # noqa: E402

PINS = os.path.join(ROOT, 'data', 'kickoff_pins.json')


def _pins():
    with open(PINS, encoding='utf-8') as fh:
        return json.load(fh)


class NoPinCarriesAnIdentityKey(unittest.TestCase):
    def test_the_field_is_named_match_key_before(self):
        offenders = []
        for group in ('corrections', 'not_announced'):
            for rec in _pins().get(group) or []:
                if 'match_key' in rec:
                    offenders.append(rec.get('match_key'))
        self.assertEqual(offenders, [], 'a pin still carries `match_key`: %s' % offenders[:3])

    def test_the_policy_never_reads_the_pin_key(self):
        with open(os.path.join(ROOT, 'scripts', 'kickoff_policy.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIsNone(re.search(r"pin\s*\[\s*['\"]match_key['\"]\s*\]", src),
                          "kickoff_policy reads pin['match_key']")
        self.assertIsNone(re.search(r"pin\.get\(\s*['\"]match_key['\"]", src),
                          "kickoff_policy reads pin.get('match_key')")

    def test_a_pin_matches_by_sides_and_date_even_when_its_old_key_differs(self):
        pin = {'home_team_id': 101718, 'away_team_id': 101710, 'date': '2026-12-14',
               'match_key_before': '2026-12-13|16:35|ys:101718|ys:101710',
               'kickoff_utc': '2026-12-14T16:35:00Z'}
        rec = {'match_key': '2026-12-14|16:35|ys:101718|ys:101710', 'date': '2026-12-14',
               'home_team_id': '101718', 'away_team_id': '101710'}
        self.assertTrue(K._pin_matches(rec, pin))

    def test_a_pin_does_not_match_a_row_whose_sides_differ(self):
        pin = {'home_team_id': 101718, 'away_team_id': 101710, 'date': '2026-12-14',
               'match_key_before': '2026-12-13|16:35|ys:101718|ys:101710'}
        rec = {'match_key': '2026-12-14|16:35|ys:101718|ys:101710', 'date': '2026-12-14',
               'home_team_id': '479157', 'away_team_id': '101712'}
        self.assertFalse(K._pin_matches(rec, pin))


if __name__ == '__main__':
    unittest.main()

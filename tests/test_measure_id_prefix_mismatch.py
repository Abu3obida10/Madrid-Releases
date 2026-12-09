"""The measurement that has to exist before any repair of the fm:/ys: keys.

Owner 2026-12-09 (parent 10:32): «قياس قبل أي ترميم، ومفيش تغيير فيه». The case: `2026-12-06|16:00|fm:1799393|
fm:101668` carries the centre's `ys:` numbers under the other source's prefix, so the filler could not match it and
added a second row for the same fixture.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import measure_id_prefix_mismatch as M  # noqa: E402


class TheCountIsTheOneThatWasMeasured(unittest.TestCase):
    def test_an_fm_key_over_ys_numbers_is_counted(self):
        # the shape of the real file: both numbers of the fm: key are ys: ids in other rows
        rows = [{'match_key': '2026-12-06|16:00|fm:1799393|fm:101668', 'home': 'ويلييتي سبورت'},
                {'match_key': '2026-12-20|16:00|ys:1799393|ys:1111245', 'home': 'ويليتي'},
                {'match_key': '2026-11-29|16:00|ys:101668|ys:1111245', 'home': 'بيترو أتلتيكو'}]
        got = M.measure(rows)
        self.assertEqual(got['keyed_with_the_other_source_prefix'], 1)
        self.assertEqual(got['keys'][0]['match_key'], '2026-12-06|16:00|fm:1799393|fm:101668')

    def test_a_clean_file_counts_zero(self):
        rows = [{'match_key': '2026-12-20|16:00|ys:1799393|ys:1111245'}]
        self.assertEqual(M.measure(rows)['keyed_with_the_other_source_prefix'], 0)

    def test_a_ys_id_in_a_fotmob_field_is_counted(self):
        rows = [{'match_key': '2026-12-20|16:00|ys:1799393|ys:1111245'},
                {'match_key': '2026-12-21|16:00|ys:900|ys:901', 'fotmob_home_id': '1799393'}]
        got = M.measure(rows)
        self.assertEqual(got['rows_carrying_a_ys_id_in_a_fotmob_field'], 1)
        self.assertEqual(got['fields'][0]['value'], '1799393')

    def test_a_key_that_is_not_the_shape_is_left_alone(self):
        rows = [{'match_key': 'postponed|ys:1|ys:2'}, {'match_key': '2026-12-20|16:00|ys:1799393|ys:1111245'}]
        self.assertEqual(M.measure(rows)['keyed_with_the_other_source_prefix'], 0)


if __name__ == '__main__':
    unittest.main()

"""The coverage block: absent is not dropped."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import channel_listing_layer as c  # noqa: E402


def fixture(key, home, away, hours=5, channel=None):
    k = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)
    return {'match_key': key, 'kickoff_utc': k.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'home': home, 'home_name_ar': home, 'away': away, 'away_name_ar': away,
            'competition': 'الدوري المصري', 'channel': channel}


def card(home, away):
    return {'sport': 'football', 'home_ar': home, 'away_ar': away, 'home_en': home, 'away_en': away}


class CoverageBlockTest(unittest.TestCase):
    def test_mapped_dropped_absent(self):
        ms = [fixture('k1', 'الزمالك', 'المصري'),
              fixture('k2', 'بيراميدز', 'سموحة'),
              fixture('k3', 'الأهلي', 'بتروجت')]
        # k1 came through as a layer row, k2's card was on the page but the join refused it,
        # k3's competition is not on the page at all
        layer_rows = [{'match_key': 'k1'}]
        rows = [card('الزمالك', 'المصري'), card('بيراميدز', 'سموحة')]
        cov = c.coverage_block(rows, ms, layer_rows)
        by = {r['match_key']: r['page_status'] for r in cov['rows']}
        self.assertEqual(by, {'k1': 'mapped', 'k2': 'dropped', 'k3': 'absent'})
        self.assertEqual(cov['counts'], {'mapped': 1, 'dropped': 1, 'absent': 1})

    def test_rows_with_a_channel_are_not_targets(self):
        ms = [fixture('k1', 'الزمالك', 'المصري', channel='بي إن سبورت 1')]
        cov = c.coverage_block([], ms, [])
        self.assertEqual(cov['targets'], 0)

    def test_window_bounds(self):
        ms = [fixture('far', 'الزمالك', 'المصري', hours=30),
              fixture('past', 'الزمالك', 'المصري', hours=-10)]
        cov = c.coverage_block([], ms, [])
        self.assertEqual(cov['targets'], 0)


if __name__ == '__main__':
    unittest.main()

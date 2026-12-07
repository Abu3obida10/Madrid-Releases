"""A fixture the guide never mentions must be countable, or coverage cannot be answered.

Owner 2026-12-07: a fixture that is not on the day's page produces no entry anywhere - it never reaches dropped[] - so
"does this guide cover the Egyptian league" could not be answered from the file. Each round now records, for the fixtures
with no channel in the next 24 hours, whether the page mapped them, dropped them, mentioned them, or did not carry them.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_listing_layer as L  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 0, 0, tzinfo=dt.timezone.utc)


def fixture(key, home, away, hours=2, channel=None):
    ko = (NOW + dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')
    row = {'match_key': key, 'kickoff_utc': ko, 'home_name_ar': home, 'away_name_ar': away,
           'broadcasts': [], 'pairs': []}
    if channel:
        row['broadcasts'] = [{'channel': channel}]
    return row


class Coverage(unittest.TestCase):
    def test_the_four_states(self):
        pub = [fixture('k1', 'الأهلي', 'الزمالك'),      # mapped
               fixture('k2', 'إنبي', 'سموحة'),          # dropped
               fixture('k3', 'بيراميدز', 'المصري'),     # mentioned only
               fixture('k4', 'الاتحاد', 'المقاولون')]   # absent
        layer = {'matches': [{'home': 'الأهلي', 'away': 'الزمالك'}],
                 'dropped': [{'home': 'إنبي', 'away': 'سموحة'}]}
        page = 'بيراميدز المصري ... إنبي سموحة ... الأهلي الزمالك'
        cov = L.coverage_of(layer, pub, page, now_utc=NOW)
        states = {f['match_key']: f['state'] for f in cov['fixtures']}
        self.assertEqual(states, {'k1': 'mapped', 'k2': 'dropped', 'k3': 'mentioned', 'k4': 'absent'})
        self.assertEqual(cov['counts'], {'mapped': 1, 'dropped': 1, 'mentioned': 1, 'absent': 1})

    def test_a_fixture_that_already_has_a_channel_is_not_counted(self):
        pub = [fixture('k1', 'الأهلي', 'الزمالك', channel='الأولى')]
        self.assertEqual(L.coverage_of({'matches': [], 'dropped': []}, pub, '', now_utc=NOW)['fixtures'], [])

    def test_a_fixture_outside_the_window_is_not_counted(self):
        pub = [fixture('k1', 'الأهلي', 'الزمالك', hours=48)]
        self.assertEqual(L.coverage_of({'matches': [], 'dropped': []}, pub, '', now_utc=NOW)['fixtures'], [])

    def test_absent_says_it_is_not_a_miss_to_chase(self):
        cov = L.coverage_of({'matches': [], 'dropped': []}, [fixture('k1', 'الأهلي', 'الزمالك')], '', now_utc=NOW)
        self.assertIn('not a miss to chase', cov['question'])


if __name__ == '__main__':
    unittest.main()

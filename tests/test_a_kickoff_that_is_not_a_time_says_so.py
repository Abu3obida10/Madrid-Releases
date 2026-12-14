"""A fixture whose kickoff is not a time says so, instead of taking the run down.

Owner 2026-12-14 (parent 12:47 Cairo): centre rows carry `kickoff_utc: NA` for the 2027-01-xx fixtures. parse_utc
raised on them, find_game compared `(gt - kick)` with no time bound, and the AttributeError stayed latent only
because the candidate filter cut those rows before the comparison. The first NA fixture inside the window would have
taken the run down on a busy day.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

spec = importlib.util.spec_from_file_location('bme', os.path.join(ROOT, 'scripts', 'build_match_events.py'))
BME = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BME)


class AKickoffThatIsNotATimeSaysSo(unittest.TestCase):
    def test_na_is_none_not_an_exception(self):
        self.assertIsNone(BME.parse_utc('NA'))
        self.assertIsNone(BME.parse_utc(None))
        self.assertIsNone(BME.parse_utc(''))

    def test_a_real_time_still_parses(self):
        self.assertEqual(2026, BME.parse_utc('2026-12-14T19:00:00Z').year)

    def test_find_game_returns_a_reason_for_an_na_kickoff(self):
        BME.fixture_ids = lambda: {}
        match = {'match_key': '2027-01-15|17:00|h1|h2', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
                 'kickoff_utc': 'NA', 'competition_ar': 'الدوري المصري'}
        gid, cid, why = BME.find_game(match, {})
        self.assertIsNone(gid)
        self.assertIsNone(cid)
        self.assertEqual('kickoff_utc_is_not_a_time', why.get('reason'))
        self.assertEqual('NA', why.get('kickoff_utc'))


if __name__ == '__main__':
    unittest.main(verbosity=2)

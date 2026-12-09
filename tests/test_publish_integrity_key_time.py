"""A row's kickoff and its own match_key must say the same time.

Owner 2026-12-08 (parent): the centre and the channels both write `kickoff_utc`, and both carry the same time inside
`match_key`, and nothing compared the two. A row could therefore say 09-12 while its key said 10-12, and every
name-based join and every "today's fixtures" count follows one of the two without saying which.

Measured on the served files when this was added: three rows, all in match_channels.json and none in
match_center.json, so a rule written for the centre alone would have reported zero and looked like a pass.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('publish_integrity', os.path.join(ROOT, 'scripts',
                                                                                 'publish_integrity.py'))
pi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pi)


class TheKickoffAndTheKeyAgree(unittest.TestCase):
    def test_a_row_whose_kickoff_matches_its_key_is_not_reported(self):
        doc = {'matches': [{'match_key': '2026-12-10|15:00|ys:1|ys:2',
                            'kickoff_utc': '2026-12-10T15:00:00Z', 'home_ar': 'أ', 'away_ar': 'ب'}]}
        self.assertEqual(pi.key_time_problems(doc), [])

    def test_a_kickoff_on_another_day_is_reported(self):
        doc = {'matches': [{'match_key': '2026-12-10|15:00|ys:1|ys:2',
                            'kickoff_utc': '2026-12-09T15:00:00Z', 'home_name_ar': 'أ', 'away_name_ar': 'ب'}]}
        self.assertEqual([p[0] for p in pi.key_time_problems(doc)], ['2026-12-10|15:00|ys:1|ys:2'])

    def test_a_kickoff_at_another_time_is_reported(self):
        doc = {'matches': [{'match_key': '2027-01-03|15:15|ys:1|ys:2', 'kickoff_utc': '2027-01-03T14:00:00Z'}]}
        self.assertEqual(len(pi.key_time_problems(doc)), 1)

    def test_a_row_with_no_kickoff_is_saying_it_does_not_know_yet(self):
        doc = {'matches': [{'match_key': '2026-12-10|15:00|ys:1|ys:2', 'kickoff_utc': None}]}
        self.assertEqual(pi.key_time_problems(doc), [])

    def test_a_key_with_no_time_has_nothing_to_compare(self):
        doc = {'matches': [{'match_key': '2027-01-08|NA|ys:1|ys:2', 'kickoff_utc': '2027-01-08T18:00:00Z'}]}
        self.assertEqual(pi.key_time_problems(doc), [])

    def test_a_postponed_key_is_not_a_dated_key(self):
        doc = {'matches': [{'match_key': 'postponed|ys:1|ys:2', 'kickoff_utc': '2026-12-10T15:00:00Z'}]}
        self.assertEqual(pi.key_time_problems(doc), [])

    def test_both_served_files_are_checked(self):
        self.assertEqual(pi.KEY_TIME_FILES, {'match_center.json', 'match_channels.json'})

    def test_the_check_fails_the_run_not_just_prints(self):
        with open(os.path.join(ROOT, 'scripts', 'publish_integrity.py'), encoding='utf-8') as f:
            src = f.read()
        line = [l for l in src.splitlines() if l.strip().startswith('file_problems = bool(')][0]
        self.assertIn('key_time', line, 'the key check has to fail the run, not only print')
        self.assertIn('failed = file_problems', src, 'a problem in the files has to reach the exit code')


if __name__ == '__main__':
    unittest.main()

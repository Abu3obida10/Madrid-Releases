"""A resolved duplicate leaves one committed line: what was archived, what moved, and when.

Owner 2026-12-17 (parent): the archive lives in pipeline/orphan_details/, which is gitignored, so after the cycle the
only trace of a resolution was a served document that had quietly gained fields - and "what was removed today?" had
no answer. The line is the answer, and it is committed with the cycle that wrote it.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import resolve_duplicate_details as D  # noqa: E402


def served_doc():
    return {'schema': 'match-details/2', 'match_key': '2026-12-10|14:45|ys:1|ys:2',
            'kickoff_utc': '2026-12-10T14:45:00Z', 'competition_ar': 'الدوري المصري',
            'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'written_at': '2026-12-13T13:08:31Z',
            'venue': {'name_latin': 'Cairo Stadium', 'city': None}}


def orphan_doc():
    return {'schema': 'match-details/2', 'match_key': '2026-12-10|05:45|ys:1|ys:2',
            'kickoff_utc': '2026-12-10T05:45:00Z', 'competition_ar': 'الدوري المصري',
            'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'written_at': '2026-12-10T16:25:48Z',
            'venue': {'name_latin': 'Cairo International Stadium', 'city': 'Cairo'}}


class AResolutionIsRecorded(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'match_details'))
        with open(os.path.join(self.root, 'match_center.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': '2026-12-10|14:45|ys:1|ys:2',
                                    'kickoff_utc': '2026-12-10T14:45:00Z',
                                    'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي',
                                    'away_ar': 'الزمالك'}]}, fh, ensure_ascii=False)
        for name, body in (('2026_12_10_14_45_ys_1_ys_2.json', served_doc()),
                           ('2026_12_10_05_45_ys_1_ys_2.json', orphan_doc())):
            with open(os.path.join(self.root, 'match_details', name), 'w', encoding='utf-8') as fh:
                json.dump(body, fh, ensure_ascii=False, indent=1)

    def tearDown(self):
        self.tmp.cleanup()

    def lines(self):
        path = os.path.join(self.root, D.LOG)
        if not os.path.exists(path):
            return []
        with open(path, encoding='utf-8') as fh:
            return [l.rstrip('\n') for l in fh if l.strip()]

    def test_the_line_names_the_key_the_file_the_fields_and_the_time(self):
        self.assertEqual(D.main(['--root', self.root, '--write']), 0)
        lines = self.lines()
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertIn('2026-12-10|14:45|ys:1|ys:2', line)
        self.assertIn('resolved_from=2026_12_10_05_45_ys_1_ys_2.json', line)
        self.assertIn('fields_moved=1: venue.city', line)
        self.assertRegex(line, r'ts=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ')

    def test_a_dry_run_writes_no_line(self):
        self.assertEqual(D.main(['--root', self.root]), 0)
        self.assertEqual(self.lines(), [])

    def test_a_second_run_over_the_same_tree_adds_no_second_line(self):
        self.assertEqual(D.main(['--root', self.root, '--write']), 0)
        self.assertEqual(D.main(['--root', self.root, '--write']), 0)
        self.assertEqual(len(self.lines()), 1)


if __name__ == '__main__':
    unittest.main()

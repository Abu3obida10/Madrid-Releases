"""A rebuild carries the per-line fields it does not own, and never lets the primary count fall.

Owner 2026-12-18 (parent 09:27 Cairo): «اللي بيعيد بناء ملف مش مالكه بالكامل يرجّع الحقول اللي مش بيكتبها من
`origin/main`» and «بعد كل بناء للملف، عدد الأسطر اللي معاها `primary_line` ماينقصش».

Measured before this existed, on the published channels_frequencies.json: 267 lines, 0 of the 114 tune-less lines
saying why, 21 channels with publishable lines and no primary_line - the hourly kingofsat rebuild drops both fields,
and `set_primary_lines.py --flags` refuses to run in a lane because ~30 channels carry a primary a human stated.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import carry_the_line_fields_the_builder_does_not_own as C  # noqa: E402

SCRIPT = os.path.join(ROOT, 'scripts', 'carry_the_line_fields_the_builder_does_not_own.py')


def a_doc(lines, channel='c1'):
    return {'channels': [{'channel_id': channel, 'satellites': lines}]}


def line(**kw):
    base = {'satellite': 'Badr 8', 'position': '26.0E', 'frequency': 10850.0}
    base.update(kw)
    return base


class TheFieldsComeBack(unittest.TestCase):
    def test_the_four_fields_are_carried_onto_the_rebuilt_line(self):
        previous = a_doc([line(primary_line=True, frequency_tune_mhz=10850, frequency_tune_kind='measured')])
        current = a_doc([line()])
        counts = C.carry(previous, current)
        got = current['channels'][0]['satellites'][0]
        self.assertEqual(True, got['primary_line'])
        self.assertEqual((10850, 'measured'), (got['frequency_tune_mhz'], got['frequency_tune_kind']))
        self.assertEqual(1, counts['carried'])

    def test_a_line_the_rebuild_invented_says_so_instead_of_staying_quiet(self):
        current = a_doc([line(frequency=10930.0)])
        C.carry(a_doc([line(primary_line=True)]), current)
        got = current['channels'][0]['satellites'][0]
        self.assertEqual('absent', got['frequency_tune_kind'])
        self.assertTrue(str(got.get('frequency_tune_absent_reason') or '').strip())
        self.assertNotIn('primary_line', got, 'a flag was invented for a line that had no previous one')


class TheGuard(unittest.TestCase):
    def run_it(self, previous, current, *args):
        d = tempfile.mkdtemp()
        p, c = os.path.join(d, 'prev.json'), os.path.join(d, 'cur.json')
        json.dump(previous, open(p, 'w', encoding='utf-8'))
        json.dump(current, open(c, 'w', encoding='utf-8'))
        return subprocess.run([sys.executable, SCRIPT, '--previous', p, '--current', c] + list(args),
                              capture_output=True, text=True)

    def test_a_rebuild_that_loses_a_primary_is_refused(self):
        previous = a_doc([line(primary_line=True)])
        done = self.run_it(previous, a_doc([line()]), '--check')
        self.assertEqual(1, done.returncode, done.stdout)
        self.assertIn('::error::', done.stdout)

    def test_a_rebuild_that_keeps_them_is_green(self):
        previous = a_doc([line(primary_line=True)])
        self.assertEqual(0, self.run_it(previous, a_doc([line(primary_line=True)]), '--check').returncode)

    def test_a_previous_file_that_cannot_be_read_is_not_a_pass(self):
        d = tempfile.mkdtemp()
        c = os.path.join(d, 'cur.json')
        json.dump(a_doc([line()]), open(c, 'w', encoding='utf-8'))
        done = subprocess.run([sys.executable, SCRIPT, '--previous', os.path.join(d, 'missing.json'),
                               '--current', c, '--check'], capture_output=True, text=True)
        self.assertEqual(3, done.returncode, done.stdout)
        self.assertIn('::error::', done.stdout)


if __name__ == '__main__':
    unittest.main()

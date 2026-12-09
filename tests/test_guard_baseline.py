#!/usr/bin/env python3
"""The four standing reds are recorded at their size, and the guards fail when one grows.

Owner 2026-12-09 (parent): "الـbaseline مش عفو. الـbaseline معناه: الرقم متسجل، ولو زاد الحارس يبقى أحمر تاني. فمش
«سيبها خضرا وخلاص» — كل حارس من الأربعة يتسجل فيه رقمه النهاردة، والحارس يقع لو الرقم كبر. والرقم المسجل لازم يكون
في الملف نفسه (زي ما served_refs_guard عامل بـ٤١٠)، مش في راسك، عشان يبان في اللوج."

Why: centre_guard, lineup_coords_guard, stats_guard and check_update_manifest were red on every run for standing
reasons, so the whole lane was red on every run - 274 of 282 runs failed on 2026-12-09 - and a new failure could not
be told from the standing ones. A recorded number is what makes the difference visible again.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_baseline as B  # noqa: E402


def quiet(*_a, **_k):
    pass


class TheRecordedNumberIsTheGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'x.baseline')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('# a comment\n\nmissing 1\ntwo_names 13\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_it_reads_name_and_number_and_ignores_comments(self):
        self.assertEqual(B.read(self.path), {'missing': 1, 'two_names': 13})

    def test_no_file_reads_as_nothing(self):
        self.assertEqual(B.read(os.path.join(self.tmp.name, 'absent.baseline')), {})

    def test_the_same_numbers_are_green(self):
        self.assertTrue(B.compare('g', {'missing': 1, 'two_names': 13}, self.path, out=quiet))

    def test_a_grown_number_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 2, 'two_names': 13}, self.path, out=quiet))

    def test_a_fall_is_red_for_a_defect_count(self):
        """A recorded number that is no longer the number lets the next regression pass underneath it."""
        self.assertFalse(B.compare('g', {'missing': 0, 'two_names': 13}, self.path, out=quiet))

    def test_a_fall_is_only_a_note_for_a_count_that_moves_with_the_data(self):
        self.assertTrue(B.compare('g', {'missing': 0, 'two_names': 13}, self.path, moving=True, out=quiet))

    def test_a_number_nobody_recorded_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 1, 'two_names': 13, 'centre_only': 0}, self.path, out=quiet))

    def test_a_recorded_number_this_run_did_not_count_is_red(self):
        self.assertFalse(B.compare('g', {'missing': 1}, self.path, out=quiet))

    def test_no_baseline_at_all_is_red_and_says_so(self):
        lines = []
        ok = B.compare('g', {'missing': 1}, os.path.join(self.tmp.name, 'absent.baseline'), out=lines.append)
        self.assertFalse(ok)
        self.assertIn('no numbers recorded', lines[0])

    def test_the_path_is_next_to_the_guard_that_asked(self):
        self.assertEqual(B.path_for('/repo/scripts/centre_guard.py'), '/repo/scripts/centre_guard.baseline')


class TheFourStandingRedsAreWrittenDown(unittest.TestCase):
    """The numbers the parent named, in the files, where a reader and the log can both see them."""

    def test_centre_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'centre_guard.baseline'))
        self.assertEqual(got.get('missing'), 1)
        self.assertEqual(got.get('two_names'), 13)

    def test_lineup_coords_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'lineup_coords_guard.baseline'))
        self.assertEqual(got.get('coords_scale'), 542)
        self.assertEqual(got.get('coords_axis'), 515)

    def test_stats_guard(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'stats_guard.baseline'))
        self.assertEqual(got.get('no_centre'), 1)
        self.assertEqual(got.get('dangling_key'), 1)

    def test_check_update_manifest(self):
        got = B.read(os.path.join(ROOT, 'scripts', 'check_update_manifest.baseline'))
        self.assertEqual(got.get('version_disagrees'), 1)

    def test_every_baseline_says_when_it_was_measured(self):
        for name in ('centre_guard', 'lineup_coords_guard', 'stats_guard', 'check_update_manifest'):
            with open(os.path.join(ROOT, 'scripts', name + '.baseline'), encoding='utf-8') as fh:
                self.assertIn('2026-12-09', fh.read(), '%s does not say when its numbers were measured' % name)


if __name__ == '__main__':
    unittest.main()

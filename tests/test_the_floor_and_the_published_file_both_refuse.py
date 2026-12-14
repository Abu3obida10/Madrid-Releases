"""The floor and the published-file comparison are two rules, and neither may switch the other off.

2026-12-10: the guard read `if floor is None and prev_count ...`, so once `scripts/match_satellite_baseline.json`
existed the comparison against the file being replaced stopped running at all. A build of 300 could be moved over a
published 329 and 29 matches would vanish with nothing said. The guard that protected a shrink had become the reason
the other protection stopped running.

Both are now evaluated, every refusal is printed by name, and the floor belongs to a run that publishes the served
file - not to any run that names a `--previous` in a scratch directory, which is a probe against a file.
"""
import shutil
import atexit
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import derive_match_satellite as dms
import write_attempt as wt  # noqa: E402

wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)

SCRIPT = os.path.join(ROOT, 'scripts', 'derive_match_satellite.py')


def _frequencies(path):
    doc = {'schema': 1, 'channels': [{'channel_id': 'c1', 'channel_ar': 'سي ١', 'kind': 'tv', 'satellites': [
        {'satellite': 'Badr 8', 'position': '26.0E', 'frequency': 12000.0, 'polarity': 'V',
         'symbol_rate': 27500, 'fec': '3/4', 'system': 'DVB-S2', 'sources': ['a', 'b']}]}]}
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return path


def _matches(path, n):
    doc = {'matches': [{'match_key': 'k%04d' % i, 'broadcasts': [{'channel': 'c1', 'channel_id': 'c1'}]}
                       for i in range(n)]}
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return path


class BothRulesAreEvaluated(unittest.TestCase):
    def test_a_count_under_both_is_refused_by_both_by_name(self):
        lines = dms.guard_refusals(200, 329, 295, 'the scope filter', 'published.json', 'out.json', 5)
        self.assertEqual(len(lines), 2)
        self.assertIn('below the recorded baseline of 295', lines[0])
        self.assertIn('match_satellite_baseline.json', lines[0])
        self.assertIn('a fall of 129', lines[1])
        self.assertIn('published.json', lines[1])

    def test_a_count_under_the_floor_only(self):
        lines = dms.guard_refusals(200, 200, 295, '', 'published.json', 'out.json', 5)
        self.assertEqual(len(lines), 1)
        self.assertIn('below the recorded baseline', lines[0])

    def test_a_count_under_the_published_file_only(self):
        # 300 is above the floor of 295 and 29 below the file it replaces: the published comparison is the one that
        # has to speak, and it does, even though a baseline exists
        lines = dms.guard_refusals(300, 329, 295, '', 'published.json', 'out.json', 5)
        self.assertEqual(len(lines), 1)
        self.assertIn('a fall of 29', lines[0])
        self.assertIn('published.json', lines[0])

    def test_nothing_refuses_when_both_are_met(self):
        self.assertEqual(dms.guard_refusals(329, 329, 295, '', 'published.json', 'out.json', 5), [])


class AShrinkTheBaselineExplainsIsAllowedOnce(unittest.TestCase):
    """The baseline records a transition (before -> after) with a reason and the lane's own reading of the same
    commit (`lane_measured`). A build that lands on that transition publishes and says the baseline now has to be
    updated or removed. It cannot excuse anything above `lane_measured`: a level is not a floor.
    """

    def test_the_recorded_level_publishes_with_a_note(self):
        lines = dms.guard_refusals(295, 329, 295, 'the scope filter', 'published.json', 'out.json', 5, 329, 295, 296)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('note:'), lines[0])
        self.assertIn('a fall of 34', lines[0])
        self.assertIn('update or remove that baseline', lines[0])

    def test_the_lane_reading_of_the_same_commit_publishes(self):
        lines = dms.guard_refusals(296, 329, 295, 'the scope filter', 'published.json', 'out.json', 5, 329, 295, 296)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('note:'), lines[0])

    def test_three_hundred_is_refused(self):
        # the case that started this: 29 below the published file, and 5 above the recorded level
        lines = dms.guard_refusals(300, 329, 295, 'the scope filter', 'published.json', 'out.json', 5, 329, 295, 296)
        self.assertEqual(len(lines), 1)
        self.assertIn('a fall of 29', lines[0])
        self.assertTrue(lines[0].startswith('refusing'), lines[0])

    def test_a_fall_past_the_recorded_level_is_still_refused(self):
        lines = dms.guard_refusals(290, 329, 295, '', 'published.json', 'out.json', 5, 329, 295, 296)
        self.assertTrue(any(l.startswith('refusing') for l in lines), lines)

    def test_without_a_lane_reading_only_the_recorded_level_is_explained(self):
        # no lane_measured in the file means tolerance 0, and the log says so rather than leaving the reader to
        # wonder why 296 was refused
        lines = dms.guard_refusals(296, 329, 295, '', 'published.json', 'out.json', 5, 329, 295, None)
        self.assertTrue(any('no lane_measured' in l and 'tolerance 0' in l for l in lines), lines)
        self.assertTrue(any(l.startswith('refusing') for l in lines), lines)

    def test_a_fall_from_a_different_start_is_still_refused(self):
        # the baseline explains 329 -> 295 and nothing else: a fall from 320 is not that transition
        lines = dms.guard_refusals(295, 320, 295, '', 'published.json', 'out.json', 5, 329, 295, 296)
        self.assertTrue(any(l.startswith('refusing') for l in lines), lines)

    def test_a_baseline_with_no_bounds_explains_nothing(self):
        lines = dms.guard_refusals(295, 329, 295, '', 'published.json', 'out.json', 5, None, None, None)
        self.assertTrue(any(l.startswith('refusing') for l in lines), lines)

    def test_the_exception_is_spent_by_the_publish(self):
        self.assertEqual(dms.guard_refusals(295, 295, 295, '', 'published.json', 'out.json', 5, 329, 295, 296), [])


class ARunThatPublishesIsHeldToBoth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.freq = _frequencies(os.path.join(self.tmp, 'freq.json'))
        self.published = _matches(os.path.join(self.tmp, 'published.json'), 329)

    def test_a_fall_against_a_published_file_is_refused_when_a_baseline_exists(self):
        out = os.path.join(ROOT, '.tmp_msv_test_publish.json')   # inside the repo: this run is publishing
        try:
            r = subprocess.run([sys.executable, SCRIPT, '--matches', _matches(os.path.join(self.tmp, 'm.json'), 200),
                                '--frequencies', self.freq, '--out', out, '--previous', self.published],
                               capture_output=True, text=True, env=CHILD_ENV)
            self.assertEqual(r.returncode, 3, (r.stdout or '') + (r.stderr or ''))
            self.assertFalse(os.path.exists(out), 'a refused rebuild wrote its output anyway')
            refusing = [l for l in (r.stderr or '').splitlines() if l.startswith('refusing')]
            self.assertEqual(len(refusing), 2, r.stderr)
            self.assertTrue(any('below the recorded baseline' in l for l in refusing), r.stderr)
            self.assertTrue(any('a fall of 129' in l for l in refusing), r.stderr)
        finally:
            if os.path.exists(out):
                os.remove(out)

    def test_the_lane_shape_is_a_publish_even_though_it_writes_tmp(self):
        # the real lane writes /tmp/msv.json and moves it over the published file: out is outside the repo, but the
        # file it measures IS the served layer, so the floor applies
        out = os.path.join(self.tmp, 'msv.json')
        r = subprocess.run([sys.executable, SCRIPT, '--matches', _matches(os.path.join(self.tmp, 'm.json'), 100),
                            '--frequencies', self.freq, '--out', out,
                            '--previous', os.path.join(ROOT, 'match_satellite_verified.json')],
                           capture_output=True, text=True, env=CHILD_ENV)
        self.assertEqual(r.returncode, 3, (r.stdout or '') + (r.stderr or ''))
        refusing = [l for l in (r.stderr or '').splitlines() if l.startswith('refusing')]
        self.assertEqual(len(refusing), 2, r.stderr)
        self.assertTrue(any('below the recorded baseline' in l for l in refusing), r.stderr)

    def test_a_probe_in_a_scratch_directory_is_not_held_to_the_floor(self):
        out = os.path.join(self.tmp, 'probe.json')
        r = subprocess.run([sys.executable, SCRIPT, '--matches', _matches(os.path.join(self.tmp, 'm.json'), 10),
                            '--frequencies', self.freq, '--out', out, '--previous',
                            _matches(os.path.join(self.tmp, 'small.json'), 10)],
                           capture_output=True, text=True, env=CHILD_ENV)
        self.assertEqual(r.returncode, 0, (r.stdout or '') + (r.stderr or ''))
        self.assertTrue(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()

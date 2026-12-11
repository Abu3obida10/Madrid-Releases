"""A fall is a failure unless the count is one that moves with the data - and that is decided per count.

Parent 2026-12-11 06:41: "moving per-count هو التصميم الصح. no_centre تتحسب متحركة، وdangling_key تفضل عيب. لو
خليت الـguard كله متحرك، بتفتح الباب لرقم عيب ينزل ويفوت". stats_guard records two numbers of different kinds:
`no_centre` counts rows the competition fence took out of the centre (it fell 135 -> 0 on 2026-12-11 when the
stats build was fixed), and `dangling_key` counts a key_map target that points at nothing (a defect at any size).
One flag for the whole guard cannot tell those apart: the fall of one would either stop the lane for an improvement
or let the other defect shrink out of sight.

What is pinned here: a moving count may fall and stay green, a defect that falls still fails, `moving=True` still
moves every count, no flag means every fall fails, and a rise fails on a moving count too.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_baseline as G  # noqa: E402


def quiet(*_a, **_k):
    pass


def baseline(text):
    fd, path = tempfile.mkstemp(suffix='.baseline')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fh.write(text)
    return path


class APerCountFallIsJudgedByTheCount(unittest.TestCase):
    def test_a_moving_count_may_fall_and_the_guard_stays_green(self):
        p = baseline('no_centre 135\ndangling_key 0\n')
        self.assertTrue(G.compare('stats_guard', {'no_centre': 0, 'dangling_key': 0}, p,
                                  moving={'no_centre'}, out=quiet))

    def test_a_defect_that_falls_still_fails_beside_a_moving_count(self):
        p = baseline('no_centre 135\ndangling_key 4\n')
        self.assertFalse(G.compare('stats_guard', {'no_centre': 0, 'dangling_key': 1}, p,
                                   moving={'no_centre'}, out=quiet))

    def test_moving_true_still_moves_every_count(self):
        p = baseline('sides 542\nother 9\n')
        self.assertTrue(G.compare('lineup_coords_guard', {'sides': 500, 'other': 3}, p, moving=True, out=quiet))

    def test_no_flag_means_every_fall_fails(self):
        p = baseline('no_centre 135\n')
        self.assertFalse(G.compare('stats_guard', {'no_centre': 0}, p, out=quiet))

    def test_a_rise_still_fails_on_a_moving_count(self):
        p = baseline('no_centre 0\n')
        self.assertFalse(G.compare('stats_guard', {'no_centre': 3}, p, moving={'no_centre'}, out=quiet))

    def test_a_name_outside_the_moving_set_is_still_judged(self):
        p = baseline('no_centre 135\ndangling_key 4\n')
        self.assertFalse(G.compare('stats_guard', {'no_centre': 0, 'dangling_key': 0}, p,
                                   moving={'other'}, out=quiet))


class TheStatsGuardNamesOnlyTheCountThatMoves(unittest.TestCase):
    def test_the_guard_passes_no_centre_as_moving(self):
        with open(os.path.join(ROOT, 'scripts', 'stats_guard.py'), encoding='utf-8') as fh:
            src = fh.read()
        self.assertIn("moving={'no_centre'}", src)

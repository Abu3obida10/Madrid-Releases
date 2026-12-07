"""The stats lane builds once, then only replays its commit when the push races.

Owner 2026-12-08 (parent 01:44 EET): this step used to rebuild inside its own retry loop. One rebuild is
about 75 seconds (18 fixtures x two reads + 4s spacing) while main takes a commit every 17-60 seconds, so
every attempt lost the race again and the step exited 1. Runs 47925665121 (21:41:08Z) and 47937346192
(22:45:05Z) both failed there, and match_stats.json (20:39:45Z), match_events.json (20:50:21Z) and
match_satellite_verified.json (21:04:07Z) all froze at the same moment because they ride that one step.

This test keeps the expensive work out of the loop: the build and the two derives run once, and a retry
only re-applies the same bytes on the new head and pushes again.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-stats.yml')
LOOP = 'for i in 1 2 3 4; do'


def step_block():
    with open(WORKFLOW, encoding='utf-8') as fh:
        lines = fh.read().splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith('      - name: Refresh, state, commit, push'):
            start = i
            break
    if start is None:
        raise AssertionError('the refresh/commit/push step is gone from refresh-stats.yml')
    out = []
    for line in lines[start + 1:]:
        if line.startswith('      - name: ') or line.startswith('      - uses: '):
            break
        out.append(line)
    return '\n'.join(out)


class BuildOnceTest(unittest.TestCase):
    def setUp(self):
        self.block = step_block()
        self.assertIn(LOOP, self.block, 'the push retry loop is gone')
        self.before, self.loop = self.block.split(LOOP, 1)

    def test_build_runs_once_and_before_the_loop(self):
        self.assertEqual(self.before.count('scripts/build_match_stats.py'), 1,
                         'the stats build must run once, before the retry loop')
        self.assertEqual(self.loop.count('scripts/build_match_stats.py'), 0,
                         'a retry must not rebuild match_stats.json')

    def test_derives_stay_out_of_the_loop(self):
        for script in ('build_match_events.py', 'derive_match_satellite.py'):
            self.assertEqual(self.loop.count(script), 0,
                             '%s must not run inside the retry loop' % script)

    def test_coverage_is_not_traded_away(self):
        self.assertIn("N_STATS: '18'", self.block)

    def test_retry_replays_the_build_and_regenerates_state(self):
        self.assertIn('$BUILT', self.loop, 'a retry must replay the built files')
        self.assertIn('scripts/make_state.py', self.loop,
                      'state.json must be regenerated for the head being pushed to')
        self.assertIn('git push origin HEAD:main', self.loop)

    def test_four_attempts_are_kept(self):
        self.assertIn('sleep 60', self.loop)


if __name__ == '__main__':
    unittest.main()

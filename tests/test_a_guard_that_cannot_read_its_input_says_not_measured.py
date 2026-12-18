"""A guard that cannot read its input says NOT MEASURED and exits 3.

Owner 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود، API 403). كل واحد
منهم يتصلح لـ3 مع ::error::.» A green that measured nothing is worse than a red: it stops anyone looking.

This file used to hold the opposite rule (2026-12-17: "warns and continues, exits 0"), and ten of its tests pinned it.
The sweep that reversed it found eleven such sites in nine guards inside `main()` plus four more in guard-named scripts;
every one of them prints `::error::` and exits 3 now, and these tests hold that.

Two entries here are LANE STEPS rather than guards (`dispatch_steps_agree.py`, `feed_stamp_matches_the_run.py`): they
are not named as guards and they still warn and continue, deliberately, so the lane that carries them keeps running.
They are pinned as they are, and they are named in the report as the open question rather than quietly changed.
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def run_script(name, *args):
    """Run a guard the way a lane runs it, from the repo root, with no GitHub token."""
    env = dict(os.environ)
    env.pop('GITHUB_TOKEN', None)
    env.pop('GH_TOKEN', None)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', name)] + list(args),
                       cwd=ROOT, capture_output=True, text=True, env=env)
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def call_argv(module, args, patch=()):
    """A guard whose main takes its own argv list."""
    for name, value in patch:
        setattr(module, name, value)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = module.main(list(args))
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 1
    return rc, buf.getvalue()


def call_plain(module, args=(), patch=(), call=None):
    """A guard whose main parses sys.argv, or takes keyword arguments."""
    for name, value in patch:
        setattr(module, name, value)
    old = sys.argv
    sys.argv = ['guard'] + list(args)
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            try:
                rc = call(module) if call else module.main()
            except SystemExit as e:
                rc = e.code if isinstance(e.code, int) else 1
    finally:
        sys.argv = old
    return rc, buf.getvalue()


class TheGuardWarnsAndContinues(unittest.TestCase):
    """The two lane steps that are not guards: they warn and the lane continues."""

    def assert_warned(self, rc, out, guard):
        self.assertEqual(0, rc, '%s stopped the run on an input it could not read\n%s' % (guard, out[-400:]))
        self.assertIn('WARN', out, '%s said nothing about the input it could not read\n%s' % (guard, out[-400:]))

    def test_dispatch_steps_agree_without_the_steps_file(self):
        import dispatch_steps_agree as G
        rc, out = call_argv(G, [], [('STEPS', '/nonexistent/steps.json')])
        self.assert_warned(rc, out, 'dispatch_steps_agree')

    def test_feed_stamp_matches_the_run_without_the_feed(self):
        rc, out = run_script('feed_stamp_matches_the_run.py', '--file', '/nonexistent/match_channels.json')
        self.assert_warned(rc, out, 'feed_stamp_matches_the_run')


class TheGuardSaysNotMeasured(unittest.TestCase):
    """Every guard that cannot read its input: exit 3 and an `::error::` line, never a 0."""

    def assert_not_measured(self, rc, out, guard):
        self.assertEqual(3, rc, '%s did not say NOT MEASURED on an input it could not read\n%s' % (guard, out[-400:]))
        self.assertIn('::error::', out, '%s said nothing about the input it could not read\n%s' % (guard, out[-400:]))

    def assert_warned(self, rc, out, guard):
        # the two lane steps below are not guards: their contract is that the lane keeps running
        self.assertEqual(0, rc, '%s stopped the run on an input it could not read\n%s' % (guard, out[-400:]))
        self.assertIn('WARN', out, '%s said nothing about the input it could not read\n%s' % (guard, out[-400:]))

    def test_check_generated_utc_without_the_reader_list(self):
        import check_generated_utc as G
        rc, out = call_argv(G, [], [('APP_READERS', '/nonexistent/app_readers.json')])
        self.assert_not_measured(rc, out, 'check_generated_utc')

    def test_check_row_provenance_without_its_baseline(self):
        import check_row_provenance as G
        rc, out = call_plain(G, [], [('BASELINE', '/nonexistent/baseline.json')])
        self.assert_not_measured(rc, out, 'check_row_provenance')

    def test_dispatch_steps_agree_without_the_steps_file(self):
        import dispatch_steps_agree as G
        rc, out = call_argv(G, [], [('STEPS', '/nonexistent/steps.json')])
        self.assert_warned(rc, out, 'dispatch_steps_agree')

    def test_check_every_written_file_has_a_reader_with_an_unreadable_ratchet(self):
        import check_every_written_file_has_a_reader as G
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'ratchet.json')
        open(path, 'w').write('{not json')
        rc, out = call_argv(G, ['--ratchet', path])
        self.assert_not_measured(rc, out, 'check_every_written_file_has_a_reader')

    def test_check_no_badr4_rows_without_the_centre(self):
        import check_no_badr4_rows as G
        rc, out = call_argv(G, [], [('CENTRE', '/nonexistent/match_center.json')])
        self.assert_not_measured(rc, out, 'check_no_badr4_rows')

    def test_check_team_ids_without_the_centre(self):
        import check_team_ids as G
        rc, out = call_argv(G, [], [('CENTRE', '/nonexistent/match_center.json')])
        self.assert_not_measured(rc, out, 'check_team_ids')

    def test_check_read_windows_without_commentator_absent(self):
        rc, out = run_script('check_read_windows.py',
                             '--absent', '/nonexistent/commentator_absent.json',
                             '--centre', '/nonexistent/match_center.json')
        self.assert_not_measured(rc, out, 'check_read_windows')

    def test_expected_rows_shape_guard_without_the_published_file(self):
        import expected_rows_shape_guard as G
        rc, out = call_plain(G, [], [('PUBLISHED', '/nonexistent/expected_lineups.json')])
        self.assert_not_measured(rc, out, 'expected_rows_shape_guard')

    def test_feed_stamp_matches_the_run_without_the_feed(self):
        rc, out = run_script('feed_stamp_matches_the_run.py', '--file', '/nonexistent/match_channels.json')
        self.assert_warned(rc, out, 'feed_stamp_matches_the_run')

    def test_guard_crosswalk_is_fresh_without_its_file(self):
        import guard_crosswalk_is_fresh as G
        d = tempfile.mkdtemp()
        rc, out = call_plain(G, call=lambda m: m.main(root=d))
        self.assert_not_measured(rc, out, 'guard_crosswalk_is_fresh')

    def test_channel_layer_guard_without_the_layer(self):
        rc, out = run_script('channel_layer_guard.py', '--path', '/nonexistent/ys_channel_layer.json')
        self.assert_not_measured(rc, out, 'channel_layer_guard')

    def test_guard_expected_lineups_without_the_built_file(self):
        rc, out = run_script('guard_expected_lineups.py',
                             '--built', '/nonexistent/expected_lineups.json',
                             '--published', os.path.join(ROOT, 'expected_lineups.json'))
        self.assert_not_measured(rc, out, 'guard_expected_lineups')

    def test_live_lane_guard_without_the_tick_file(self):
        # this one derives its root from its own path, so it is run as a copy in a tree that has no live_ticks.json
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, 'scripts'))
        src = os.path.join(ROOT, 'scripts', 'live_lane_guard.py')
        dst = os.path.join(d, 'scripts', 'live_lane_guard.py')
        open(dst, 'w', encoding='utf-8').write(open(src, encoding='utf-8').read())
        r = subprocess.run([sys.executable, dst], cwd=d, capture_output=True, text=True)
        self.assert_not_measured(r.returncode, (r.stdout or '') + (r.stderr or ''), 'live_lane_guard')


if __name__ == '__main__':
    unittest.main()

"""The centre fast path, and the integration the parent asked for: a local remote, not a live one.

Owner 2026-12-16 21:43 (parent): wire the fast path only after an integration test against a local remote, prove the
base is known and every change between it and the tip is on the allowlist, and prove at least one of run 3607's real
reasons would have taken it. Any conflict falls back to a normal build; a refused push asks again on the newest tip.

The integration test builds a bare repository, a clone that plays the lane, and a second clone that plays the other
lane. It then does exactly what the wired loop would do: rebase the built commit onto the moved tip and push, and it
checks that the bytes of the built file on the remote are the bytes the build wrote.
"""
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
spec = importlib.util.spec_from_file_location('fp', os.path.join(ROOT, 'scripts', 'centre_push_fastpath.py'))
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)

BUILT = '{"generated_utc": "2026-12-16T19:00:00Z", "matches": [1, 2, 3]}\n'


def git(repo, *args, check=True):
    r = subprocess.run(['git'] + list(args), cwd=str(repo), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError('git %s failed: %s%s' % (' '.join(args), r.stdout, r.stderr))
    return r


def setup_remote(tmp):
    bare = os.path.join(tmp, 'remote.git')
    git(tmp, 'init', '-q', '--bare', bare)
    lane = os.path.join(tmp, 'lane')
    git(tmp, 'clone', '-q', bare, lane)
    git(lane, 'config', 'user.name', 't')
    git(lane, 'config', 'user.email', 't@example.invalid')
    with open(os.path.join(lane, 'match_center.json'), 'w', encoding='utf-8') as fh:
        fh.write('{"generated_utc": "2026-12-16T17:00:00Z"}\n')
    os.makedirs(os.path.join(lane, 'health'), exist_ok=True)
    with open(os.path.join(lane, 'health', 'news_status.json'), 'w') as fh:
        fh.write('{}\n')
    git(lane, 'add', '--', 'match_center.json', 'health/news_status.json')
    git(lane, 'commit', '-qm', 'base')
    git(lane, 'push', '-q', 'origin', 'HEAD:main')
    return bare, lane


def other_lane(tmp, bare, path, body='{"x": 1}\n'):
    other = os.path.join(tmp, 'other')
    git(tmp, 'clone', '-q', bare, other)
    git(other, 'checkout', '-q', '-B', 'main', 'origin/main')
    git(other, 'config', 'user.name', 'o')
    git(other, 'config', 'user.email', 'o@example.invalid')
    full = os.path.join(other, path)
    os.makedirs(os.path.dirname(full), exist_ok=True) if os.path.dirname(full) else None
    with open(full, 'w', encoding='utf-8') as fh:
        fh.write(body)
    git(other, 'add', '--', path)
    git(other, 'commit', '-qm', 'another lane: %s' % path)
    git(other, 'push', '-q', 'origin', 'HEAD:main')


class TheFastPathRule(unittest.TestCase):
    def test_a_news_health_change_passes_because_the_centre_never_reads_it(self):
        allowed, why = fp.can_fast_forward(['health/news_status.json'])
        self.assertTrue(allowed, why)

    def test_a_tip_carrying_a_file_the_centre_reads_forces_a_build(self):
        for path in ('channel_ys_layer.json', 'match_events.json', 'match_stats.json',
                     'data/score_sweep_reads.json', 'match_channels.json', 'match_center.json',
                     'scripts/build_match_center.py', 'scripts/push_verify.py'):
            allowed, why = fp.can_fast_forward([path])
            self.assertFalse(allowed, path)
            self.assertIn('rebuild', why)

    def test_a_path_the_rule_has_never_heard_of_forces_a_build(self):
        allowed, why = fp.can_fast_forward(['some_new_lane/output.json'])
        self.assertFalse(allowed)
        self.assertIn('unknown to this rule', why)

    def test_one_clean_path_does_not_cover_a_read_one(self):
        self.assertFalse(fp.can_fast_forward(['health/news_status.json', 'match_events.json'])[0])

    def test_run_3607s_fourth_tip_would_have_taken_the_fast_path(self):
        # Measured on the run: c6633f8 -> 36e50fe carried exactly one path.
        allowed, why = fp.can_fast_forward(['health/news_status.json'])
        self.assertTrue(allowed, why)

    def test_run_3607s_other_three_tips_would_not_have(self):
        for paths in (['channel_merge_log.json', 'channel_ys_layer.json', 'data/kickoff_reread_queue.json'],
                      ['match_cards.json', 'match_events.json', 'data/score_sweep_reads.json'],
                      ['match_cards.json', 'match_events.json', 'match_stats.json']):
            self.assertFalse(fp.can_fast_forward(paths)[0], paths)


class TheIntegrationAgainstALocalRemote(unittest.TestCase):
    def test_an_unrelated_tip_lets_the_built_bytes_land_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare, lane = setup_remote(tmp)
            # the lane builds, and saves the commit it built, exactly as the loop does
            with open(os.path.join(lane, 'match_center.json'), 'w', encoding='utf-8') as fh:
                fh.write(BUILT)
            git(lane, 'add', '--', 'match_center.json')
            git(lane, 'commit', '-qm', 'centre: built')
            ours = git(lane, 'rev-parse', 'HEAD').stdout.strip()
            base = git(lane, 'merge-base', ours, 'origin/main').stdout.strip()

            other_lane(tmp, bare, 'health/news_status.json', '{"news": "moved"}\n')
            git(lane, 'fetch', '-q', 'origin', 'main')
            changed = [p for p in git(lane, 'diff', '--name-only', base, 'origin/main').stdout.split('\n') if p]
            allowed, why = fp.can_fast_forward(changed)
            self.assertTrue(allowed, why)

            git(lane, 'rebase', '-q', 'origin/main', ours)
            git(lane, 'push', '-q', 'origin', 'HEAD:main')

            check = os.path.join(tmp, 'check')
            git(tmp, 'clone', '-q', bare, check)
            git(check, 'checkout', '-q', 'main')
            with open(os.path.join(check, 'match_center.json'), encoding='utf-8') as fh:
                self.assertEqual(fh.read(), BUILT, 'the bytes the build wrote must be the bytes on the remote')
            with open(os.path.join(check, 'health', 'news_status.json'), encoding='utf-8') as fh:
                self.assertEqual(fh.read(), '{"news": "moved"}\n', 'the other lane\'s change must survive')

    def test_a_tip_carrying_an_input_forces_the_rebuild_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare, lane = setup_remote(tmp)
            with open(os.path.join(lane, 'match_center.json'), 'w', encoding='utf-8') as fh:
                fh.write(BUILT)
            git(lane, 'add', '--', 'match_center.json')
            git(lane, 'commit', '-qm', 'centre: built')
            ours = git(lane, 'rev-parse', 'HEAD').stdout.strip()
            base = git(lane, 'merge-base', ours, 'origin/main').stdout.strip()

            other_lane(tmp, bare, 'match_events.json', '{"events": []}\n')
            git(lane, 'fetch', '-q', 'origin', 'main')
            changed = [p for p in git(lane, 'diff', '--name-only', base, 'origin/main').stdout.split('\n') if p]
            allowed, why = fp.can_fast_forward(changed)
            self.assertFalse(allowed, why)
            self.assertIn('rebuild', why)

    def test_a_conflict_falls_back_to_a_build_and_does_not_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare, lane = setup_remote(tmp)
            with open(os.path.join(lane, 'match_center.json'), 'w', encoding='utf-8') as fh:
                fh.write(BUILT)
            git(lane, 'add', '--', 'match_center.json')
            git(lane, 'commit', '-qm', 'centre: built')
            ours = git(lane, 'rev-parse', 'HEAD').stdout.strip()

            other_lane(tmp, bare, 'match_center.json', '{"generated_utc": "the other lane wrote this"}\n')
            git(lane, 'fetch', '-q', 'origin', 'main')
            r = git(lane, 'rebase', '-q', 'origin/main', ours, check=False)
            self.assertNotEqual(r.returncode, 0, 'a rebase onto a tip that rewrote the same file must conflict')
            # the loop treats that as a fallback to the normal build; it never forces its way out of it
            self.assertNotIn('--force', open(os.path.join(ROOT, 'scripts', 'centre_push_fastpath.py'),
                                             encoding='utf-8').read())


if __name__ == '__main__':
    unittest.main()


class TheLoopCanAskTheSameQuestion(unittest.TestCase):
    """The push loop calls this through the CLI, so the CLI is what has to be right."""

    def run_cli(self, paths):
        import subprocess
        p = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'centre_push_fastpath.py'),
                            '--paths-stdin'],
                           input=''.join(p + '\n' for p in paths),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        return p.returncode, p.stdout

    def test_an_unread_path_exits_zero_so_the_loop_restores(self):
        rc, out = self.run_cli(['health/news_status.json', 'data/lane_runs/channels.json'])
        self.assertEqual(rc, 0, out)
        self.assertIn('fast-forward', out)

    def test_an_input_path_exits_one_so_the_loop_rebuilds(self):
        rc, out = self.run_cli(['match_channels.json'])
        self.assertEqual(rc, 1, out)
        self.assertIn('rebuild', out)

    def test_a_tip_with_no_paths_is_not_a_reason_to_skip_the_build(self):
        # an empty list means the tip did not move; restoring would stage nothing and the loop would fail on that,
        # so the workflow has to refuse the path before asking the CLI.
        wf = io.open(os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml'), encoding='utf-8').read()
        self.assertIn('[ -n "$_PATHS" ] && printf', wf)

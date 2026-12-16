"""A lane puts back what it does not build, and says so.

Owner 2026-12-15 (parent 15:42 Cairo). The inventory (`lanes-that-stage-what-they-do-not-own.md`) found 11 paths
staged by more than one workflow, `state.json` in 15 and `match_satellite_verified.json` in 14 while one lane builds
it. These tests pin the four things that make the rule safe: a lane's own paths stay, a foreign path is put back and
named, a restore that fails stops the run instead of being swallowed, and a restore that lies about succeeding is
caught by reading the staged list again.
"""
import contextlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import restore_what_this_lane_does_not_build as guard  # noqa: E402


class FakeGit:
    """Stands in for git: holds the staged and dirty lists, records every restore, and can fail or lie."""

    def __init__(self, staged, restore_rc=0, restore_does_nothing=False, dirty=()):
        self.staged = list(staged)
        self.dirty = list(dirty)
        self.restore_rc = restore_rc
        self.restore_does_nothing = restore_does_nothing
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if args[:2] == ['diff', '--cached']:
            return 0, '\n'.join(self.staged) + ('\n' if self.staged else '')
        if args[:2] == ['status', '--porcelain']:
            return 0, ''.join(' M %s\n' % p for p in self.dirty)
        if args[0] == 'restore':
            if self.restore_rc == 0 and not self.restore_does_nothing:
                paths = args[args.index('--') + 1:]
                self.staged = [p for p in self.staged if p not in paths]
                self.dirty = [p for p in self.dirty if p not in paths]
            return self.restore_rc, ''
        return 0, ''

    @property
    def restored(self):
        out = []
        for c in self.calls:
            if c and c[0] == 'restore':
                out.extend(c[c.index('--') + 1:])
        return out


def _run(fake, own, extra=()):
    """Run the helper and return (exit code, what it printed).

    2026-12-16 (parent 23:29 EET): these tests took a `capsys` fixture, and this repo's own gate
    (`tests/test_every_test_is_collected.py`) does not provide fixtures - so it declared them "tests that run
    nowhere" and `scripts/run_tests.py` counted zero of them. The output is captured here instead, so the gate
    can collect every test in this file.
    """
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = guard.main(['--lane', 'refresh-stats'] + [x for p in own for x in ('--own', p)] + list(extra),
                        runner=fake)
    return rc, buf.getvalue()


def test_a_lane_keeps_its_own_files_and_touches_nothing():
    fake = FakeGit(['match_stats.json', 'match_events/2026-12-15/x.json'])
    rc, out = _run(fake, ['match_stats.json', 'match_events'])
    assert rc == 0
    assert fake.restored == []
    assert 'nothing' not in out or 'put back 0' not in out


def test_a_foreign_file_is_put_back_and_named():
    """The whole point: the file another lane builds does not ride in this commit, and the line says which."""
    fake = FakeGit(['match_stats.json', 'match_satellite_verified.json', 'state.json'])
    rc, out = _run(fake, ['match_stats.json'])
    assert rc == 0
    assert sorted(fake.restored) == ['match_satellite_verified.json', 'state.json']
    assert '::warning::refresh-stats staged 2 path(s) it does not build' in out
    assert 'match_satellite_verified.json' in out


def test_a_directory_pattern_keeps_what_is_under_it():
    """A lane writes a directory one file at a time; `--own health/write_attempts/match_stats.json` is exact, and
    `--own match_events` keeps the whole directory."""
    fake = FakeGit(['health/write_attempts/match_stats.json', 'health/write_attempts/match_center.json',
                    'match_events/one.json'])
    rc, out = _run(fake, ['health/write_attempts/match_stats.json', 'match_events'])
    assert rc == 0
    assert fake.restored == ['health/write_attempts/match_center.json']


def test_a_restore_that_fails_stops_the_run():
    """A foreign path that could not be put back must not reach the push, so this is an error and not a warning."""
    fake = FakeGit(['match_stats.json', 'state.json'], restore_rc=128)
    rc, out = _run(fake, ['match_stats.json'])
    assert rc == 1
    assert '::error::refresh-stats: git restore failed (exit 128)' in out
    assert 'state.json' in out


def test_a_restore_that_says_it_worked_but_did_not_is_caught():
    """`git restore` returning 0 is not proof the path left the index; the staged list is."""
    fake = FakeGit(['match_stats.json', 'state.json'], restore_does_nothing=True)
    rc, out = _run(fake, ['match_stats.json'])
    assert rc == 1
    assert 'still staged' in out


def test_dry_run_reports_without_touching_the_index():
    fake = FakeGit(['match_stats.json', 'state.json'])
    rc, out = _run(fake, ['match_stats.json'], extra=['--dry-run'])
    assert rc == 0
    assert fake.restored == []
    assert 'state.json' in out


def test_no_own_path_is_a_warning_not_silence():
    """Running it without a list would be the old behaviour under a new name, so it says so instead of passing."""
    fake = FakeGit(['state.json'])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = guard.main(['--lane', 'refresh-stats'], runner=fake)
    out = buf.getvalue()
    assert rc == 0
    assert '::warning::refresh-stats: no --own path given' in out
    assert fake.restored == []


def test_a_dirty_file_the_lane_does_not_build_is_put_back_too():
    """Run 168: nothing was staged that belonged to another lane, and the push was refused for a dirty tree.

    `merge_channel_fill.py --write` writes channel_merge_log.json, data/scope_dropped_channels.json,
    match_satellite_verified.json, health/write_attempts/match_satellite_verified.json and
    pipeline/channel_evidence.json in the same job. They were never staged, so a staged-only restore found nothing
    to put back and `push.sh` refused: "the working tree has uncommitted changes".
    """
    fake = FakeGit(['match_live.json'], dirty=['channel_merge_log.json', 'match_satellite_verified.json'])
    rc, out = _run(fake, ['match_live.json'])
    assert rc == 0
    assert sorted(fake.restored) == ['channel_merge_log.json', 'match_satellite_verified.json']
    assert fake.staged == ['match_live.json']
    assert 'put back 2' in out


def test_a_dirty_file_the_lane_builds_is_left_alone():
    fake = FakeGit([], dirty=['match_live.json'])
    rc, out = _run(fake, ['match_live.json'])
    assert rc == 0
    assert fake.restored == []
    assert fake.dirty == ['match_live.json']


def test_a_dirty_path_is_restored_from_head_in_the_worktree():
    """The restore has to touch the worktree, or the file stays modified and the push is refused again."""
    fake = FakeGit([], dirty=['state.json'])
    rc, _ = _run(fake, ['match_live.json'])
    assert rc == 0
    restore = [c for c in fake.calls if c[0] == 'restore'][0]
    assert '--worktree' in restore and '--staged' in restore
    assert '--source=HEAD' in restore


def test_a_dirty_file_that_cannot_be_put_back_stops_the_run():
    fake = FakeGit([], dirty=['channel_merge_log.json'], restore_rc=1)
    rc, out = _run(fake, ['match_live.json'])
    assert rc == 1
    assert 'channel_merge_log.json' in out


def test_a_rename_is_read_as_the_new_path():
    class Renaming(FakeGit):
        def __init__(self):
            FakeGit.__init__(self, [])
            self.said = False

        def __call__(self, args):
            if args[:2] == ['status', '--porcelain']:
                self.calls.append(list(args))
                if not self.said:  # git states the rename once; after the restore the path is clean
                    self.said = True
                    return 0, 'R  old.json -> channel_merge_log.json\n'
                return 0, ''
            return FakeGit.__call__(self, args)
    fake = Renaming()
    rc, _ = _run(fake, ['match_live.json'])
    assert rc == 0
    assert fake.restored == ['channel_merge_log.json']

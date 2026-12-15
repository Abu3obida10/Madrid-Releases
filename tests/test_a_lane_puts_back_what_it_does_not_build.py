"""A lane puts back what it does not build, and says so.

Owner 2026-12-15 (parent 15:42 Cairo). The inventory (`lanes-that-stage-what-they-do-not-own.md`) found 11 paths
staged by more than one workflow, `state.json` in 15 and `match_satellite_verified.json` in 14 while one lane builds
it. These tests pin the four things that make the rule safe: a lane's own paths stay, a foreign path is put back and
named, a restore that fails stops the run instead of being swallowed, and a restore that lies about succeeding is
caught by reading the staged list again.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import restore_what_this_lane_does_not_build as guard  # noqa: E402


class FakeGit:
    """Stands in for git: holds the staged list, records every restore, and can fail or lie."""

    def __init__(self, staged, restore_rc=0, restore_does_nothing=False):
        self.staged = list(staged)
        self.restore_rc = restore_rc
        self.restore_does_nothing = restore_does_nothing
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        if args[:2] == ['diff', '--cached']:
            return 0, '\n'.join(self.staged) + ('\n' if self.staged else '')
        if args[0] == 'restore':
            if self.restore_rc == 0 and not self.restore_does_nothing:
                paths = args[args.index('--') + 1:]
                self.staged = [p for p in self.staged if p not in paths]
            return self.restore_rc, ''
        return 0, ''

    @property
    def restored(self):
        out = []
        for c in self.calls:
            if c and c[0] == 'restore':
                out.extend(c[c.index('--') + 1:])
        return out


def _run(capsys, fake, own, extra=()):
    rc = guard.main(['--lane', 'refresh-stats'] + [x for p in own for x in ('--own', p)] + list(extra), runner=fake)
    return rc, capsys.readouterr().out


def test_a_lane_keeps_its_own_files_and_touches_nothing(capsys):
    fake = FakeGit(['match_stats.json', 'match_events/2026-12-15/x.json'])
    rc, out = _run(capsys, fake, ['match_stats.json', 'match_events'])
    assert rc == 0
    assert fake.restored == []
    assert 'nothing' not in out or 'put back 0' not in out


def test_a_foreign_file_is_put_back_and_named(capsys):
    """The whole point: the file another lane builds does not ride in this commit, and the line says which."""
    fake = FakeGit(['match_stats.json', 'match_satellite_verified.json', 'state.json'])
    rc, out = _run(capsys, fake, ['match_stats.json'])
    assert rc == 0
    assert sorted(fake.restored) == ['match_satellite_verified.json', 'state.json']
    assert '::warning::refresh-stats staged 2 path(s) it does not build' in out
    assert 'match_satellite_verified.json' in out


def test_a_directory_pattern_keeps_what_is_under_it(capsys):
    """A lane writes a directory one file at a time; `--own health/write_attempts/match_stats.json` is exact, and
    `--own match_events` keeps the whole directory."""
    fake = FakeGit(['health/write_attempts/match_stats.json', 'health/write_attempts/match_center.json',
                    'match_events/one.json'])
    rc, out = _run(capsys, fake, ['health/write_attempts/match_stats.json', 'match_events'])
    assert rc == 0
    assert fake.restored == ['health/write_attempts/match_center.json']


def test_a_restore_that_fails_stops_the_run(capsys):
    """A foreign path that could not be put back must not reach the push, so this is an error and not a warning."""
    fake = FakeGit(['match_stats.json', 'state.json'], restore_rc=128)
    rc, out = _run(capsys, fake, ['match_stats.json'])
    assert rc == 1
    assert '::error::refresh-stats: git restore failed (exit 128)' in out
    assert 'state.json' in out


def test_a_restore_that_says_it_worked_but_did_not_is_caught(capsys):
    """`git restore` returning 0 is not proof the path left the index; the staged list is."""
    fake = FakeGit(['match_stats.json', 'state.json'], restore_does_nothing=True)
    rc, out = _run(capsys, fake, ['match_stats.json'])
    assert rc == 1
    assert 'still staged' in out


def test_dry_run_reports_without_touching_the_index(capsys):
    fake = FakeGit(['match_stats.json', 'state.json'])
    rc, out = _run(capsys, fake, ['match_stats.json'], extra=['--dry-run'])
    assert rc == 0
    assert fake.restored == []
    assert 'state.json' in out


def test_no_own_path_is_a_warning_not_silence(capsys):
    """Running it without a list would be the old behaviour under a new name, so it says so instead of passing."""
    fake = FakeGit(['state.json'])
    rc = guard.main(['--lane', 'refresh-stats'], runner=fake)
    out = capsys.readouterr().out
    assert rc == 0
    assert '::warning::refresh-stats: no --own path given' in out
    assert fake.restored == []

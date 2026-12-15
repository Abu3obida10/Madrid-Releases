"""A path the build removed is reported, not deleted on the tip.

Run 49530572132 (2026-12-15 11:34Z) died because `git checkout <commit> -- <deleted path>` cannot restore a path the
commit does not carry: `pathspec match_details/2027_01_08_17_00_ys_102049_ys_101745.json did not match any file(s)
known to git`, exit 4, and the lane published nothing while the build itself was fine.

Run 49535384664 (12:02Z) then showed why carrying the deletion is worse: the two paths the build removed were
`match_details/2027_01_08_na_ys_102049_ys_101745.json` and `match_details/2027_01_15_na_ys_101667_ys_101745.json`,
documents the details lane published after this build's base, and the content guard refused the push with "a commit
built on an older base must not delete work origin/main already published". A stale base cannot know that a document
it never saw should go, so the restore reports the removal and leaves the document where it is.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'restore_built_centre.py'


def _git(repo, *args):
    return subprocess.run(['git'] + list(args), cwd=str(repo), capture_output=True, text=True,
                          env={**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
                               'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'})


def _base(tmp):
    repo = Path(tmp) / 'r'
    (repo / 'match_details').mkdir(parents=True)
    _git(repo, 'init', '-q')
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:00:00Z', 'matches': []}))
    (repo / 'match_details' / 'another_lane.json').write_text('{"published": true}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'base')
    return repo


def _run(repo, ours):
    return subprocess.run([sys.executable, str(SCRIPT), '--from', ours], cwd=str(repo),
                          capture_output=True, text=True)


def test_a_path_the_build_removed_is_left_on_the_tip_and_reported(tmp_path):
    repo = _base(tmp_path)
    # our build: rewrites the centre and its tree does not carry the other lane's document
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:34:47Z', 'matches': [1]}))
    (repo / 'match_details' / 'another_lane.json').unlink()
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    # another lane moves the tip and its tree still carries the document
    (repo / 'match_details' / 'another_lane.json').write_text('{"published": true}')
    (repo / 'other.txt').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'someone else')
    r = _run(repo, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / 'match_details' / 'another_lane.json').exists(), 'the centre lane must not delete another lane\'s document'
    assert 'another_lane.json' in r.stdout, 'the removal has to be named in the log'
    assert json.loads((repo / 'match_center.json').read_text())['updated_at'] == '2026-12-15T11:34:47Z'
    staged = _git(repo, 'diff', '--cached', '--name-status').stdout.split()
    assert 'D' not in staged, staged


def test_a_path_the_build_wrote_is_restored(tmp_path):
    repo = _base(tmp_path)
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:34:47Z', 'matches': [1]}))
    (repo / 'fresh.json').write_text('{"new": true}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    (repo / 'other.txt').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'someone else')
    r = _run(repo, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / 'fresh.json').exists()
    assert json.loads((repo / 'match_center.json').read_text())['matches'] == [1]


def test_a_document_under_match_details_is_left_to_its_owner(tmp_path):
    """Run 49540307570: the commit carried stale copies of three match_details documents and lost the keys the
    details lane added after this build's base - `stopped` and `absent_dropped`. The centre lane does not own that
    directory, so the restore leaves every path under it on the tip."""
    repo = _base(tmp_path)
    (repo / 'match_details').mkdir(exist_ok=True)
    (repo / 'match_details' / 'index.json').write_text('{"rows": 1}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'a details document main carries')
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:34:47Z', 'matches': [1]}))
    (repo / 'match_details' / 'index.json').write_text('{"rows": 0}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    (repo / 'match_details' / 'index.json').write_text('{"rows": 1, "stopped": 1}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'the details lane adds a key')
    r = _run(repo, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    assert json.loads((repo / 'match_details' / 'index.json').read_text()) == {'rows': 1, 'stopped': 1}, \
        'the owner key survives the centre lane'
    assert 'match_details/index.json' in r.stdout, 'the log names the path it left alone'
    staged = _git(repo, 'diff', '--cached', '--name-status').stdout
    assert 'match_details' not in staged, staged

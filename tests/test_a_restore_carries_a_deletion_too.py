"""A build that removed a path restores that removal too, instead of dying on it.

Run 49530572132 (2026-12-15): the centre build committed 880 paths and deleted
`match_details/2027_01_08_17_00_ys_102049_ys_101745.json`. The push raced, `restore_built_centre` tried to check
every changed path out of that commit, and `git checkout <commit> -- <deleted path>` answered
`pathspec ... did not match any file(s) known to git` - exit 4, the step failed, and the lane published nothing
while the build itself was fine. A deletion is a change the build made; the restore has to carry it.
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
    (repo / 'match_details' / 'stale_doc.json').write_text('{"stale": true}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'base')
    return repo


def _run(repo, ours):
    return subprocess.run([sys.executable, str(SCRIPT), '--from', ours], cwd=str(repo),
                          capture_output=True, text=True)


def test_a_path_the_build_deleted_is_deleted_on_the_new_tip(tmp_path):
    repo = _base(tmp_path)
    # our build: rewrites the centre and removes a document it no longer publishes
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:34:47Z', 'matches': [1]}))
    (repo / 'match_details' / 'stale_doc.json').unlink()
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    # another lane moves the tip and its tree still carries the document
    (repo / 'match_details' / 'stale_doc.json').write_text('{"stale": true}')
    (repo / 'other.txt').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'someone else')
    assert (repo / 'match_details' / 'stale_doc.json').exists()
    r = _run(repo, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (repo / 'match_details' / 'stale_doc.json').exists(), 'the removal the build made has to land'
    assert json.loads((repo / 'match_center.json').read_text())['updated_at'] == '2026-12-15T11:34:47Z'
    staged = _git(repo, 'diff', '--cached', '--name-status').stdout.split()
    assert 'D' in staged and 'match_details/stale_doc.json' in staged, staged


def test_a_deletion_already_gone_on_the_tip_is_not_an_error(tmp_path):
    repo = _base(tmp_path)
    base = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    # our build drops the document
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-15T11:34:47Z', 'matches': [1]}))
    (repo / 'match_details' / 'stale_doc.json').unlink()
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    # the tip already dropped the same document for its own reason
    _git(repo, 'checkout', '-q', base)
    (repo / 'match_details' / 'stale_doc.json').unlink()
    (repo / 'other.txt').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'someone else dropped it too')
    r = _run(repo, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (repo / 'match_details' / 'stale_doc.json').exists()
    assert json.loads((repo / 'match_center.json').read_text())['matches'] == [1]

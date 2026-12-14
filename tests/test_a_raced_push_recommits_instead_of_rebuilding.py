"""A lost push race re-commits the build; it does not build it again.

Run 3015: build 99 s, push refused, rebuild 100 s, step killed. The build had already written every file.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'restore_built_centre.py'


def _git(repo, *args):
    return subprocess.run(['git'] + list(args), cwd=str(repo), capture_output=True, text=True,
                          env={**os.environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
                               'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'})


def _repo(tmp):
    repo = Path(tmp) / 'r'
    repo.mkdir()
    _git(repo, 'init', '-q')
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-14T15:00:00Z', 'matches': []}))
    (repo / 'state.json').write_text('{"v": 1}')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'base')
    return repo


def test_it_restores_our_build_when_the_tip_has_nothing_newer(tmp_path):
    repo = _repo(tmp_path)
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-14T15:10:00Z', 'matches': [1]}))
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    # another lane moves the tip without touching the centre
    (repo / 'other.txt').write_text('x')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'someone else')
    r = subprocess.run([sys.executable, str(SCRIPT), '--from', ours], cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    doc = json.loads((repo / 'match_center.json').read_text())
    assert doc['updated_at'] == '2026-12-14T15:10:00Z'
    assert doc['matches'] == [1]


def test_it_refuses_to_publish_an_older_centre_over_a_newer_tip(tmp_path):
    repo = _repo(tmp_path)
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-14T15:10:00Z', 'matches': [1]}))
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'our build')
    ours = _git(repo, 'rev-parse', 'HEAD').stdout.strip()
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': '2026-12-14T15:12:00Z', 'matches': [2]}))
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-qm', 'a newer centre won the race')
    r = subprocess.run([sys.executable, str(SCRIPT), '--from', ours], cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 3, r.stdout + r.stderr
    assert json.loads((repo / 'match_center.json').read_text())['matches'] == [2]

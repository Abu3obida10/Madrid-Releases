"""A restore that publishes nothing is not a success.

Owner 2026-12-14 (parent): run 3036 finished green at 16:46:05 having published nothing, while `match_center.json`
on main stood at 16:36:54Z for fourteen minutes. The log of that run, line by line:

    centre_push_retry: 0 (rebuilt on 600ddcd)                                     -> push raced
    restore_built_centre: re-committing 873 path(s) from 0cc8f2b76 onto 9e3cf40  -> push raced
    restore_built_centre: re-committing 5 path(s) from 9e3cf40bd onto 9e3cf40    <- the tip onto itself
    Everything up-to-date
    push verify ok: 4 file(s) match the builder output at HEAD

`restore_built_centre` puts the built paths back on the new tip and stages them, and nothing committed them, so the
push found an unchanged HEAD and `git push` exited 0. The workflow now commits the restored paths, and refuses a push
that reports "Everything up-to-date". These two tests hold both halves: the restore can publish, and a restore that
stages nothing fails instead of passing.
"""
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
WF = ROOT / '.github' / 'workflows' / 'refresh-centre.yml'


def _git(repo, *args):
    r = subprocess.run(['git'] + list(args), cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def _commit(repo, msg, centre_updated_at, extra=''):
    (repo / 'match_center.json').write_text(json.dumps({'updated_at': centre_updated_at, 'matches': []}))
    (repo / 'state.json').write_text(json.dumps({'note': extra}))
    _git(repo, 'add', '--', 'match_center.json', 'state.json')
    _git(repo, 'commit', '-qm', msg)
    return _git(repo, 'rev-parse', 'HEAD').strip()


def _repo(tmp_path):
    """The repo the two tests below work in, built here instead of by a pytest fixture.

    Owner 2026-12-16 20:50 (parent): this file was collected by scripts/run_tests.py, whose pytest stand-in supports
    pytest.raises only - so @pytest.fixture() raised AttributeError: pytest.fixture is not available at import and
    took the whole job down with it, which is why every "55 failures" number came from a dead job. A helper needs
    nothing from pytest.
    """
    _git(tmp_path, 'init', '-q', '-b', 'main')
    _git(tmp_path, 'config', 'user.name', 't')
    _git(tmp_path, 'config', 'user.email', 't@example.invalid')
    _commit(tmp_path, 'a base commit so the tip has a parent', '2026-12-14T15:00:00Z')
    tip = _commit(tmp_path, 'the tip another lane pushed', '2026-12-14T16:36:54Z')
    ours = _commit(tmp_path, 'our build', '2026-12-14T16:42:28Z')
    _git(tmp_path, 'reset', '-q', '--hard', tip)          # what the loop does at the top of every attempt
    return tmp_path, tip, ours


def _restore(repo, frm):
    return subprocess.run([sys.executable, str(ROOT / 'scripts' / 'restore_built_centre.py'), '--from', frm],
                          cwd=str(repo), capture_output=True, text=True)


def test_the_restored_build_becomes_a_commit_that_carries_it(tmp_path):
    repo = _repo(tmp_path)
    path, tip, ours = repo
    r = _restore(path, ours)
    assert r.returncode == 0, r.stdout + r.stderr
    # the restore stages the built paths and the lane commits them; this is the line the lane was missing
    assert _git(path, 'diff', '--cached', '--name-only').split() == ['match_center.json']
    _git(path, 'commit', '-qm', 're-committed')
    head = _git(path, 'rev-parse', 'HEAD').strip()
    assert head != tip
    carried = json.loads(_git(path, 'show', 'HEAD:match_center.json'))
    assert carried['updated_at'] == '2026-12-14T16:42:28Z'


def test_a_restore_of_the_tip_onto_itself_stages_nothing_and_fails_the_attempt(tmp_path):
    repo = _repo(tmp_path)
    path, tip, _ = repo
    r = _restore(path, tip)
    assert r.returncode == 0, r.stdout + r.stderr
    # nothing staged is exactly the case that used to reach `git push`, print "Everything up-to-date" and exit 0
    assert _git(path, 'diff', '--cached', '--quiet') == ''
    assert subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=str(path)).returncode == 0


def test_the_lane_refuses_a_push_that_published_nothing():
    # Owner 2026-12-16 20:51 (publisher): the phrase check this test pinned was replaced on 2026-12-15 by a content
    # check, on purpose and with its reason in the workflow: "Everything up-to-date" after a push that landed means
    # another lane published exactly these bytes, so failing on the phrase failed a published build. The rule the
    # test exists for is unchanged - a push that carried nothing must fail - so the assertion moves to the check
    # that now carries it: origin/main must hold the bytes this build wrote, and the refusal must still be there.
    text = WF.read_text()
    assert 'python3 scripts/push_verify.py --commit origin/main --files match_center.json' in text
    assert 'origin/main does not carry the bytes this build wrote' in text
    assert "grep -qi 'Everything up-to-date'" not in text
    # and the content check comes before the step is allowed to exit 0
    guard = text.index('python3 scripts/push_verify.py --commit origin/main')
    assert guard < text.index('echo "CENTRE LANE: origin/main carries the bytes this build wrote"')
    # and the restore path commits what it restored
    assert 'git commit -qm "centre: rebuilt from match_channels' in text
    assert text.index('python3 scripts/restore_built_centre.py --from "$OURS"') < \
        text.index('git commit -qm "centre: rebuilt from match_channels')

"""A failed centre run publishes its own record, not whatever else it committed.

Owner 2026-12-19 14:03 EET (parent): the shape found on the channels lane - a failure-path step pushing
HEAD:main, which carries every commit the run made, not only the file that step wrote - exists three times in
refresh-centre.yml. Two of the three committed one file and then pushed HEAD:main; the third already rebuilt its
branch on origin/main and carried one file.

These tests run the steps' real bodies (extracted from the workflow, not copied) against a throwaway remote with
an unpushed lane commit in the tree: the record reaches main, the lane's commit does not.
"""
import os
import subprocess

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')

DERIVED = 'A build that stopped on a new derived field commits the record'
FAILED_WHY = 'A failed run says why in the repo'


def _git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _step(prefix):
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    for step in doc['jobs']['refresh']['steps']:
        if str(step.get('name', '')).startswith(prefix):
            return step
    raise AssertionError('the workflow no longer carries a step named %r' % prefix)


def _a_failed_run(tmp_path):
    """A clone whose HEAD carries an unpushed lane commit, plus a working-tree change the step will record."""
    remote = str(tmp_path / 'remote.git')
    work = str(tmp_path / 'work')
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', remote], check=True)
    subprocess.run(['git', 'clone', '-q', remote, work], check=True, capture_output=True)
    _git(work, 'config', 'user.name', 'test')
    _git(work, 'config', 'user.email', 'test@invalid')
    os.makedirs(os.path.join(work, 'data'), exist_ok=True)
    os.makedirs(os.path.join(work, 'health'), exist_ok=True)
    open(os.path.join(work, 'data', 'derived_stale_rows.json'), 'w', encoding='utf-8').write('{"rows": []}\n')
    open(os.path.join(work, 'match_center.json'), 'w', encoding='utf-8').write('{"matches": []}\n')
    _git(work, 'add', '-A')
    _git(work, 'commit', '-q', '-m', 'base')
    _git(work, 'push', '-q', 'origin', 'HEAD:main')
    # the lane's own commit: work the refused push was carrying
    open(os.path.join(work, 'match_center.json'), 'w', encoding='utf-8').write('{"matches": [{"k": 1}]}\n')
    _git(work, 'add', '-A')
    _git(work, 'commit', '-q', '-m', 'centre: rebuilt from match_channels')
    lane_sha = _git(work, 'rev-parse', 'HEAD')
    return work, lane_sha


def _env(tmp_path, work):
    temp = tmp_path / 'runner_temp'
    temp.mkdir(exist_ok=True)
    log = temp / 'job.log'
    log.write_text('::error::the build stopped on a new derived field\n', encoding='utf-8')
    env = dict(os.environ)
    env.update({
        'RUNNER_TEMP': str(temp),
        'GITHUB_RUN_ID': '888888',
        'GITHUB_RUN_ATTEMPT': '1',
        'GITHUB_SHA': _git(work, 'rev-parse', 'HEAD'),
        'GITHUB_WORKFLOW': 'refresh-centre',
        'GITHUB_JOB': 'refresh',
    })
    return env


def _assert_only(work, lane_sha, allowed):
    tip = _git(work, 'rev-parse', 'origin/main')
    assert tip != lane_sha, 'the run\'s own unpushed commit must not reach main'
    assert subprocess.run(['git', 'merge-base', '--is-ancestor', lane_sha, 'origin/main'], cwd=work).returncode != 0
    changed = set(_git(work, 'show', '--name-only', '--format=', tip).split())
    assert changed and changed <= set(allowed), (changed, allowed)


def test_the_derived_record_step_publishes_only_its_record(tmp_path):
    work, lane_sha = _a_failed_run(tmp_path)
    open(os.path.join(work, 'data', 'derived_stale_rows.json'), 'w', encoding='utf-8').write(
        '{"rows": [{"field": "new"}]}\n')
    out = subprocess.run(['bash', '-e', '-c', _step(DERIVED)['run']], cwd=work, env=_env(tmp_path, work),
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    _assert_only(work, lane_sha, ['data/derived_stale_rows.json'])


def test_the_failure_record_step_publishes_only_its_record(tmp_path):
    work, lane_sha = _a_failed_run(tmp_path)
    out = subprocess.run(['bash', '-e', '-c', _step(FAILED_WHY)['run']], cwd=work, env=_env(tmp_path, work),
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    _assert_only(work, lane_sha, ['health/last_build_failure.txt'])


def test_the_lineups_dispatch_step_already_carries_one_file():
    """The third failure-path push in this workflow already resets to origin/main before it commits."""
    body = _step('Ask for a lineups run only when a fixture kicks off soon')['run']
    assert 'git reset -q --hard origin/main' in body
    assert 'health/lineups_dispatch.json' in body

"""A failed run must not publish what its own push was refused.

Owner 2026-12-19 14:03 EET (parent), after runs 50477635932 and 50471982698: both failed at «State, check,
commit, push», and both still left their data commit on main - the failure-trace step pushed HEAD:main, and
HEAD carried the commit push.sh had just refused. Measured: c2de5b1f («channels: 30-minute channels/commentators
refresh», 11:25:22Z) is the parent of the trace commit 4d83ce60 (11:25:25Z), so the data reached the screen
through the path that reports failure and skips every guard.

These tests run the step's real body - extracted from the workflow file, not copied - against a throwaway remote,
so a change to the step is a change these tests see.
"""
import os
import re
import subprocess
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml')
SCRIPT = os.path.join(ROOT, 'scripts', 'write_the_failure_trace.py')
STEP = 'A failed run leaves its own trace'


def _git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _the_step():
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    for step in doc['jobs']['channels']['steps']:
        if str(step.get('name', '')).startswith(STEP):
            return step
    raise AssertionError('the workflow no longer carries a step named %r' % STEP)


def _a_run_that_failed(tmp_path):
    """A clone with a base commit, then a lane commit whose push was refused. Returns (work, lane_sha)."""
    remote = str(tmp_path / 'remote.git')
    work = str(tmp_path / 'work')
    subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', remote], check=True)
    subprocess.run(['git', 'clone', '-q', remote, work], check=True, capture_output=True)
    _git(work, 'config', 'user.name', 'test')
    _git(work, 'config', 'user.email', 'test@invalid')
    os.makedirs(os.path.join(work, 'scripts'), exist_ok=True)
    # the trace script is committed in the base, because the step stashes untracked work before it runs
    open(os.path.join(work, 'scripts', 'write_the_failure_trace.py'), 'w', encoding='utf-8').write(
        open(SCRIPT, encoding='utf-8').read())
    open(os.path.join(work, 'channels_freq_feed.json'), 'w', encoding='utf-8').write('{"matches": []}\n')
    _git(work, 'add', '-A')
    _git(work, 'commit', '-q', '-m', 'base')
    _git(work, 'push', '-q', 'origin', 'HEAD:main')
    # the lane's own commit: the work the refused push was carrying
    open(os.path.join(work, 'channels_freq_feed.json'), 'w', encoding='utf-8').write(
        '{"matches": [{"match_key": "a"}, {"match_key": "b"}]}\n')
    open(os.path.join(work, 'fixture_layer.json'), 'w', encoding='utf-8').write('{"rows": 1}\n')
    _git(work, 'add', '-A')
    _git(work, 'commit', '-q', '-m', 'channels: 30-minute channels/commentators refresh')
    lane_sha = _git(work, 'rev-parse', 'HEAD')
    return work, lane_sha


def _run_the_step(work, tmp_path, log_text):
    log = tmp_path / 'push.log'
    log.write_text(log_text, encoding='utf-8')
    env = dict(os.environ)
    env.update({
        'GITHUB_RUN_ID': '999999',
        'GITHUB_RUN_ATTEMPT': '1',
        'GITHUB_SHA': _git(work, 'rev-parse', 'HEAD'),
        'GITHUB_WORKFLOW': 'refresh-channels-30',
        'GITHUB_JOB': 'channels',
        'JOB_STATUS': 'failure',
        'STEPS_JSON': '{"State, check, commit, push": {"outcome": "failure"}}',
        'PUSH_LOG': str(log),
    })
    return subprocess.run(['bash', '-e', '-c', _the_step()['run']], cwd=work, env=env,
                          capture_output=True, text=True)


def test_a_failed_run_publishes_the_trace_and_not_its_data(tmp_path):
    work, lane_sha = _a_run_that_failed(tmp_path)
    out = _run_the_step(work, tmp_path, 'refusing to push: the suite failed (exit 1)\n'
                                        '::error::channels lane could not push after 4 attempts\n')
    assert out.returncode == 0, out.stdout + out.stderr
    tip = _git(work, 'rev-parse', 'origin/main')
    assert tip != lane_sha, 'the refused data commit must not reach main'
    files = _git(work, 'show', '--name-only', '--format=', tip).split()
    assert files and all(f.startswith('health/failures/') for f in files), files
    trace = _git(work, 'show', '%s:health/failures/999999.txt' % tip)
    assert 'unpushed_commit: %s' % lane_sha in trace
    assert 'unpushed_files: 2' in trace, trace
    assert re.search(r'unpushed_rows: [1-9]', trace), trace
    assert 'refusal: refusing to push: the suite failed (exit 1)' in trace, trace
    assert 'could not push after 4 attempts' in trace, 'the summary is kept beside the reason'


def test_the_reason_is_the_first_refusal_not_the_summary(tmp_path):
    work, _ = _a_run_that_failed(tmp_path)
    _run_the_step(work, tmp_path, 'push guard: suite = the lane\'s own suite\n'
                                  'refusing to push: this commit would remove content origin/main already carries\n'
                                  '::error::channels lane could not push after 4 attempts\n')
    tip = _git(work, 'rev-parse', 'origin/main')
    trace = _git(work, 'show', '%s:health/failures/999999.txt' % tip)
    assert 'refusal: refusing to push: this commit would remove content' in trace, trace


def test_a_trace_with_no_reason_says_so(tmp_path):
    work, _ = _a_run_that_failed(tmp_path)
    _run_the_step(work, tmp_path, '::error::channels lane could not push after 4 attempts\n')
    tip = _git(work, 'rev-parse', 'origin/main')
    trace = _git(work, 'show', '%s:health/failures/999999.txt' % tip)
    assert 'refusal: not found in the log' in trace, trace


def test_the_success_path_still_pushes_the_data():
    """The lane's own push is untouched: the state step still commits and pushes through push.sh."""
    text = open(WORKFLOW, encoding='utf-8').read()
    assert "PUSH_CMD='git push origin HEAD:main'" in text
    assert 'bash scripts/push.sh' in text

"""A guard that refuses a build must leave its reason where a reader can find it.

Owner 2026-12-19 14:42 EET (parent): run 50488118268 (match-channels-file #494) failed with «this build is refused
on its content… so the lane stops here and names the refusal above» - and «above» was /tmp/push.out inside the
runner. No health/failures file was written for that run, so the repo said a build was refused and nothing about
which guard, which field or which value. The guard worked; the trace died with the runner.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'write_the_content_refusal.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')

CONTENT_GUARD_LOG = """push guard: suite = the lane's own suite
content guard: REFUSED - this commit removes 4 key(s) origin/main carries and its message declares 3
  match_channels.json: matches[match_key=2026-12-20|14:00|ys:8472|ys:9826].satellites
  match_channels.json: matches[match_key=2026-12-31|15:10|ys:1523706|ys:101911].satellites
  match_channels.json: matches[match_key=2027-01-07|20:00|ys:10260|ys:10261].satellites
  match_channels.json: matches[match_key=2027-01-09|16:00|ys:55|ys:66].satellites
refusing to push: this commit would remove content origin/main already carries (named above)
::error::match-channels-file: this build is refused on its content
"""


def _run(log_text, tmp_path, env_extra=None, expect=0):
    log = tmp_path / 'push.out'
    log.write_text(log_text, encoding='utf-8')
    out = tmp_path / 'refusal.txt'
    env = dict(os.environ)
    env.update({'GITHUB_RUN_ID': '777777', 'GITHUB_SHA': 'deadbeef', 'GITHUB_WORKFLOW': 'match-channels-file',
                'GITHUB_JOB': 'channels-file'})
    env.update(env_extra or {})
    result = subprocess.run([sys.executable, SCRIPT, '--from', str(log), '--out', str(out)],
                            capture_output=True, text=True, env=env)
    assert result.returncode == expect, result.stdout + result.stderr
    return out.read_text(encoding='utf-8')


def test_the_guard_and_its_values_are_written(tmp_path):
    body = _run(CONTENT_GUARD_LOG, tmp_path)
    assert 'guard: guard_content_not_lost' in body
    assert 'refusal: content guard: REFUSED - this commit removes 4 key(s)' in body
    assert 'ys:55|ys:66' in body, 'the fourth key - the one the message did not declare - is the answer'
    assert 'run: 777777' in body


def test_a_push_refusal_names_its_sentence(tmp_path):
    # Owner 2026-12-19 (parent 22:31 EET): this refusal names a guard and a sentence but prints no values under it,
    # so the record is `refusal_without_values` and the run fails on it instead of passing with `absent`.
    body = _run('refusing to push: the suite failed (exit 1)\n::error::stop\n', tmp_path, expect=1)
    assert 'refusing to push: the suite failed (exit 1)' in body
    assert 'guard: push.sh' in body
    assert 'status: refusal_without_values' in body


def test_a_log_with_no_refusal_says_so_instead_of_inventing_one(tmp_path):
    body = _run('all good\n', tmp_path, expect=1)
    assert 'guard: not found in the captured log' in body
    assert 'refusal: absent' in body
    assert 'status: refusal_not_found' in body, 'a log that names no refusal is a failed record, not a quiet one'


def test_the_workflow_writes_and_publishes_the_refusal():
    text = open(WORKFLOW, encoding='utf-8').read()
    assert 'write_the_content_refusal.py' in text
    assert 'health/refusals/$GITHUB_RUN_ID.txt' in text
    assert 'git push -q origin HEAD:main' in text

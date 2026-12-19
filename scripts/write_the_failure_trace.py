#!/usr/bin/env python3
"""Write health/failures/<run_id>.txt from inside the run that failed.

Owner 2026-12-19 (parent 06:25 EET): every lane failure must leave a file carrying the
run number, the step that failed and the literal refusal line - written by the step
itself, with no token. The recorder that existed (scripts/guard_a_failed_run_is_recorded.py)
runs outside the run, reads the GitHub API and needs a token, and it missed runs:
health/failures/50442554530.txt was never written and the newest file was 50386599318.

What this writes and what it refuses to invent:
  - run, sha, workflow, job status and created_at: from the runner's own environment.
  - the failing steps: from `toJSON(steps)`, so the name is the step's own name.
  - the refusal line: the last non-empty line of the log the failing step left behind
    (PUSH_LOG). If no log was left, the line is `absent` with that reason - a run with
    no captured output is not a run with no refusal.

Owner 2026-12-19 (parent 14:03 EET): that last line was always the caller's own summary
(«channels lane could not push after 4 attempts»), because the summary is printed after
push.sh has already said why. Runs 50477635932 and 50471982698 both recorded the summary
and threw the reason away, and a trace that keeps the summary is worse than no trace: the
reader thinks he knows. So the reason gets its own line, taken from the FIRST line that
names a refusal, and when there is none the file says so instead of quietly substituting.

Also from that day: a failed run's own commit reached main through this step's push
(step 20 pushed HEAD:main and carried the lane's commit with the trace). The caller now
publishes the trace alone, and this file says what was left behind: how many files and how
many rows of the run's own work have no way to the screen.
"""
import json
import os
import subprocess
import sys

# Lines a caller prints when it refuses to publish. These come before the summary, so the
# FIRST one is the reason and the last one is only the headline.
REASON_MARKERS = ('refusing to push:', 'refusing to publish:', 'REFUSED:')

REFUSAL_MARKERS = (
    'refus', 'REFUS', 'not a pass', 'NOT A PASS', 'failed', 'FAILED',
    'error', 'Error', 'ERROR', 'does not', 'cannot', 'abort',
)


def failing_steps(steps):
    """[(name, outcome)] for every step whose outcome is failure or cancelled."""
    out = []
    for name, body in (steps or {}).items():
        if not isinstance(body, dict):
            continue
        outcome = body.get('outcome') or body.get('conclusion') or ''
        if outcome in ('failure', 'cancelled'):
            out.append((name, outcome))
    return sorted(out)


def refusal_line(text):
    """The last line that reads like a refusal, or None."""
    if not text:
        return None
    for line in reversed([l.rstrip() for l in text.splitlines() if l.strip()]):
        if any(marker in line for marker in REFUSAL_MARKERS):
            return line
    return None


def the_reason(text):
    """The first line that names a refusal, or None. First, not last: see the docstring."""
    if not text:
        return None
    for line in text.splitlines():
        if any(marker in line for marker in REASON_MARKERS):
            return line.strip()
    return None


def unpushed_inventory(sha):
    """(files, rows) the run's own commit would have published, or None when unreadable.

    rows is added+deleted lines from `git show --numstat`: the unit this repo's data files
    are written in. The rule is printed beside the number so nobody has to guess it.
    """
    if not sha:
        return None
    try:
        out = subprocess.run(['git', 'show', '--numstat', '--format=', sha],
                             capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    files = rows = 0
    for line in out.stdout.splitlines():
        parts = line.split('\t')
        if len(parts) < 3:
            continue
        files += 1
        for value in parts[:2]:
            try:
                rows += int(value)
            except ValueError:
                pass
    return files, rows


def trace(env, steps, log_text, unpushed=None):
    failed = failing_steps(steps)
    if failed:
        named = ', '.join('%s (%s)' % (n, o) for n, o in failed)
    else:
        named = 'absent: no step reported a failure outcome to this step'
    line = refusal_line(log_text)
    if line is None:
        if log_text:
            line = 'absent: the captured log holds no line that reads like a refusal'
        else:
            line = 'absent: the failing step left no captured output for this step to read'
    reason = the_reason(log_text)
    lines = [
        'run: %s attempt %s' % (env.get('GITHUB_RUN_ID', 'absent'), env.get('GITHUB_RUN_ATTEMPT', '1')),
        'sha: %s' % env.get('GITHUB_SHA', 'absent'),
        'workflow: %s' % env.get('GITHUB_WORKFLOW', 'absent'),
        'job: %s' % env.get('GITHUB_JOB', 'absent'),
        'job status: %s' % env.get('JOB_STATUS', 'absent'),
        'created_at: %s' % env.get('RUN_CREATED_AT', 'absent'),
        'written: %s' % env.get('NOW_UTC', 'absent'),
        'failed step: %s' % named,
        'source: the run itself - toJSON(steps) and the log the failing step left, no token, no API',
        '--- why the push was refused (first line that names it) ---',
        'refusal: %s' % (reason or 'not found in the log - the summary below is all this run printed'),
        '--- the literal refusal line ---',
        line,
    ]
    if unpushed:
        lines += [
            '--- what this failed run did not publish ---',
            'unpushed_commit: %s' % unpushed.get('sha', 'absent'),
            'unpushed_files: %s' % unpushed.get('files', 'absent'),
            'unpushed_rows: %s' % unpushed.get('rows', 'absent'),
            'unpushed_rows_rule: added+deleted lines across the files in that commit (git show --numstat)',
        ]
    lines.append('')
    return '\n'.join(lines)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith('--')]
    out_dir = args[0] if args else 'health/failures'
    unpushed_sha = os.environ.get('UNPUSHED_SHA') or ''
    if '--unpushed-sha' in argv:
        idx = argv.index('--unpushed-sha')
        if idx + 1 < len(argv):
            unpushed_sha = argv[idx + 1]
            args = [a for a in args if a != unpushed_sha]
    log_path = os.environ.get('PUSH_LOG', '')
    log_text = ''
    if log_path and os.path.exists(log_path):
        with open(log_path, encoding='utf-8', errors='replace') as handle:
            log_text = handle.read()
    try:
        steps = json.loads(os.environ.get('STEPS_JSON') or '{}')
    except ValueError:
        steps = {}
    inventory = unpushed_inventory(unpushed_sha)
    unpushed = None
    if unpushed_sha:
        unpushed = {'sha': unpushed_sha}
        if inventory:
            unpushed['files'], unpushed['rows'] = inventory
    body = trace(os.environ, steps, log_text, unpushed)
    run_id = os.environ.get('GITHUB_RUN_ID') or 'no-run-id'
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, '%s.txt' % run_id)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(body)
    print('wrote %s' % path)
    print(body)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

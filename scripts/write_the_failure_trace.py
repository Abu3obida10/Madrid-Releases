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
"""
import json
import os
import sys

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


def trace(env, steps, log_text):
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
    return '\n'.join([
        'run: %s attempt %s' % (env.get('GITHUB_RUN_ID', 'absent'), env.get('GITHUB_RUN_ATTEMPT', '1')),
        'sha: %s' % env.get('GITHUB_SHA', 'absent'),
        'workflow: %s' % env.get('GITHUB_WORKFLOW', 'absent'),
        'job: %s' % env.get('GITHUB_JOB', 'absent'),
        'job status: %s' % env.get('JOB_STATUS', 'absent'),
        'created_at: %s' % env.get('RUN_CREATED_AT', 'absent'),
        'written: %s' % env.get('NOW_UTC', 'absent'),
        'failed step: %s' % named,
        'source: the run itself - toJSON(steps) and the log the failing step left, no token, no API',
        '--- the literal refusal line ---',
        line,
        '',
    ])


def main(argv):
    out_dir = argv[1] if len(argv) > 1 else 'health/failures'
    log_path = os.environ.get('PUSH_LOG', '')
    log_text = ''
    if log_path and os.path.exists(log_path):
        with open(log_path, encoding='utf-8', errors='replace') as handle:
            log_text = handle.read()
    try:
        steps = json.loads(os.environ.get('STEPS_JSON') or '{}')
    except ValueError:
        steps = {}
    body = trace(os.environ, steps, log_text)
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

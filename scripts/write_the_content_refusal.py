#!/usr/bin/env python3
"""Write what a content guard refused, from the push log, into a file a reader can open.

Owner 2026-12-19 14:42 EET (parent): run 50488118268 (match-channels-file #494) failed with
«this build is refused on its content, not on a race - retrying cannot change the answer, so the lane stops here
and names the refusal above». The refusal it named lived in /tmp/push.out inside the runner and died with it: no
health/failures file was written for that run, and nothing in the repo said which guard refused, which field, or
which value. A guard that refuses correctly and leaves no trace costs the same investigation as a guard that is
wrong.

This reads the log the lane already captured and writes the guard's own words:
  guard:            which guard refused, from the marker that matched
  refusal:          the guard's sentence, verbatim
  refused_values:   the lines the guard printed under it (keys, ids, paths), verbatim, capped
Nothing here decides whether the guard was right. It only stops the answer from being thrown away.
"""
import os
import sys

MARKERS = (
    ('content guard: REFUSED', 'guard_content_not_lost'),
    ('refusing to push:', 'push.sh (the guard is named in the sentence)'),
    ('REFUSED: platform', 'the platform-identity guard'),
)
MAX_VALUES = 40


def refusal(log_text):
    """(guard, sentence, [lines under it]) from the captured push log."""
    lines = [line.rstrip() for line in (log_text or '').splitlines()]
    for i, line in enumerate(lines):
        for marker, guard in MARKERS:
            if marker in line:
                values = []
                for follow in lines[i + 1:i + 1 + MAX_VALUES]:
                    if not follow.strip():
                        continue
                    if any(other in follow for other in ('refusing to push:', '::error::')):
                        break
                    values.append(follow.strip())
                return guard, line.strip(), values
    return None, None, []


def body(env, guard, sentence, values):
    out = [
        'run: %s attempt %s' % (env.get('GITHUB_RUN_ID', 'absent'), env.get('GITHUB_RUN_ATTEMPT', '1')),
        'sha: %s' % env.get('GITHUB_SHA', 'absent'),
        'workflow: %s' % env.get('GITHUB_WORKFLOW', 'absent'),
        'job: %s' % env.get('GITHUB_JOB', 'absent'),
        'written: %s' % env.get('NOW_UTC', 'absent'),
        '--- which guard refused ---',
        'guard: %s' % (guard or 'not found in the captured log'),
        '--- what it said, verbatim ---',
        'refusal: %s' % (sentence or 'absent: the captured log carries no line that names a refusal'),
        '--- the values it refused ---',
    ]
    out += values or ['refused_values: absent: the guard printed no line under its refusal']
    out.append('')
    return '\n'.join(out)


def main(argv):
    src = '/tmp/push.out'
    dst = None
    if '--from' in argv:
        src = argv[argv.index('--from') + 1]
    if '--out' in argv:
        dst = argv[argv.index('--out') + 1]
    try:
        with open(src, encoding='utf-8', errors='replace') as handle:
            text = handle.read()
    except OSError as error:
        text = ''
        print('the captured log could not be read (%s); the refusal will say so' % error, file=sys.stderr)
    guard, sentence, values = refusal(text)
    env = dict(os.environ)
    env.setdefault('NOW_UTC', '')
    rendered = body(env, guard, sentence, values)
    if dst:
        os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
        with open(dst, 'w', encoding='utf-8') as handle:
            handle.write(rendered)
        print('wrote %s' % dst)
    print(rendered)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

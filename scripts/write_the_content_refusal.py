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

RAW_SPAN = 25
MARKERS = (
    ('content guard: REFUSED', 'guard_content_not_lost'),
    ('refusing to push:', 'push.sh (the guard is named in the sentence)'),
    ('REFUSED: platform', 'the platform-identity guard'),
)
MAX_VALUES = 40


def refusal(log_text):
    """(guard, sentence, [lines it printed]) from the captured push log.

    Owner 2026-12-19 (parent 17:40 EET): match-channels-file runs #509-#511 wrote `refused_values: absent: the guard
    printed no line under its refusal` for a refusal that named four keys - and it did name them, ABOVE its verdict.
    `guard_content_not_lost` prints the files, the keys and the reason for each one, and only then the sentence
    `content guard: REFUSED - N key(s) may not leave`. Reading downward from that sentence found nothing. So the
    lines are read from both sides of the marker, and the block ends where the next guard line begins.
    """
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
                if not values:
                    # The guard that names its keys prints them before the verdict. Walk back to the start of its
                    # own block: a line that begins a new `content guard:` sentence ends it.
                    for before in reversed(lines[max(0, i - MAX_VALUES):i]):
                        if not before.strip():
                            continue
                        if before.startswith('content guard:'):
                            break
                        values.insert(0, before.strip())
                raw = lines[max(0, i - RAW_SPAN):i + RAW_SPAN + 1]
                return guard, line.strip(), values, raw
    return None, None, [], lines[-2 * RAW_SPAN:]


def status_of(guard, values):
    """What this file is worth as a record, in one word.

    Owner 2026-12-19 (parent 22:31 EET): "`absent` تبقى مستحيلة، مش مسجّلة ... لما يلاقي مفيش قيم مايكتبش `absent`
    ويتعدى — يكتب الملف بحالة `refusal_without_values` ويرجع exit 1، فالرفض الصامت يبقى هو نفسه فشل مسجّل." Measured
    that evening: 13 of the 24 refusal files in the last day said `refused_values: absent` — the guard refused, the
    file was written, and nothing in it said what was refused. A record that cannot name the thing it refused is a
    file that makes the next reader repeat the investigation.
    """
    if not guard:
        return 'refusal_not_found'
    if not values:
        return 'refusal_without_values'
    return 'ok'


def body(env, guard, sentence, values, status, raw):
    out = [
        'run: %s attempt %s' % (env.get('GITHUB_RUN_ID', 'absent'), env.get('GITHUB_RUN_ATTEMPT', '1')),
        'sha: %s' % env.get('GITHUB_SHA', 'absent'),
        'workflow: %s' % env.get('GITHUB_WORKFLOW', 'absent'),
        'job: %s' % env.get('GITHUB_JOB', 'absent'),
        'written: %s' % env.get('NOW_UTC', 'absent'),
        '--- status ---',
        'status: %s' % status,
        '--- which guard refused ---',
        'guard: %s' % (guard or 'not found in the captured log'),
        '--- what it said, verbatim ---',
        'refusal: %s' % (sentence or 'absent: the captured log carries no line that names a refusal'),
        '--- the values it refused ---',
    ]
    if values:
        out += values
    else:
        # Never `absent` and then a clean exit: the word stays, but the file says what it is and the run fails on it.
        out.append('refused_values: none printed by the guard - see the raw output below')
    out.append('--- raw output around the refusal (verbatim) ---')
    out += raw or ['(the captured log was empty)']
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
    guard, sentence, values, raw = refusal(text)
    status = status_of(guard, values)
    env = dict(os.environ)
    env.setdefault('NOW_UTC', '')
    rendered = body(env, guard, sentence, values, status, raw)
    if dst:
        os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
        with open(dst, 'w', encoding='utf-8') as handle:
            handle.write(rendered)
        print('wrote %s' % dst)
    print(rendered)
    if status != 'ok':
        print('the refusal record is not usable: status=%s - a refusal that cannot say what it refused is a failed '
              'record, not a quiet one' % status, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

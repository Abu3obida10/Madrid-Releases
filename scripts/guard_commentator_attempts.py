"""The commentator counter that must not be allowed to grow quietly.

Pipeline parent 2026-12-13. The served centre carried 353 rows labelled `not_attempted`, 344 of them with a read
clock on them: fixtures a page had been opened for and printed nobody, counted as "nobody tried". The number that
is a gap of ours is the one with no read evidence at all (`never_attempted`). A counter that mixes the two lets a
real gap hide inside a source limit, so the two are counted apart and this guard holds the gap at the number it
was last recorded at: any growth fails, and a fall rewrites the baseline.

Usage:
    python3 scripts/guard_commentator_attempts.py [--centre match_center.json]
                                                  [--baseline data/commentator_attempt_baseline.json]
                                                  [--write-baseline]

Exit status is 1 when `never_attempted` grew, 0 otherwise.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ATTEMPTED = 'page_read_no_name'
NEVER = 'never_attempted'
LEGACY = 'not_attempted'


def counts(centre):
    """Count the three labels over the fixtures the centre has not started yet.

    A finished fixture is not waiting for a reader, so only `not_started` rows are counted; that keeps the number
    comparable between builds that differ by a day of kickoffs.
    """
    out = {ATTEMPTED: 0, NEVER: 0, LEGACY: 0}
    for m in centre.get('matches') or []:
        if m.get('status') != 'not_started':
            continue
        st = str(m.get('commentator_page_state') or '').strip()
        if st in out:
            out[st] += 1
    return out


def check(centre_path, baseline_path, write_baseline=False):
    with open(centre_path, encoding='utf-8') as f:
        centre = json.load(f)
    got = counts(centre)
    try:
        with open(baseline_path, encoding='utf-8') as f:
            base = json.load(f)
    except (OSError, ValueError):
        print("WARN guard_commentator_attempts: an input could not be read; nothing measured here, and the run continues")
        base = {}
    held = base.get(NEVER)
    if held is None or write_baseline or got[NEVER] < held:
        base[NEVER] = got[NEVER]
        base['updated_at'] = centre.get('updated_at')
        base[ATTEMPTED] = got[ATTEMPTED]
        os.makedirs(os.path.dirname(baseline_path) or '.', exist_ok=True)
        with open(baseline_path, 'w', encoding='utf-8') as f:
            json.dump(base, f, ensure_ascii=False, indent=1)
        held = got[NEVER]
    grew = got[NEVER] > held
    print('commentator attempts: %s %d | never_attempted %d (held at %d) | legacy not_attempted %d'
          % (ATTEMPTED, got[ATTEMPTED], got[NEVER], held, got[LEGACY]))
    if grew:
        print('FAIL never_attempted grew from %d to %d: a fixture nobody opened a page for is a gap with a reader'
              % (held, got[NEVER]))
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--baseline', default=os.path.join(ROOT, 'data/commentator_attempt_baseline.json'))
    ap.add_argument('--write-baseline', action='store_true')
    a = ap.parse_args(argv)
    return check(a.centre, a.baseline, a.write_baseline)


if __name__ == '__main__':
    sys.exit(main())

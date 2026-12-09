#!/usr/bin/env python3
"""Write down how the FotMob id resolver ended, so a failure is a number in a file.

Owner 2026-12-09 (parent): the resolver step ended with `|| echo "::warning::..."`, which puts the exit code in a
run annotation nobody opens. `data/fotmob_id_fixes.json` sat at its 2026-12-06 stamp through at least two cycles
after the step went in (07:16Z and 07:49Z), and from every file it was impossible to tell "fired and proved
nothing" from "fired and failed" - the two cases that mean opposite things about the queue.

So the step keeps the resolver's own output in a log, hands the exit code here, and this writes
`data/resolver_last_run.json` with the code, the last lines of the log, and the stamp the fixes file carries
after the run. `last_run_at` is the field name the feed gate already reads on a file that declares a clock, so a
resolver that stops moving is visible to the same check that watches the other lanes' clocks.

This script always exits 0: it records a failure, it is not one. The number it writes is what fails a check.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'data', 'resolver_last_run.json')
FIXES = os.path.join(ROOT, 'data', 'fotmob_id_fixes.json')
TAIL_LINES = 8


def _tail(path, lines=TAIL_LINES):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            got = [ln.rstrip() for ln in fh if ln.strip()]
    except OSError:
        return []
    return [ln[:400] for ln in got[-lines:]]


def _fixes_state():
    """The stamp and the row count the fixes file carries now, or None when it cannot be read."""
    try:
        with open(FIXES, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None, None
    return doc.get('updated_at'), len(doc.get('matches') or {})


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--exit-code', type=int, required=True)
    ap.add_argument('--log', default='/tmp/resolver.log')
    ap.add_argument('--now', default=None, help='ISO stamp, for a test; defaults to now in UTC')
    args = ap.parse_args(argv)

    now = args.now
    if not now:
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    fixes_updated_at, fixes_rows = _fixes_state()
    doc = {
        'schema': 'resolver-last-run/1',
        'ran_at': now,
        'last_run_at': now,
        'exit_code': args.exit_code,
        'ok': args.exit_code == 0,
        'fixes_updated_at': fixes_updated_at,
        'fixes_matches': fixes_rows,
        'log_tail': _tail(args.log),
        'note': ('exit_code is the resolver process exit, kept even when the lane continues; a non-zero code here '
                 'with an unchanged fixes_updated_at is a lane that fired and failed, which is not the same thing '
                 'as a lane that fired and proved nothing'),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('resolver_last_run: exit_code %d, fixes_updated_at %s, fixes_matches %s'
          % (args.exit_code, fixes_updated_at, fixes_rows))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""A row in the live file that says "not started" long after its kickoff is a row the app shows wrong.

Owner 2026-12-18 (parent 09:56 EET). Measured on the served `match_live.json`: nine rows at `status: scheduled` with
`status_note: delayed`, kickoff `2026-12-17T20:00Z`, **716 minutes old**, their `read_at_utc` frozen at 18:24-18:27Z -
while the centre already carried all nine as `finished` with a score (2-1, 2-0, 0-2, 0-6, 0-3, 1-0, 5-1, 0-0, 4-1).

The rule `max_kick_min = 210` was correct and was not reaching them: it is applied to the rows a run reads, and these
had left the read window hours earlier, so nothing ever re-evaluated them. `scripts/live_scope.py` now drops such a
row and records its key, status and age under `rows_dropped_never_started_keys`.

This guard is the net under that: any row in the published file whose kickoff passed more than the window and whose
status still says it has not started is red, with its key named.

usage: guard_a_live_row_that_never_started.py [match_live.json] [--max-kick-min 210]
"""
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_window  # noqa: E402  one definition of "how long a match can last", the worker's

NOT_STARTED = ('scheduled', 'delayed', 'not_started', '')


def offenders(doc, max_kick_min, now=None, grace_min=15.0):
    """Rows that were ALREADY past the window when the file was written, plus rows a cycle past it now.

    Owner 2026-12-19 (parent 16:33 EET): the guard measured every row against the clock it ran at, and the writer
    measures against the clock of the cycle that wrote the file. Five rows at a 11:00 kickoff read 199 minutes at the
    lane's 14:19 write - inside the 210-minute window - and 213 minutes when this guard ran at 14:33: a row that
    crosses the line between two cycles was reported as a frozen file. The file is a statement about its own moment,
    so that is the first clock: a row already past the window at `generated_utc` is red whatever else is true, and a
    row past it only by the slack of one cycle (15 minutes) is not.
    """
    stamp = (doc or {}).get('generated_utc')
    now = now or _now()
    out = []
    for row in (doc or {}).get('rows') or []:
        if not isinstance(row, dict):
            continue
        status = str(row.get('status') or '').strip().lower()
        if status not in NOT_STARTED:
            continue
        at_write = live_window.kickoff_age_min(row, stamp) if stamp else None
        at_now = live_window.kickoff_age_min(row, now)
        if at_write is None and at_now is None:
            continue
        if (at_write is not None and at_write > max_kick_min) or \
                (at_now is not None and at_now > max_kick_min + grace_min):
            out.append({'match_key': row.get('match_key'), 'status': status,
                        'age_min': round(at_now if at_now is not None else at_write, 1),
                        'age_at_write_min': round(at_write, 1) if at_write is not None else None,
                        'read_at_utc': row.get('read_at_utc')})
    return out


def _now():
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    max_kick_min = None
    if '--max-kick-min' in argv:
        i = argv.index('--max-kick-min')
        max_kick_min = float(argv[i + 1])
        del argv[i:i + 2]
    paths = argv or [os.path.join(ROOT, 'match_live.json')]
    failed = 0
    for path in paths:
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            print('::error::live-row guard: %s could not be read (%r) - a file that cannot be checked is not a pass'
                  % (path, e))
            failed += 1
            continue
        limit = max_kick_min if max_kick_min is not None else float(
            (doc or {}).get('window_min') or live_window.read_max_kick_min()[0] or 210)
        bad = offenders(doc, limit)
        if bad:
            failed += 1
            print('::error::live-row guard: %s carries %d row(s) that still say they have not started more than %s '
                  'minute(s) after their kickoff: %s'
                  % (path, len(bad), limit, ', '.join('%s (%s, %.0f min, read %s)'
                                                      % (b['match_key'], b['status'], b['age_min'], b['read_at_utc'])
                                                      for b in bad[:12])))
        else:
            print('%s: 0 row(s) say they have not started past the %s minute window' % (path, limit))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

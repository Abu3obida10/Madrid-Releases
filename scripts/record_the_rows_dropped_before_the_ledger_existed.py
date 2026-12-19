#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Write the rows that left before the ledger existed into the ledger, from the commits themselves.

Owner 2026-12-18 (parent 10:41 EET). Nine rows left `match_live.json` at 08:29Z - 476 -> 467, in the live lane's
commit `bd0fa903` - and the record of why they left did not exist yet: the ledger landed at `d7926445`, after them.
A hand-written entry inside a file a lane rebuilds is an edit that disappears in the first cycle, and nobody can tell
afterwards where it came from. So this is a script, it reads the difference from git, and it says in the entry that
the reason is not the ordinary one:

    why: dropped_before_the_ledger_existed

That is the truth - they left for the reason `live_scope.drop_rows_that_never_started` exists (a kickoff more than the
window ago, still saying it had not started), but they left before anything wrote that reason down, and a reader in a
week has to be able to tell a row recorded at the time from a row recorded afterwards.

Idempotent: an entry whose `match_key` is already in the ledger is not written twice.

usage:
    python3 scripts/record_the_rows_dropped_before_the_ledger_existed.py --before f9cf14f2 --after bd0fa903 \\
        --at 2026-12-18T08:29:22Z            # measure
    ... --write                                # write them into match_live.json
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_window  # noqa: E402  the same window the drop rule uses

WHY = 'dropped_before_the_ledger_existed'
LEDGER = 'rows_dropped_never_started_keys'
COUNT = 'rows_dropped_never_started'


def _show(rev, path='match_live.json'):
    out = subprocess.run(['git', 'show', '%s:%s' % (rev, path)], capture_output=True, text=True, cwd=ROOT)
    if out.returncode != 0:
        raise SystemExit('cannot read %s:%s - %s' % (rev, path, out.stderr.strip()[:200]))
    return json.loads(out.stdout)


def rows_that_left(before, after, at):
    """The entries to add: every row in `before` whose match_key is not in `after`, with its own numbers."""
    keep = {r.get('match_key') for r in (after.get('rows') or [])}
    entries = []
    for row in (before.get('rows') or []):
        key = row.get('match_key')
        if not key or key in keep:
            continue
        age = live_window.kickoff_age_min(row, at)
        entries.append({'match_key': key, 'status': str(row.get('status') or '').lower(),
                        'age_min': round(age, 1) if age is not None else None,
                        'dropped_at': at, 'why': WHY})
    return entries


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', required=True, help='the commit that still carried the rows')
    ap.add_argument('--after', required=True, help='the commit that no longer carries them')
    ap.add_argument('--at', required=True, help='when the drop happened (the later commit\'s read clock)')
    ap.add_argument('--live', default=os.path.join(ROOT, 'match_live.json'))
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    entries = rows_that_left(_show(a.before), _show(a.after), a.at)
    print('rows that left between %s and %s: %d' % (a.before, a.after, len(entries)))
    for e in entries:
        print('  %s (%s, %s min)' % (e['match_key'], e['status'], e['age_min']))
    if not a.write:
        print('dry run - pass --write to put them in the ledger')
        return 0
    with open(a.live, encoding='utf-8') as fh:
        live = json.load(fh)
    ledger = [e for e in (live.get(LEDGER) or []) if isinstance(e, dict)]
    have = {e.get('match_key') for e in ledger}
    added = [e for e in entries if e['match_key'] not in have]
    if not added:
        print('the ledger already carries all of them; nothing written')
        return 0
    live[LEDGER] = (ledger + added)[-50:]
    live[COUNT] = len(live[LEDGER])
    with open(a.live, 'w', encoding='utf-8') as fh:
        json.dump(live, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('ledger: %d entries (%d added)' % (len(live[LEDGER]), len(added)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

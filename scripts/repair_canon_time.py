#!/usr/bin/env python3
"""Re-read a file's canon times from the kickoff each row publishes, leaving every id in the canon alone.

Owner 2026-12-08 (parent). The kickoff and the canon are written by two different places, so a row whose kickoff
was corrected from the source keeps a canon that spells the old instant, and the two fields that are meant to be
one value disagree inside the same row. This is the repair, and it is deliberately narrow: it moves the time and
nothing else. The ids inside a canon are identity, not a rendering of the row's slugs, and rebuilding them is how
a repair turns into a rename (two of the three rows repaired on 2026-12-08 carry `ys:` ids while their slugs are
club slugs). tests/test_canon_time_form.py pins that rule.

    python3 scripts/repair_canon_time.py match_channels.json            # dry run: what would change
    python3 scripts/repair_canon_time.py match_channels.json --write    # apply, stamp updated_at, note the rows

Read-only without --write. Prints one line per row, so a dry run is the evidence for the write.
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity  # noqa: E402

LISTS = ('matches', 'rows')


def rows_of(doc):
    for key in LISTS:
        if isinstance(doc.get(key), list):
            return key, doc[key]
    return None, []


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument('path')
    a.add_argument('--write', action='store_true')
    a.add_argument('--now', default=None, help='stamp to use instead of the clock, for a reproducible run')
    opts = a.parse_args(argv)
    doc = json.load(open(opts.path, encoding='utf-8'))
    key, rows = rows_of(doc)
    if key is None:
        print('%s: no row list to walk' % opts.path)
        return 2
    changed = []
    for row in rows:
        canon = row.get('canon') or ''
        kickoff = row.get('kickoff_utc') or ''
        if not canon or not kickoff:
            continue
        new = match_identity.retime_canon(canon, kickoff)
        if new != canon:
            changed.append((row.get('match_key') or row.get('key') or '', canon, new))
            row['canon'] = new
    for match_key, before, after in changed:
        print('%s: canon %r -> %r' % (match_key, before, after))
    print('%s: %d row(s) %s' % (opts.path, len(changed), 'rewritten' if opts.write and changed else 'would change'))
    if not opts.write or not changed:
        return 0
    now = opts.now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc['updated_at'] = now
    if isinstance(doc.get('note'), str):
        doc['note'] = doc['note'] + (
            ' | %s: canon repaired in %d row(s) whose kickoff_utc had already been corrected from the source: '
            'canon still spelled the pre-correction instant, so the two fields that are supposed to be one value '
            'disagreed inside the same row. The time is taken from the row own kickoff_utc and the ids inside '
            'canon are left exactly as they were (match_identity.retime_canon). Rows: %s'
            % (now, len(changed), ', '.join(k for k, _, _ in changed)))
    open(opts.path, 'w', encoding='utf-8').write(json.dumps(doc, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())

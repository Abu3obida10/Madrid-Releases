#!/usr/bin/env python3
"""Put back the source a retired ban had taken off the row, and say on the row why it went and why it came back.

Owner 2026-12-17 (parent 10:22 Cairo). `match_h2h.json` carries 226 of 443 rows (51%) marked
`value_source_banned_host: www.fotmob.com`, read between 2026-12-07 and 2026-12-12, and not one of them after the
owner's decision on 2026-12-11 that no source is forbidden ("مفيش اي شروط نهائي"). `publish_guard.BANNED_HOSTS` has
been empty since `856fc1eb1`, so the predicate the write path uses answers "not banned" - the marker is the only thing
still saying otherwise, and it is the row's own record of a policy that no longer exists.

Two things are wrong when a marker outlives its policy:
  * the row reads as "this value may not be restated", so nothing re-reads it, and half the file stays half-built;
  * the URL the value came from was taken off the row and kept in `value_source_banned_was`, so a later reader cannot
    even find the page.

This pass only touches rows whose host the current policy does not ban. It restores `source_url` from the record of
what was removed, drops the two markers, and writes `unblocked_at` and `unblocked_reason` on the row - on the row,
not in a report, so a reader a month from now can see why it was closed and why it was opened.

Usage:
  unblock_the_values_a_retired_policy_marked.py            report only
  unblock_the_values_a_retired_policy_marked.py --write    write match_h2h.json
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_guard  # noqa: E402

FILE = 'match_h2h.json'
REASON = 'owner permitted all sources 2026-12-11'
MARKERS = ('value_source_banned_host', 'value_source_banned_was')


def still_banned(host):
    """Whether the policy the write path uses forbids this host now. The predicate, not a copy of it."""
    return publish_guard.is_banned_source('https://%s/' % str(host or '').strip())


def unblock(doc, now=None):
    """(rows touched, hosts seen) for the rows a retired ban marked. Changes `doc` in place."""
    now = now or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    rows = doc.get('fixtures') or []
    touched, hosts = 0, {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        host = row.get('value_source_banned_host')
        if not host or still_banned(host):
            continue
        was = row.get('value_source_banned_was') or {}
        path = str(was.get('was') or '')
        if path.startswith('/') and not row.get('source_url'):
            row['source_url'] = 'https://%s%s' % (host, path)
        for k in MARKERS:
            row.pop(k, None)
        row['unblocked_at'] = now
        row['unblocked_reason'] = REASON
        touched += 1
        hosts[host] = hosts.get(host, 0) + 1
    return touched, hosts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--file', default=os.path.join(ROOT, FILE))
    args = ap.parse_args()
    doc = json.load(open(args.file, encoding='utf-8'))
    before = len(doc.get('fixtures') or [])
    touched, hosts = unblock(doc)
    print('%s: %d row(s) of %d carried a retired ban; %d unblocked (%s)'
          % (FILE, sum(hosts.values()) + 0, before, touched,
             ', '.join('%s %d' % (h, n) for h, n in sorted(hosts.items())) or 'none'))
    if not touched:
        return 0
    if not args.write:
        print('report only; pass --write to change the file')
        return 0
    with open(args.file, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('wrote %s' % args.file)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

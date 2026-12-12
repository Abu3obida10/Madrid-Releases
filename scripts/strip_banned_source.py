#!/usr/bin/env python3
"""Take a banned host out of a data file, and record that it was there.

Why this exists (parent 2026-12-13 01:33): four Egyptian lineup shards were published with
`lineup_source: "optaSdapi"` and `source_url: https://www.fotmob.com/match/...`. FotMob is a banned host in this
repo, and its own terms forbid that use, so a file that carries it is not a record of a source - it is a record of
a source we are not allowed to have. A wider scan found 354 of the 434 published lineup shards carry the host
somewhere: the top-level source_url, the venue, the referee, both coaches, every player's source_url, and the photo
URLs (images.fotmob.com).

What it does to one file:
  * every string field whose value carries a banned host becomes null - the host is not carried forward, not even
    in a note;
  * `lineup_source` becomes `source_unknown` when the file's own `source_url` was the banned one, because the
    label claimed a source the file cannot show;
  * `banned_source_removed` is written on the row: the hosts that were found, how many fields were cleared, where
    they were, and when. The host name is recorded because a removal is recorded; the URL is not, because a
    removed link must not be republished.

What it will not do:
  * touch a file that carries no banned host (a clean file is left byte-identical);
  * decide a file is fine because only its photos carried the host - a photo URL is still a request the launcher
    makes to that host;
  * run without --write: the default is a report of what would change, file by file.

The durable fix is not here. These shards are written by the lineups lane, so that lane's next run restores
whatever this removes until its reader stops recording the host. This script is the cleanup and the record; the
writer change belongs to the lane that owns lineups/.

Usage: strip_banned_source.py [--glob 'lineups/*.json'] [--only FILE ...] [--host fotmob.com] [--write] [--now ISO]
Exit 0 when it scanned at least one file, 2 when the glob matched nothing.
"""
import argparse
import datetime as dt
import glob as globmod
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
# The domain and the brand: a field that says "FotMob match page" carries the same host without the .com, and a
# photo URL on images.fotmob.com carries it as a subdomain. Matching the bare name catches all three.
HOSTS = ('fotmob', 'sofascore')
RECORD = 'banned_source_removed'


def now_utc(explicit=None):
    if explicit:
        return dt.datetime.fromisoformat(explicit.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def scrub_doc(doc, hosts):
    """Null every string carrying a banned host, in place, and say which field paths lost a value."""
    cleared = {}

    def apply(node, path):
        if isinstance(node, dict):
            for k in list(node.keys()):
                if k == RECORD:
                    continue  # the record of a removal keeps the host name; that is what it is for
                node[k] = apply(node[k], '%s/%s' % (path, k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                node[i] = apply(v, path + '/*')
        elif isinstance(node, str):
            low = node.lower()
            if any(host in low for host in hosts):
                field = path.split('/*')[0]
                cleared[field] = cleared.get(field, 0) + 1
                return None
        return node

    apply(doc, '')
    return cleared


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default='lineups/*.json')
    ap.add_argument('--only', nargs='*', default=None, help='explicit paths, relative to the repo root')
    ap.add_argument('--host', action='append', default=None,
                    help='banned host (repeatable; default fotmob.com and sofascore.com)')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--now', default=None)
    args = ap.parse_args()
    hosts = tuple(h.lower() for h in (args.host or HOSTS))
    files = ([os.path.join(ROOT, f) for f in args.only] if args.only
             else sorted(globmod.glob(os.path.join(ROOT, args.glob))))
    if not files:
        print('no file matched %s; nothing to do' % (args.only or args.glob))
        return 2
    now = iso(now_utc(args.now))
    touched = 0
    fields_total = 0
    for path in files:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        cleared = scrub_doc(doc, hosts)
        if not cleared:
            continue
        touched += 1
        fields_total += sum(cleared.values())
        print('%s: %d fields cleared (%s)' % (os.path.relpath(path, ROOT), sum(cleared.values()),
                                             ', '.join('%s=%d' % (k, v) for k, v in sorted(cleared.items()))))
        if not args.write:
            continue
        if doc.get('lineup_source') and doc.get('source_url') is None:
            doc['lineup_source'] = 'source_unknown'
        previous = doc.get(RECORD) or {}
        where = dict(previous.get('where') or {})
        for k, v in cleared.items():
            where[k] = where.get(k, 0) + v
        canonical = {'fotmob.com' if h.startswith('fotmob') else 'sofascore.com'
                     for h in set(hosts) | set(previous.get('hosts') or [])}
        doc[RECORD] = {
            'hosts': sorted(canonical),
            'fields_cleared': sum(where.values()),
            'where': {k: v for k, v in sorted(where.items())},
            'removed_at_utc': now,
            'note': 'the URL is not kept: a removed link must not be republished',
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=False)
            f.write('\n')
    print('%s: %d files, %d fields carrying %s' % ('wrote' if args.write else 'would change',
                                                   touched, fields_total, '/'.join(hosts)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

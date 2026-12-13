#!/usr/bin/env python3
"""The merge log describes the file the lane will publish, not the file `channel_merge` left behind.

2026-12-13 (parent): `channel_merge_log.json` records `describes_sha256` at the moment `channel_merge` writes it,
and three later steps in the same lane write `match_channels.json` again - `merge_channel_fill_reconcile`,
`channels_side_order`, `apply_kickoff_contract`. None of them touches the log, and the last step of the lane compares
the log's sha against the file the run built, so the check passed on the cycles where those three changed nothing and
refused the commit on the cycles where they changed something. It was green on the quiet days and red on the days
with work in them, which is the one shape a guard must never have: it looked like protection and it was decoration,
and it would have stayed green forever if nobody had bought a channel.

An artifact written in the middle of a lane describes the middle of the lane. This runs after the last writer and
before the commit, and points the log at the file on disk. It keeps what the merge said in `restamped_from`, so the
move is on the record rather than erased.
"""
import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, 'channel_merge_log.json')
FILE = os.path.join(ROOT, 'match_channels.json')


def _stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def restamp(log_path=None, file_path=None, after=None, now=None):
    """Point the log at the file on disk. Returns the field changes it made, empty when it was already right."""
    log_path = log_path or LOG
    file_path = file_path or FILE
    with open(log_path, encoding='utf-8') as fh:
        doc = json.load(fh)
    with open(file_path, 'rb') as fh:
        raw = fh.read()
    sha = hashlib.sha256(raw).hexdigest()
    before = doc.get('describes_sha256')
    changes = {}
    if before != sha:
        changes['describes_sha256'] = sha
        if before:
            changes['restamped_from'] = before
        changes['restamped_after'] = after or 'unspecified'
        changes['restamped_at'] = now or _stamp()
    body = json.loads(raw)
    channels = body.get('channels') if isinstance(body, dict) else None
    if isinstance(channels, list) and doc.get('describes_matches') != len(channels):
        changes['describes_matches'] = len(channels)
    updated = body.get('updated_at') if isinstance(body, dict) else None
    if updated and doc.get('describes_updated_at') != updated:
        changes['describes_updated_at'] = updated
    if changes:
        doc.update(changes)
        with open(log_path, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=1) + '\n')
    return changes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--log', default=None)
    ap.add_argument('--file', default=None)
    ap.add_argument('--after', default=None,
                    help='the steps that wrote the file after channel_merge, for the record')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    log_path = args.log or LOG
    file_path = args.file or FILE
    if not os.path.exists(log_path):
        print('::error::merge log missing: %s' % log_path)
        return 1
    if not os.path.exists(file_path):
        print('::error::the file the log should describe is missing: %s' % file_path)
        return 1
    if not args.write:
        with open(log_path, encoding='utf-8') as fh:
            doc = json.load(fh)
        with open(file_path, 'rb') as fh:
            sha = hashlib.sha256(fh.read()).hexdigest()
        same = doc.get('describes_sha256') == sha
        if args.json:
            print(json.dumps({'agrees': same, 'log_sha256': doc.get('describes_sha256'), 'file_sha256': sha},
                             ensure_ascii=False))
        else:
            print('merge log agrees with the file: %s' % ('yes' if same else 'no'))
        return 0 if same else 1
    changes = restamp(log_path, file_path, after=args.after)
    if args.json:
        print(json.dumps({'changed': changes}, ensure_ascii=False))
        return 0
    if changes:
        print('merge log restamped to the file on disk: %s' % ', '.join(sorted(changes)))
    else:
        print('merge log already describes the file on disk')
    return 0


if __name__ == '__main__':
    sys.exit(main())

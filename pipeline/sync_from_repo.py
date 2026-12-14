#!/usr/bin/env python3
"""Pull the channels lane's code and state from the repo, when they are there.

Owner 2026-12-14 (parent 11:55 EET): the whole lane - 95 KB of code and 355 KB of state - lived in one agent's box
and in no repo. If the box went, the code went with it, the state came back empty, and the lane would re-read pages
it had already read without knowing it had. This is the first step of every cycle: it asks the repo for
`pipeline/channels_lane/MANIFEST.json` and takes what it finds.

Two rules, because a restore point is not a live file:

* code is canonical in the repo. A file listed as code is taken whenever the repo carries it and its sha256 matches
  the manifest, so the box can never drift into a lane nobody else can see.
* state is the other way round. A state file is taken ONLY when the local copy is missing. Pulling a day-old
  `channel_reads.json` over a live one would send the lane back to re-read pages it already read, and the lane would
  not know it had gone backwards - a restore must never be a regression.

A file whose bytes do not match the manifest sha256 is refused and the local copy is kept, with the reason printed:
a half-written push must not become the running code.

Usage: python3 sync_from_repo.py [--dry-run]
"""
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/pipeline/channels_lane/'
HERE = os.path.dirname(os.path.abspath(__file__))


def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'channels-lane-sync'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main(argv=None):
    dry = '--dry-run' in (argv if argv is not None else sys.argv[1:])
    try:
        raw = fetch(BASE + 'MANIFEST.json?cb=%d' % time.time_ns())
    except Exception as exc:  # noqa: BLE001 - absent is a state, not a crash
        print('channels_lane: not in the repo yet (%s) - running on the local copies' % exc)
        return 0
    try:
        man = json.loads(raw)
    except ValueError as exc:
        print('channels_lane: MANIFEST.json in the repo is not JSON (%s) - running on the local copies' % exc)
        return 0

    from_repo = kept_local = 0
    rejected = []
    for f in man.get('files') or []:
        path = f.get('path')
        if not path:
            continue
        dest = f.get('dest') or path
        full = dest if os.path.isabs(dest) else os.path.join(HERE, dest)
        kind = (f.get('kind') or 'code').lower()
        exists = os.path.exists(full)
        if kind == 'state' and exists:
            print('  %-40s local (state is only restored when missing)' % dest)
            kept_local += 1
            continue
        try:
            body = fetch(BASE + path + '?cb=%d' % time.time_ns())
        except urllib.error.HTTPError as exc:
            print('  %-40s local (%s %s)' % (dest, path, exc.code))
            kept_local += 1
            continue
        except Exception as exc:  # noqa: BLE001
            print('  %-40s local (%s)' % (dest, exc))
            kept_local += 1
            continue
        got = hashlib.sha256(body).hexdigest()
        want = f.get('sha256')
        if want and got != want:
            rejected.append(dest)
            print('  %-40s REPO COPY REJECTED: sha256 %s, manifest says %s - kept local'
                  % (dest, got[:12], want[:12]))
            continue
        if not dry:
            parent = os.path.dirname(full)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(full, 'wb') as out:
                out.write(body)
        from_repo += 1
        print('  %-40s repo%s' % (dest, ' (dry run)' if dry else ''))

    print('channels_lane sync: %d from repo, %d local, %d rejected%s'
          % (from_repo, kept_local, len(rejected), ' - DRY RUN' if dry else ''))
    if rejected:
        print('REFUSED: %d file(s) in the repo do not match the manifest; the local copies are what this cycle used'
              % len(rejected))
    return 0


if __name__ == '__main__':
    sys.exit(main())

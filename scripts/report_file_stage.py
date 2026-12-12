#!/usr/bin/env python3
"""Print the path, the bytes and the row count of a file at a named stage of a run.

A guard that reads a published file can be failing on a file this build did not write, and a row count alone does
not separate an old file from a second stage that rewrote it: 2026-12-12 run 436 built 396 shipping rows with no
duplicate key while test_stats_join_key read 398 rows with one. The path and the bytes are what tell the two apart,
so both are printed at the moment of the write and at the moment the guard opens the file.
"""
import hashlib
import json
import os
import sys


def main(argv):
    if len(argv) < 2:
        print('usage: report_file_stage.py STAGE PATH [--rows-key matches]')
        return 2
    stage, path = argv[0], argv[1]
    rows_key = 'matches'
    if '--rows-key' in argv:
        rows_key = argv[argv.index('--rows-key') + 1]
    if not os.path.exists(path):
        print('STAGE %s path=%s MISSING' % (stage, os.path.abspath(path)))
        return 1
    raw = open(path, 'rb').read()
    try:
        doc = json.loads(raw)
        rows = doc.get(rows_key) if isinstance(doc, dict) else None
        rows_n = len(rows) if isinstance(rows, (list, dict)) else 'n/a'
        keys = [str((r or {}).get('match_key') or '') for r in (rows or [])] if isinstance(rows, list) else []
        unique = len(set(k for k in keys if k)) if keys else 0
        updated = doc.get('updated_at') if isinstance(doc, dict) else None
    except Exception as exc:                                    # a file that will not parse is a stage worth seeing
        print('STAGE %s path=%s sha256=%s bytes=%d UNREADABLE %s'
              % (stage, os.path.abspath(path), hashlib.sha256(raw).hexdigest()[:16], len(raw), exc))
        return 1
    print('STAGE %s path=%s sha256=%s bytes=%d rows=%s unique_keys=%s updated_at=%s'
          % (stage, os.path.abspath(path), hashlib.sha256(raw).hexdigest()[:16], len(raw), rows_n, unique, updated))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

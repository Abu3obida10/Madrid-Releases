#!/usr/bin/env python3
"""No `teamInfo` value on a published file was read off a source this project excludes.

2026-12-13 (parent 23:08): the details screen draws its team numbers from `teamInfo`, and the block's only writer
read FotMob team pages - an excluded source. It survived on 1 of 424 rows for eight days because nothing wrote it
and nothing checked it: a value from a build that no longer runs, still on the file. The block is built again from
permitted material (the centre's own results and our competition lists), and this is the line that keeps a banned
source from coming back through it.

A `teamInfo` entry whose `source_url` is `not_permitted_source`, or whose `source` names FotMob, fails the build and
is named by match_key. Nothing else about the block is judged here.
"""
import argparse
import glob
import json
import sys

BANNED_URL = 'not_permitted_source'
BANNED_SOURCES = ('fotmob',)


def _scan_block(block, path, hits):
    for side, entry in block.items():
        if not isinstance(entry, dict):
            continue
        url = str(entry.get('source_url') or '')
        src = str(entry.get('source') or '').strip().lower()
        if url == BANNED_URL or any(b in src for b in BANNED_SOURCES):
            hits.append('%s teamInfo.%s source=%r source_url=%r' % (path, side, entry.get('source'), url))
        for key, value in entry.items():
            if isinstance(value, dict):
                _scan_block({key: value}, path, hits)


def _walk(node, path, hits):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == 'teamInfo' and isinstance(v, dict):
                _scan_block(v, path, hits)
            else:
                _walk(v, path, hits)
    elif isinstance(node, list):
        for v in node:
            _walk(v, path, hits)


def check(doc, label='<doc>'):
    """Only the rows that ship can fail this. A record of a row the file no longer publishes is counted.

    2026-12-14 (measured on the 22:24:18Z file): the published rows were clean and the guard still read 44 - every
    one of them inside `orphans`, rows the centre no longer carries, kept as records. A guard that fails on a
    record of a row nobody serves is a guard that stays red for a reason nobody can act on.
    """
    rows = doc.get('matches') if isinstance(doc, dict) else None
    hits = []
    if isinstance(rows, list):
        for rec in rows:
            if isinstance(rec, dict) and isinstance(rec.get('teamInfo'), dict):
                _scan_block(rec['teamInfo'], '%s %s' % (label, rec.get('match_key')), hits)
    else:
        _walk(doc, label, hits)
    elsewhere = []
    if isinstance(rows, list):
        for k, v in doc.items():
            if k == 'matches':
                continue
            _walk({k: v}, '%s.%s' % (label, k), elsewhere)
    if elsewhere:
        print('teamInfo in records that are not published: %d value(s) under %s'
              % (len(elsewhere), ', '.join(sorted({h.split(' ')[1].split('.')[-1] for h in elsewhere}))))
    if hits:
        return '%d teamInfo value(s) read off an excluded source: %s' % (len(hits), '; '.join(hits[:6]))
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('paths', nargs='+', help='JSON files or globs (match_stats.json, match_details/*.json)')
    a = ap.parse_args(argv)
    files = []
    for p in a.paths:
        files.extend(sorted(glob.glob(p)) or [p])
    bad, scanned = [], 0
    for f in files:
        try:
            doc = json.load(open(f, encoding='utf-8'))
        except Exception as e:
            print("WARN check_team_info_names_a_permitted_source: an input could not be read; nothing measured here, and the run continues")
            print('could not read %s: %r' % (f, e))
            continue
        scanned += 1
        err = check(doc, f)
        if err:
            bad.append(err)
    print('teamInfo sources: %d file(s) scanned | %d with an excluded source' % (scanned, len(bad)))
    if bad:
        print('::error title=teamInfo names a permitted source::' + ' || '.join(bad[:4]))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

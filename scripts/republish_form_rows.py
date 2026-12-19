#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Republish the last-five form rows from the team blocks already on disk.

The published form rows were built by the side test that compared a Latin opponent
name against the fixture's Arabic team name, so a team's home games went out with the team itself as the
opponent and the venue `away`. `form_block()` is fixed; the published rows are not. Measured on the tree as it
stands: 3002 rows in 647 fixtures differ from what `form_block()` produces from the same `team_blocks/<id>.json`
the row cites - 2611 of them the wrong opponent and venue on the same `source_url`, 391 a match the team block
no longer lists.

`build_match_details_feed.py --write` does not republish these: it carries forward the form of a fixture it does
not rebuild this cycle, so a full write was measured to leave all 3002 rows exactly as they were. This pass is
the republish on its own: form is derived from the team block, never read from a source, so it is recomputed
here for every fixture and nothing else in the document is touched.

Usage: republish_form_rows.py [--write] [--quiet]
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import build_match_details_feed as B  # noqa: E402

ROOT = os.path.dirname(HERE)
DETAILS = os.path.join(ROOT, 'match_details')
FIELDS = ('date', 'result', 'score', 'opponent', 'venue', 'competition', 'source_url')


def team_block_id(url):
    m = re.search(r'/teams/(\d+)/', url or '')
    return m.group(1) if m else None


def rebuilt_block(doc, side):
    """What form_block() makes of the team block this side's published rows cite, or None."""
    block = (doc.get('form') or {}).get(side)
    if not block:
        return None
    tid = team_block_id(block.get('source_url'))
    if not tid:
        return None
    path = os.path.join(ROOT, 'team_blocks', tid + '.json')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        tb = json.load(f)
    if not tb.get('form'):
        return None
    team_ar = doc.get(side + '_ar')
    return B.form_block(tb['form'], tb.get('source_url'), tb.get('read_at_utc'), team_ar,
                        tb.get('name_latin'))


def changed_rows(old, new):
    """Rows of `old` that `new` states differently, split into the wrong side and a match no longer listed."""
    by_url = {r.get('source_url'): r for r in (new or {}).get('last5') or []}
    rows = 0
    wrong_side = 0
    gone = 0
    for row in (old or {}).get('last5') or []:
        fresh = by_url.get(row.get('source_url'))
        if fresh is None:
            rows += 1
            gone += 1
            continue
        if any(row.get(k) != fresh.get(k) for k in FIELDS):
            rows += 1
            if row.get('opponent') != fresh.get('opponent') or row.get('venue') != fresh.get('venue'):
                wrong_side += 1
    return rows, wrong_side, gone


def main(argv):
    write = '--write' in argv
    quiet = '--quiet' in argv
    files_changed = 0
    rows_changed = 0
    wrong_side = 0
    gone = 0
    not_rebuilt = 0
    stamp = None
    for path in sorted(glob.glob(os.path.join(DETAILS, '*.json'))):
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        touched = False
        for side in ('home', 'away'):
            old = (doc.get('form') or {}).get(side)
            if not old:
                continue
            new = rebuilt_block(doc, side)
            if not new:
                not_rebuilt += 1
                continue
            rows, wrong, dropped = changed_rows(old, new)
            if not rows:
                continue
            rows_changed += rows
            wrong_side += wrong
            gone += dropped
            touched = True
            doc['form'][side] = new
        if not touched:
            continue
        files_changed += 1
        if write:
            if stamp is None:
                import datetime as dt
                stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            if doc.get('value_changed_at'):
                doc['value_changed_at'] = stamp
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
    head = 'WRITTEN' if write else 'DRY RUN'
    print('%s: %d file(s) changed of %d | rows republished %d (the wrong opponent/venue %d, a match the '
          'team block no longer lists %d) | sides with no team block to rebuild from %d'
          % (head, files_changed, len(glob.glob(os.path.join(DETAILS, '*.json'))), rows_changed,
             wrong_side, gone, not_rebuilt))
    if not quiet and not write:
        print('dry run: nothing written')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

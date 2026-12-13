#!/usr/bin/env python3
"""Put the tree's four position groups on the ESPN shards that carry ESPN's own abbreviations.

Why this exists (owner 2026-12-13 11:20): an ESPN sheet names a position by where the player stands in his own
formation - 'CD-L', 'AM-R', 'CF-L' - and every reader here groups by the four words GK/DF/MF/FW. The lane wrote the
abbreviation straight into `position`, so a team whose recent sheets are ESPN's had no group for any starter, the
predicted-XI pool could not field a legal shape, and the sides got no formation label. Measured on the published
tree at 2026-12-13T11:21Z with the HEAD code: 157 of 731 sides carried a label, where the file published twelve
hours earlier carried 720 of 721 - the ESPN lane had replaced 261 sheets that had positions with sheets that did not.

What it does: for every shard whose `lineup_source` is "espn", replaces `position` with the group the abbreviation
belongs to and keeps the source's own word on the row as `position_source_value`. A row whose position is already a
group is left alone, so the script is idempotent and a second run writes nothing.

What it will not do: touch a shard from another source, invent a group for an abbreviation it does not know (the
value stays as it is and the row is counted), or change anything else on the row.

Usage: normalise_espn_positions.py [--write] [--lineups DIR]
prints: espn shards=N changed=N rows=N unknown=N
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)
from write_espn_lineups import position_group  # noqa: E402  one map, in the writer that produces these rows

GROUPS = ('GK', 'DF', 'MF', 'FW')


def fix(doc):
    """(changed, rows, unknown) for one shard."""
    changed = rows = unknown = 0
    for side in ('home', 'away'):
        for p in (doc.get(side) or {}).get('starters') or []:
            value = p.get('position')
            if value in GROUPS:
                continue
            group = position_group(value)
            if not group:
                unknown += 1
                continue
            p['position_source_value'] = value
            p['position'] = group
            changed += 1
            rows += 1
        for p in (doc.get(side) or {}).get('bench') or []:
            value = p.get('position')
            if value in GROUPS:
                continue
            group = position_group(value)
            if not group:
                unknown += 1
                continue
            p['position_source_value'] = value
            p['position'] = group
            changed += 1
    return changed, rows, unknown


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--lineups', default=os.path.join(ROOT, 'lineups'))
    args = ap.parse_args(argv)
    shards = changed = rows = unknown = 0
    for fn in sorted(os.listdir(args.lineups)):
        if not fn.endswith('.json'):
            continue
        path = os.path.join(args.lineups, fn)
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        if doc.get('lineup_source') != 'espn':
            continue
        shards += 1
        n, r, u = fix(doc)
        rows += r
        unknown += u
        if not n:
            continue
        changed += 1
        if args.write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write('\n')
    print('%s: espn shards=%d changed=%d players=%d unknown=%d'
          % ('wrote' if args.write else 'would write', shards, changed, rows, unknown))
    return 0


if __name__ == '__main__':
    sys.exit(main())

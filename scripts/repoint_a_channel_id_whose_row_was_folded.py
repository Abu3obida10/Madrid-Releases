#!/usr/bin/env python3
"""Repoint every reference to a channel id whose row was folded into another channel.

Owner 2026-12-14 (main): `beinsportsenglish2` was a second row for the same channel as `beinsports2en`. The row went
(`scripts/fold_a_second_spelling_into_its_channel.py`), and a reference to a row that no longer exists is worse than
the duplicate: `test_channel_id_registry` refused three match rows that still named it, and
`pipeline/kingofsat_channels.json` still carried it as its own entry - which is where the match side got the id.

The fold removes the row; this removes what pointed at it. One channel id, everywhere.

    python3 scripts/repoint_a_channel_id_whose_row_was_folded.py --from beinsportsenglish2 --to beinsports2en
    python3 scripts/repoint_a_channel_id_whose_row_was_folded.py --from X --to Y --go
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The files that name a channel id, in the order a reader meets them: the lane's own published file, the registry
# pipeline the lane builds from, and the live lane's cache.
TARGETS = ('match_channels.json', os.path.join('pipeline', 'kingofsat_channels.json'),
           os.path.join('pipeline', 'mc_live3.json'))


def repoint_doc(doc, old, new):
    """Rewrite `old` to `new` in every channel_id and in every pair, and drop a registry row that IS `old`."""
    changed = {'ids': 0, 'rows_dropped': 0}

    def walk(node):
        if isinstance(node, dict):
            if node.get('channel_id') == old:
                node['channel_id'] = new
                changed['ids'] += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for key in ('channels', 'matches', 'fixtures', 'rows'):
        rows = doc.get(key)
        if isinstance(rows, list):
            kept = []
            for r in rows:
                if isinstance(r, dict) and r.get('channel_id') == old and r.get('channel_ar'):
                    # a registry row that is only the folded channel under the old id: it goes, the surviving
                    # channel keeps its own row.
                    changed['rows_dropped'] += 1
                    continue
                kept.append(r)
            doc[key] = kept
    walk(doc)
    return doc, changed


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='old', required=True)
    ap.add_argument('--to', dest='new', required=True)
    ap.add_argument('--go', action='store_true')
    a = ap.parse_args(argv)
    total = 0
    for rel in TARGETS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            print('%s: not in this checkout' % rel)
            continue
        with io.open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        doc, changed = repoint_doc(doc, a.old, a.new)
        n = changed['ids'] + changed['rows_dropped']
        total += n
        print('%s: %d id(s) repointed, %d row(s) dropped' % (rel, changed['ids'], changed['rows_dropped']))
        if n and a.go:
            with io.open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
    if not a.go:
        print('dry run: %d change(s). Pass --go to write' % total)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

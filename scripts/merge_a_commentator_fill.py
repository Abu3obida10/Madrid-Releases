#!/usr/bin/env python3
"""Merge one commentator fill into pipeline/commentator_fill.json without losing an older read.

2026-12-13 (parent 22:44): "ملف أسماء معلقين جاهز للدمج ... ضمه في أول بناء للمركز". A fill arrives as its own
document (commentator-fill/2) carrying the rows the lane just read; the pipeline keeps one file, keyed by
match_key, and the centre reads that file. Merging by hand is how a name gets lost: the incoming document is a
window of the fixtures the lane visited, not the whole set.

The rule: a row the file does not carry is appended; a row it does carry takes the incoming read only when that
read is NEWER (`read_at`), and only its non-null fields. A null in the incoming row never erases a name the file
already has, because "the lane did not look at this field" and "the page printed nothing" are different facts.
"""
import argparse
import datetime
import json
import os


def _stamp(row):
    return str(row.get('read_at') or '')


def merge(current, incoming, merged_at=None):
    rows = list(current.get('rows') or [])
    index = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
    added, updated, kept = 0, 0, 0
    for new in incoming.get('rows') or []:
        if not isinstance(new, dict):
            continue
        key = new.get('match_key')
        if not key:
            continue
        old = index.get(key)
        if old is None:
            rows.append(dict(new))
            index[key] = rows[-1]
            added += 1
            continue
        if _stamp(new) <= _stamp(old):
            kept += 1
            continue
        merged = dict(old)
        for field, value in new.items():
            if value is not None:
                merged[field] = value
        old.clear()
        old.update(merged)
        updated += 1
    doc = dict(current)
    doc['rows'] = rows
    summary = dict(current.get('summary') or {})
    summary['rows'] = len(rows)
    summary['named'] = sum(1 for r in rows if isinstance(r, dict) and r.get('commentator_ar'))
    doc['summary'] = summary
    doc['merged_at_utc'] = merged_at or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc.setdefault('merged_fills', [])
    doc['merged_fills'] = list(doc['merged_fills']) + [{
        'generated_at': incoming.get('generated_at'),
        'rows': len(incoming.get('rows') or []),
        'added': added, 'updated': updated, 'kept': kept,
        'merged_at_utc': doc['merged_at_utc'],
    }]
    return doc, {'added': added, 'updated': updated, 'kept': kept, 'rows': len(rows),
                 'named': summary['named']}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--fill', required=True, help='the incoming commentator-fill/2 document')
    ap.add_argument('--into', default=os.path.join('pipeline', 'commentator_fill.json'))
    ap.add_argument('--merged-at', default=None)
    a = ap.parse_args(argv)
    current = json.load(open(a.into, encoding='utf-8'))
    incoming = json.load(open(a.fill, encoding='utf-8'))
    doc, counts = merge(current, incoming, a.merged_at)
    with open(a.into, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('merged %s into %s: added %d updated %d kept %d | rows %d named %d'
          % (a.fill, a.into, counts['added'], counts['updated'], counts['kept'],
             counts['rows'], counts['named']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

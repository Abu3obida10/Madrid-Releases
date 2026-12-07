#!/usr/bin/env python3
"""Flag the detail docs whose stats block was read from another match's page.

Owner 2026-12-08 (parent): "Flag every affected detail doc so a consumer cannot mistake it for verified. A
stats block that is known wrong must not carry verified."

The defect: the fixture's fotmob match id was wrong upstream (match_stats.json), so both the FotMob and the
YSscores read used the same wrong id - ysscores and fotmob share their match id space, which is why two sources
"agreeing" proved nothing here. A row that says verified is then two reads of one wrong page.

This script does not touch match_stats.json. It writes, on the affected detail doc:
  stats.flagged  = the evidence: the id, the page title it resolves to, the fixture it should have been
  row state      = verified -> id_mismatch, so no consumer prints it as verified
and marks the index row so a client can see it without opening the file.

usage: flag_stats_ids.py [--write] [--file EVIDENCE.json]
Evidence file: {"matches": {"<match_key>": {"cited_id": "...", "page_title": "...", "why": "...", "source": "..."}}}
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'match_details', 'index.json')
DEFAULT = os.path.join(ROOT, 'data', 'stats_id_flags.json')


def load(p, default=None):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--file', default=DEFAULT)
    a = ap.parse_args(argv)
    ev = (load(a.file) or {}).get('matches') or {}
    index = load(INDEX) or {}
    rows = index.get('matches') or {}
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    done, changed_rows = [], 0
    for mk, e in ev.items():
        row = rows.get(mk) or {}
        rel = row.get('file')
        if not rel:
            print('no index row for %s' % mk)
            continue
        path = os.path.join(ROOT, rel)
        doc = load(path)
        if not doc:
            print('missing doc %s' % rel)
            continue
        stats = doc.get('stats') or {}
        rowsx = stats.get('rows') or []
        n = 0
        for r in rowsx:
            if r.get('state') == 'verified':
                r['state'] = 'id_mismatch'
                n += 1
        stats['flagged'] = {'reason': e.get('why') or 'the cited match id resolves to a different match',
                            'cited_id': e.get('cited_id'),
                            'page_title': e.get('page_title'),
                            'evidence': e.get('source'),
                            'checked_at_utc': stamp,
                            'effect': 'rows that said verified now say id_mismatch; nothing here is a '
                                      'second source for these numbers'}
        doc['stats'] = stats
        if 'stats_flagged' in doc:
            doc.pop('stats_flagged')
        changed_rows += n
        row['stats_flagged'] = {'cited_id': e.get('cited_id'), 'page_title': e.get('page_title'),
                                'rows_downgraded': n}
        done.append((mk, n))
        if a.write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
    if a.write:
        with open(INDEX, 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
    print(json.dumps({'docs': len(done), 'rows_downgraded': changed_rows, 'detail': done},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())

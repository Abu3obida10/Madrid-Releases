#!/usr/bin/env python3
"""Rewrite every published record of a refused reference so it no longer carries the reference.

Owner 2026-12-13 (parent): "a field that holds the full url and calls itself a record is still a full url in a
published file". Two shapes exist on the tree and both are rewritten here:

  * `value_source_banned_was`: a string holding the url the scrub replaced ->
    {was: <path with the host cut off>, host_removed: true, reason: "banned_domain", at: <utc>}
  * `<field>_dropped.value`: the value a drop record kept -> the same shape, and the host is cut off.

Runs once over the published files; the writers are fixed in the same commit so nothing new arrives in the old shape.
Prints how many files and how many records it rewrote, and refuses to leave one behind: after the rewrite it walks
the same files again and fails if a forbidden host still appears anywhere.

    python3 scripts/redact_banned_records.py --write
    python3 scripts/redact_banned_records.py          # report only
"""
import argparse
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_guard  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ('value_source_banned_was',)


def _ref(url):
    text = str(url or '')
    if '://' not in text:
        return ''
    rest = text.split('://', 1)[1]
    return ('/' + rest.split('/', 1)[1]) if '/' in rest else ''


def _shape(value):
    return {'was': _ref(value), 'host_removed': True, 'reason': 'banned_domain',
            'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}


def rewrite(node, hits):
    """Rewrite the record shapes in place. Returns True when the document changed."""
    changed = False
    if isinstance(node, dict):
        for field in FIELDS:
            v = node.get(field)
            if isinstance(v, str) and publish_guard.is_banned_source(v):
                node[field] = _shape(v)
                hits['records'] += 1
                changed = True
        for k, v in list(node.items()):
            if k.endswith('_dropped') and isinstance(v, dict):
                inner = v.get('value')
                if isinstance(inner, str) and publish_guard.is_banned_source(inner):
                    v.pop('value', None)
                    v['dropped'] = True
                    v['reason'] = 'banned_domain'
                    v['ref'] = _ref(inner)
                    v['at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                    v.pop('host', None)
                    hits['dropped'] += 1
                    changed = True
            if rewrite(v, hits):
                changed = True
    elif isinstance(node, list):
        for v in node:
            if rewrite(v, hits):
                changed = True
    return changed


def files():
    out = sorted(glob.glob(os.path.join(ROOT, '*.json')))
    out += sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json')))
    return [p for p in out if os.path.basename(p) not in ('package-lock.json',)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    hits = {'records': 0, 'dropped': 0}
    touched = 0
    looked = 0
    for p in files():
        try:
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        looked += 1
        if not rewrite(doc, hits):
            continue
        touched += 1
        if args.write:
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write('\n')
    print('redact: %d file(s) looked at, %d rewritten, %d value_source_banned_was record(s), '
          '%d *_dropped.value record(s)' % (looked, touched, hits['records'], hits['dropped']))
    left = 0
    for p in files():
        try:
            with open(p, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        for hit in publish_guard.find_banned_sources(doc):
            left += 1
            if left <= 5:
                print('  still there: %s -> %s (%s)' % (os.path.relpath(p, ROOT), hit.get('path'), hit.get('host')))
    print('banned references left in the published files: %d' % left)
    return 1 if (args.write and left) else 0


if __name__ == '__main__':
    sys.exit(main())

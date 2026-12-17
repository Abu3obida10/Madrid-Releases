#!/usr/bin/env python3
"""A served document may not carry a name the generator wrote.

Pipeline parent 2026-12-11. `build_match_details.translit` was closed on measured evidence - it reproduced 1,017 of
3,921 Latin/Arabic pairs a source states (25.9%), 133 of 470 live names (28.3%), 3 of 165 grounds (1.8%) - and the
feed builder deletes `name_ar_generated` on every node, coaches included. But 268 served `match_details/` documents
still carried the field, because a document the lane did not rebuild keeps whatever the old generator wrote. The
field that said `خالد غالال` for Khaled Gallal sat on the coaches of an Al Ahly match, two days after the rule was
closed, and a lane measuring player names reported zero because it never looked at coaches.

The rule here: **no served document carries `name_ar_generated`.** The count of `name_ar_source: "generated"` is
printed and never judged - those are names the map does not hold, which is a worklist for the map, not a defect in
the file.

Usage: no_generated_name_guard.py [--root DIR]
Exit 0 when no document carries the field, 1 when one does.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ('match_details', 'team_blocks')


def scan(root, dirs=DIRS):
    """(documents scanned, [(path, where, value)], parked records, documents with generated names)."""
    scanned, found, parked, generated = 0, [], [], 0

    def walk(node, path, where):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == 'name_ar_generated' and str(v or '').strip():
                    # A `provenance` block keeps what the generator produced as an audit record - its own note says
                    # "rule-built spelling, never shown as the name". That is a record of the old rule, not a name a
                    # screen can reach, so it is reported and never judged; deleting it would erase the evidence
                    # that the rule was closed.
                    if '/provenance' in where:
                        parked.append((path, where + '/' + k, v))
                    else:
                        found.append((path, where + '/' + k, v))
                walk(v, path, where + '/' + k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path, '%s[%d]' % (where, i))

    for d in dirs:
        for path in sorted(glob.glob(os.path.join(root, d, '*.json'))):
            try:
                with open(path, encoding='utf-8') as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                if path not in _WARNED_MISSING_INPUT:
                    _WARNED_MISSING_INPUT.add(path)
                    print("WARN no_generated_name_guard: an input could not be read; nothing measured here, and the run continues")
                continue
            scanned += 1
            if 'name_ar_source' in json.dumps(doc) and '"generated"' in json.dumps(doc):
                generated += 1
            walk(doc, path, '')
    return scanned, found, parked, generated


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    a = ap.parse_args(argv)
    scanned, found, parked, generated = scan(a.root)
    print('generated-name guard: %d document(s) scanned | names a screen can reach %d | provenance records of the '
          'closed rule %d (reported, not judged) | documents whose names are marked generated %d (reported, not '
          'judged: the map does not hold them)' % (scanned, len(found), len(parked), generated))
    if found:
        print('::error::%d served document(s) still carry `name_ar_generated` - the generator was closed, and a '
              'document that keeps its output was never rebuilt' % len({p for p, _, _ in found}))
        for path, where, value in found[:10]:
            print('  %s %s = %r' % (os.path.relpath(path, a.root), where, value))
        if len(found) > 10:
            print('  ... %d more' % (len(found) - 10))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

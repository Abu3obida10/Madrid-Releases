#!/usr/bin/env python3
"""Check the events cycle that just published, not the size of the carried file."""
import json
import sys


def check(doc):
    counts = doc.get('counts') or {}
    names = ('candidates', 'built_this_run', 'skipped_budget')
    if any(type(counts.get(k)) is not int or counts[k] < 0 for k in names):
        return 'missing or invalid cycle counters'
    candidates, built, budget = (counts[k] for k in names)
    if built + budget > candidates or doc.get('built') != built or len(doc.get('read_this_run') or []) != built:
        return 'cycle counters disagree with the rows this run read'
    if not built:
        return 'no event row built (candidates=%d skipped_budget=%d)' % (candidates, budget)
    return None


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as fh:
        error = check(json.load(fh))
    if error:
        print('::error title=match events cycle::' + error)
    sys.exit(1 if error else 0)

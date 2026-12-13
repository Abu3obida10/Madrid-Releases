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
        # 2026-12-13 (parent): "built nothing" was one verdict for two different cycles. A run whose candidates
        # were all still inside their validity window did no work because there was none to do, and failing it
        # made a quiet lane red; a run that had rows DUE and published none is the hole this guard exists for.
        # Measured on run 49132885583: candidates=45 built=0 skipped=11 skipped_budget=0 fresh=34 due_by_age=7,
        # and the eleven reasons were published nowhere, so the red line could only say "0 built".
        # `due_by_age` is the builder's own count of rows whose last read was missing or past the window. It is
        # required: a file from a builder that did not publish it keeps the old strict verdict, because absence of
        # the counter is not evidence that nothing was due.
        due = counts.get('due_by_age')
        if due == 0:
            return None
        reasons = counts.get('skipped_reasons') or {}
        top = sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        hist = ', '.join('%s=%d' % (k[:70], v) for k, v in top) if top else 'no reason published'
        if due is None:
            return 'no event row built (candidates=%d skipped_budget=%d, due_by_age not published): %s' % (
                candidates, budget, hist)
        return 'no event row built while %d row(s) were due (candidates=%d skipped_budget=%d): %s' % (
            due, candidates, budget, hist)
    return None


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as fh:
        error = check(json.load(fh))
    if error:
        print('::error title=match events cycle::' + error)
    sys.exit(1 if error else 0)

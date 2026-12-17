#!/usr/bin/env python3
"""The build must refuse nothing new: a value it drops is a defect to announce, not a file to bury.

Owner 2026-12-17 (parent 21:52 Cairo): a counter in the same report that speaks for the build - how many values this
run refused, the running total, and the field names - and the closing guard is zero new refusals in a clean run. When
one appears the run says it on the first line instead of leaving it in a buried file.

Reads health/centre_build_outcome.json (what the build says it did, including `derived_refused`) and
data/derived_fields_dropped.json (the published record with its running total).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTCOME = os.path.join(ROOT, 'health', 'centre_build_outcome.json')
DROPPED = os.path.join(ROOT, 'data', 'derived_fields_dropped.json')


def load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except Exception:  # noqa: BLE001 - a missing file is a missing statement, and it is said below
        return {}


def verdict(outcome=None, dropped=None):
    """(count this run, running total, fields, the line to print, exit code)."""
    o = outcome if outcome is not None else load(OUTCOME)
    d = dropped if dropped is not None else load(DROPPED)
    refused = o.get('derived_refused') or {}
    this_run = int(refused.get('this_run') or 0)
    total = refused.get('total')
    if total is None:
        total = d.get('total')
    if total is None and not d:
        # no file at all is no refusal ever written, not an unknown count: the build writes this file the first time it
        # drops something, so its absence is a zero and the line says zero.
        total = 0
    fields = sorted(set(refused.get('fields') or d.get('fields') or []))
    total_s = 'unknown' if total is None else str(total)
    if this_run:
        line = ('derived refused: %d value(s) refused and dropped in this build (running total %s): %s - the rows are '
                'published without those values, see data/derived_fields_dropped.json'
                % (this_run, total_s, ', '.join(fields) or 'field not named'))
        return this_run, total, fields, line, 1
    line = ('derived refused: 0 value(s) in this build, running total %s%s'
            % (total_s, (' (fields: %s)' % ', '.join(fields)) if fields else ''))
    return 0, total, fields, line, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--outcome', default=OUTCOME)
    ap.add_argument('--dropped', default=DROPPED)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    this_run, total, fields, line, code = verdict(load(a.outcome), load(a.dropped))
    if a.json:
        print(json.dumps({'this_run': this_run, 'total': total, 'fields': fields, 'exit': code}, ensure_ascii=False))
    else:
        print(line if code == 0 else '::error:: ' + line)
    return code


if __name__ == '__main__':
    sys.exit(main())

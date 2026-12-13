#!/usr/bin/env python3
"""Write down how the ysscores day listing ended, so a refused layer is a number in a file.

Owner 2026-12-09 (parent 11:35): the day-listing step ended with `else echo "::warning::..."`. From 06:00Z the
reader refused the whole layer on every run (30 pages, none printing a zone), the runs stayed green, and
pipeline/ys_day_layer.json stood still at 05:53:02Z until a guard counted the hours. Nothing in a file said
"fired and refused". This writes data/day_listing_last_run.json with the exit code, the last lines of the log and
the source_read_at the layer carries after the run, next to the same clock the resolver record uses.

Always exits 0: it records a failure, it is not one.
"""
import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'data', 'day_listing_last_run.json')
LAYER = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
TAIL_LINES = 8


def _tail(path, lines=TAIL_LINES):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            got = [ln.rstrip() for ln in fh if ln.strip()]
    except OSError:
        return []
    return [ln[:400] for ln in got[-lines:]]


def _layer_state():
    try:
        with open(LAYER, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None, None
    return doc.get('source_read_at'), len(doc.get('rows') or doc.get('matches') or doc.get('fixtures') or [])


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--exit-code', type=int, required=True)
    ap.add_argument('--log', default='/tmp/day_listing.log')
    ap.add_argument('--now', default=None)
    args = ap.parse_args(argv)
    now = args.now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    read_at, rows = _layer_state()
    doc = {
        'schema': 'day-listing-last-run/1',
        'ran_at': now,
        'last_run_at': now,
        'exit_code': args.exit_code,
        'ok': args.exit_code == 0,
        'layer_source_read_at': read_at,
        'layer_rows': rows,
        'log_tail': _tail(args.log),
        'note': ('exit_code is ys_day_fixtures.py own exit, kept even though the lane continues; non-zero with an '
                 'unchanged layer_source_read_at is a reader that fired and refused its layer'),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    # the lane reads this record at the end of the same run; a half file there reads as "the listing never ran"
    from write_json_atomic import write_json
    write_json(OUT, doc)
    print('day_listing_last_run: exit_code %d, layer_source_read_at %s, layer_rows %s' % (args.exit_code, read_at, rows))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

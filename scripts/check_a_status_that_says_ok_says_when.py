#!/usr/bin/env python3
"""Refuse a status file that says `ok: true` without saying when it last succeeded.

Owner 2026-12-18 (parent 11:25 Cairo). A record that says "published" and carries no time tells a reader it is fine
and gives them nothing to check it against - the reassuring shape of the counters this week, which measured the write
and called it the content. `ok: false` needs no time: it already says something is wrong.
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, 'health', 'match_scorers_status.json')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--status', default=DEFAULT)
    a = ap.parse_args(argv)
    try:
        body = json.load(open(a.status, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::status: %s cannot be read (%s) - not measured this run' % (a.status, e))
        return 3
    if body.get('ok') is True and not body.get('last_success_utc'):
        print('::error::status: %s says ok:true and carries no last_success_utc - it reassures without saying when'
              % a.status)
        return 1
    print('status: ok=%s last_success_utc=%s' % (body.get('ok'), body.get('last_success_utc') or 'absent'))
    return 0


if __name__ == '__main__':
    sys.exit(main())

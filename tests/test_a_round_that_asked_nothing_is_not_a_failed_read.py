#!/usr/bin/env python3
"""A round that requested no page and a round that requested pages and read none are two different facts.

Measured 2026-12-18 on match-channels-file #473: `ys fetch round 2026-12-18T20:54:06Z: pages=0 ok=0 refused=0 -
rows_added=0 first_error=None` - nothing was due, the round selected no page, and the freshness marker was refused
as if the source had failed. The lane then called the whole run "refused on its content", which it was not.
Run: python3 tests/test_a_round_that_asked_nothing_is_not_a_failed_read.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_feed_freshness as S  # noqa: E402


def check(round_doc):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
        json.dump({'schema': 1, 'rounds': [round_doc]}, fh)
        path = fh.name
    try:
        return S.fetch_round_ok(path)
    finally:
        os.unlink(path)


def main():
    fails = []
    ok, why = check({'at': '2026-12-18T20:54:06Z', 'pages': 0, 'pages_requested': 0,
                     'pages_ok': 0, 'pages_refused': 0, 'first_error': None})
    if not ok:
        fails.append('a round that requested no page was refused: %r' % (why,))
    if 'nothing was due' not in why:
        fails.append('the reason does not say nothing was due: %r' % (why,))

    ok2, why2 = check({'at': 'x', 'pages': 0, 'pages_requested': 3, 'pages_ok': 0, 'pages_refused': 3,
                       'first_error': None})
    if ok2:
        fails.append('a round that requested 3 pages and read none was accepted')
    if 'requested 3' not in why2:
        fails.append('the reason does not name how many were requested: %r' % (why2,))

    ok3, why3 = check({'at': 'x', 'pages': 2, 'pages_requested': 2, 'pages_ok': 2, 'pages_refused': 0,
                       'first_error': None})
    if not ok3:
        fails.append('a round that read its pages was refused: %r' % (why3,))

    ok4, why4 = check({'at': 'x', 'pages': 0, 'first_error': 'HTTP 403'})
    if ok4:
        fails.append('a round that errored was accepted')

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK requested-nothing, requested-and-read-none, read, and errored are four different answers')
    return 0


if __name__ == '__main__':
    sys.exit(main())

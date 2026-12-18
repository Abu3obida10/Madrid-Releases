#!/usr/bin/env python3
"""The pending shelf is counted, and a dead patch is named instead of stopping a lane.

2026-12-18: refresh-news-ticker failed three runs in a row at "Unit tests" because one patch in worker/pending/ no
longer applied to the payload. The news file was fine; a shelf item stopped the lane and nothing said so.
Run: python3 tests/test_a_pending_patch_that_does_not_apply_is_named.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import pending_worker as pw  # noqa: E402


def main():
    pending = pw.patches()
    parked_dir = os.path.join(ROOT, 'worker', 'parked')
    parked = sorted(f for f in os.listdir(parked_dir) if f.endswith('.patch')) if os.path.isdir(parked_dir) else []
    fails = []
    try:
        pw.payload()
    except AssertionError as e:
        fails.append('applying the pending shelf raised instead of naming the patch: %s' % str(e)[:160])
    if pw.STALE:
        # named, not fatal - the lane keeps its own verdict
        print('stale_patch: %s' % ', '.join(pw.STALE))
    print('pending %d · parked %d · stale %d' % (len(pending), len(parked), len(pw.STALE)))
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK every pending patch either applies or is named; a dead one does not stop the suite')
    return 0


if __name__ == '__main__':
    sys.exit(main())

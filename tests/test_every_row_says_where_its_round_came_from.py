#!/usr/bin/env python3
"""No row leaves the centre with a round cell and no word for where it came from.

Measured 2026-12-18T20:39:12Z on the served centre (911 rows): round_ar empty on 503, round_source present on 911
and null on all 503 empty rows and on 221 of the 408 filled ones. A present-but-null field reads as a measurement;
the owner's rule is that the state is written, not left silent.
Run: python3 tests/test_every_row_says_where_its_round_came_from.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b  # noqa: E402


def main():
    fails = []
    cases = [
        ({'round_ar': 'الجولة 14', 'round_source': 'live'}, 'live'),
        ({'round_ar': 'الجولة 14', 'round_ar_provenance': {'source': 'ys_match_page'}}, 'ys_match_page'),
        ({'round_ar': 'الجولة 14'}, 'unrecorded'),
        ({'round_ar': None, 'round_ar_absent': b.ROUND_ABSENT_REMOVED}, 'removed_unwitnessed'),
        ({'round_ar': None, 'round_ar_absent': b.LATIN_ONLY}, 'latin_only'),
        ({'round_ar': None, 'round_ar_absent': b.ROUND_PAGE_HAS_NONE}, 'no_data_at_source'),
        ({'round_ar': None, 'ys_match_id': '12345'}, 'not_read'),
        # the ids usually live in the match key, not in their own fields: 489 rows were written
        # `no_source_id` on 2026-12-18 23:09 while every one of them carried ys:<id>|ys:<id> in its key
        ({'round_ar': None, 'match_key': '2026-12-05|15:00|ys:8493|ys:10262'}, 'not_read'),
        ({'round_ar': None}, 'no_source_id'),
    ]
    for rec, want in cases:
        got = b.settle_round_source(dict(rec))
        if got != want:
            fails.append('%r -> %r, wanted %r' % (rec, got, want))
        if not rec.get('round_source') and rec is not None:
            pass
    # every value the function can write is either a source or one of the written states
    allowed_empty = set(b.ROUND_SOURCE_EMPTY) | {'unrecorded'}
    rec = {'round_ar': None, 'round_ar_absent': 'something_new'}
    got = b.settle_round_source(dict(rec))
    if got not in allowed_empty:
        fails.append('an unknown absence state wrote %r, which is not in the vocabulary' % (got,))
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK every row carries a round_source: a real source, or one of the written states')
    return 0


if __name__ == '__main__':
    sys.exit(main())

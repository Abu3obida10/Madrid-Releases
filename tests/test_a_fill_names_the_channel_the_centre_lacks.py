#!/usr/bin/env python3
"""A fill that names the carrier fills an empty channel line, and never replaces a written one.

Measured 2026-12-18: 2026-12-20|16:00|ys:101745|ys:102049 carried primary.channel_ar «بي إن سبورت 2» in
pipeline/commentator_fill.json while match_channels.json carried channel_ar null, so the channel the page printed
was lost between two files.
Run: python3 tests/test_a_fill_names_the_channel_the_centre_lacks.py
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as b  # noqa: E402

KEY = '2026-12-20|16:00|ys:101745|ys:102049'


def fill(rows):
    return {'schema': 'commentator-fill/2', 'generated_at': '2026-12-18T15:28:25Z', 'rows': rows}


def run(fill_doc, rows):
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as fh:
        json.dump(fill_doc, fh, ensure_ascii=False)
        path = fh.name
    try:
        b.apply_announced_commentators(rows, path)
    finally:
        os.unlink(path)
    return rows


def main():
    fails = []
    row = {'match_key': KEY, 'channel_ar': None, 'commentator_ar': None}
    run(fill([{'match_key': KEY, 'commentator_ar': 'عصام الشوالي', 'state': 'announced',
               'primary': {'channel_ar': 'بي إن سبورت 2'}}]), [row])
    if row.get('channel_ar') != 'بي إن سبورت 2':
        fails.append('the empty channel line was not filled: %r' % (row.get('channel_ar'),))
    if row.get('channel_source') != 'commentator_fill.json:primary':
        fails.append('the fill channel is not named as its source: %r' % (row.get('channel_source'),))
    if row.get('commentator_ar') != 'عصام الشوالي':
        fails.append('the commentator did not land beside it: %r' % (row.get('commentator_ar'),))

    kept = {'match_key': KEY, 'channel_ar': 'بي إن سبورت 3', 'commentator_ar': None}
    run(fill([{'match_key': KEY, 'commentator_ar': 'عصام الشوالي', 'state': 'announced',
               'primary': {'channel_ar': 'بي إن سبورت 2'}}]), [kept])
    if kept.get('channel_ar') != 'بي إن سبورت 3':
        fails.append('the fill overwrote a channel the lane wrote: %r' % (kept.get('channel_ar'),))
    if kept.get('channel_source'):
        fails.append('the fill stamped a source on a channel it did not write: %r' % (kept.get('channel_source'),))

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK the fill fills an empty channel line and leaves a written one alone')
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""A round written from the channels lane names the file it came from, in the same write.

Measured on the served centre 2026-12-18 (903 rows, 14:33:00Z): round_ar empty on 495 and round_source on 0 rows,
so a row with no round and a row whose round was dropped were indistinguishable and the owner's split - correctly
empty against a defect - could not be made.
Run: python3 tests/test_a_round_names_the_file_it_came_from.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_center_slim as slim  # noqa: E402


def main():
    fails = []
    if 'round_source' not in slim.CARD_FIELDS:
        fails.append('round_source is not in CARD_FIELDS: the card projection drops it')
    row = slim._row({'match_key': 'k', 'round_ar': 'الجولة 5', 'round_source': 'match_channels.json'})
    if row.get('round_source') != 'match_channels.json':
        fails.append('the slim row does not carry round_source: %r' % (row.get('round_source'),))
    blank = slim._row({'match_key': 'k', 'round_ar': None})
    if 'round_source' not in blank:
        fails.append('a row with no round carries no round_source key at all: absent and empty are the same then')
    if blank.get('round_source') is not None:
        fails.append('a row with no round invented a source: %r' % (blank.get('round_source'),))
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK the round carries the file it came from, and an empty round says so with a present null key')
    return 0


if __name__ == '__main__':
    sys.exit(main())

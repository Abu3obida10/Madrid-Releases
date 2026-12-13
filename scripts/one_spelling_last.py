#!/usr/bin/env python3
"""The last thing that happens to match_channels.json before it is committed: one spelling per channel.

Owner 2026-12-13 (parent): `channel_display.one_spelling()` was called in exactly one place, in the middle of the
build (`build_broadcasts.py`), and every step after it could put a second spelling back. The proof was in the two
files: the published match_channels.json carried 0 keys with two spellings and a file rebuilt in the lane carried 2
(`stctv` as `STC TV` and another spelling, `الكأس 3` / `الكاس3`) - the normaliser ran, and then a later merge undid
it. A normaliser in the middle of a build is a normaliser that gets undone.

So it runs here, last, in both lanes that write the file, and the test that guards it asks whether the last writer
passes through this step rather than what today's data happens to contain: the result depends on the data, the
order does not.

Usage: one_spelling_last.py [--write]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_display  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'match_channels.json')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--channels', default=OUT)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    with open(a.channels, encoding='utf-8') as fh:
        doc = json.load(fh)
    rows = doc.get('matches') or []
    stats = channel_display.one_spelling(rows)
    dup = [k for k, s in channel_display._spellings(rows).items() if len(s) > 1]
    print('one spelling: %d key(s) had more than one spelling, %d pair(s) rewritten, %d key(s) still carry two'
          % (stats.get('keys_with_more_than_one_spelling', 0), stats.get('pairs_rewritten', 0), len(dup)))
    if dup:
        print('::error::still two spellings for: %s' % ', '.join(sorted(dup)[:10]))
        return 1
    if a.write and stats.get('pairs_rewritten'):
        tmp = a.channels + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, a.channels)
        print('written', a.channels)
    return 0


if __name__ == '__main__':
    sys.exit(main())

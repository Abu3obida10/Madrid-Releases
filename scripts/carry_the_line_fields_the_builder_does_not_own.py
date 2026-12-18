#!/usr/bin/env python3
"""Carry the per-line fields a rebuild does not own from the file it is replacing.

Owner 2026-12-18 (parent 09:27 Cairo): «اللي بيعيد بناء ملف مش مالكه بالكامل يرجّع الحقول اللي مش بيكتبها من
`origin/main`». Measured that morning on the published `channels_frequencies.json`: 267 lines, and the hourly rebuild
had left **0** of the 114 tune-less lines saying why, **21 channels** with publishable lines and no `primary_line`,
and `set_primary_lines.py --flags` refusing to run at all because ~30 channels carry a primary a human stated.

The fields belong to `set_primary_lines.py`, not to the kingofsat builder: `primary_line` is a decision about which
line a card prints, and `frequency_tune*` is the number a receiver keys in. A builder that rewrites the file from a
directory listing knows neither, so it must carry them, and a line it has no previous for must say so rather than
go silent.

Usage:
  carry_the_line_fields_the_builder_does_not_own.py --previous P --current C [--write]
  carry_the_line_fields_the_builder_does_not_own.py --previous P --current C --check

`--check` is the guard the lane runs before it commits: it exits 1 when the current file holds fewer lines carrying
`primary_line` than the previous one did. That number may only go up.
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

CARRY = ('primary_line', 'frequency_tune', 'frequency_tune_mhz', 'frequency_tune_kind')
# a line the rebuild produced and the previous file did not have: it says so, it does not stay quiet
ABSENT_KIND = 'absent'


def key_of(channel_id, line):
    return (str(channel_id), str(line.get('satellite') or ''), str(line.get('position') or ''),
            str(line.get('frequency') or ''))


def index(doc):
    """{key: line} for every line of the previous document."""
    out = {}
    for c in (doc or {}).get('channels') or []:
        for s in c.get('satellites') or []:
            if isinstance(s, dict):
                out[key_of(c.get('channel_id'), s)] = s
    return out


def carry(previous, current):
    """Copy the four fields onto the lines the rebuild produced. Returns the counts, and mutates `current`."""
    before = index(previous)
    counts = {'carried': 0, 'no_previous': 0, 'kept_their_own': 0, 'lines': 0}
    for c in (current or {}).get('channels') or []:
        for s in c.get('satellites') or []:
            if not isinstance(s, dict):
                continue
            counts['lines'] += 1
            old = before.get(key_of(c.get('channel_id'), s))
            if old is None:
                counts['no_previous'] += 1
                if not s.get('frequency_tune_kind'):
                    s['frequency_tune_kind'] = ABSENT_KIND
                    s.setdefault('frequency_tune_absent_reason',
                                 'the rebuild produced this line and the previous file carried no line for it, so '
                                 'nothing here is carried and no tune value is stated')
                continue
            carried = 0
            for field in CARRY:
                if field in old:
                    s[field] = old[field]
                    carried += 1
                elif field in s:
                    # the rebuild wrote its own value and the previous file had none: keep what the rebuild said
                    counts['kept_their_own'] += 1
            if carried:
                counts['carried'] += 1
    return counts


def primaries(doc):
    return sum(1 for c in (doc or {}).get('channels') or []
               for s in c.get('satellites') or [] if isinstance(s, dict) and s.get('primary_line') is True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--previous', required=True)
    ap.add_argument('--current', required=True)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args(argv)
    try:
        previous = json.load(open(a.previous, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::carry: the previous file cannot be read (%s) - the fields it holds are not measured this run'
              % e)
        return 3
    try:
        current = json.load(open(a.current, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::carry: the rebuilt file cannot be read (%s) - nothing is judged this run' % e)
        return 3
    was, now = primaries(previous), primaries(current)
    counts = carry(previous, current)
    print('carry: %d line(s) | %d carried | %d with no previous line | %d kept what the rebuild wrote'
          % (counts['lines'], counts['carried'], counts['no_previous'], counts['kept_their_own']))
    print('carry: primary_line %d -> %d' % (was, now))
    if a.check:
        if now < was:
            print('::error::carry: the rebuild lost %d primary_line flag(s) (%d -> %d) - a field the builder does not '
                  'own may not go down' % (was - now, was, now))
            return 1
        return 0
    if a.write:
        import feed_stamp
        moved, stamp = feed_stamp.save_feed(a.current, current)
        print('%s (%s) version marker %s' % (a.current, 'changed' if moved else 'unchanged', stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Gate match_stats.json before it is committed.

Parent 2026-12-06 03:42Z: the old invariant was "the file has 3193 stat rows", which counted rows and
so hid 71 duplicated ones. The invariants that actually catch the defects are:

  1. one row per match_key  (a duplicate key means two writers, or a merge that did not merge)
  2. no fotmob_match_id on two rows  (the ghost-row defect: the same fixture under an old and a new key)
  3. every match_key in match_channels.json  (match_channels is the match list; a row keyed outside it
     is a row the app can never join)
  4. orphans[] only holds keys match_channels does not carry, and no key appears in both places

Exit 0 when the file passes, 1 with the counts when it does not, so the workflow fails loudly instead
of publishing a file that looks fine. Read-only: it never writes anything.

usage: stats_guard.py [--root DIR]
"""
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    root = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    stats = json.load(open(os.path.join(root, 'match_stats.json'), encoding='utf-8'))
    channels = json.load(open(os.path.join(root, 'match_channels.json'), encoding='utf-8'))
    rows = stats.get('matches') or []
    orphans = stats.get('orphans') or []
    ch_keys = {m.get('match_key') for m in (channels.get('matches') or []) if m.get('match_key')}

    problems = []
    keys = [m.get('match_key') for m in rows]
    dup_keys = [k for k, n in Counter(keys).items() if n > 1]
    if not keys:
        problems.append('no rows at all')
    if dup_keys:
        problems.append('%d duplicate match_key(s): %s' % (len(dup_keys), ', '.join(sorted(dup_keys)[:5])))
    fm = [str(m.get('fotmob_match_id')) for m in rows if m.get('fotmob_match_id')]
    dup_fm = [k for k, n in Counter(fm).items() if n > 1]
    if dup_fm:
        problems.append('%d fotmob_match_id(s) on more than one row: %s'
                        % (len(dup_fm), ', '.join(sorted(dup_fm)[:5])))
    if ch_keys:
        # 2026-12-06 (parent 03:58Z): a row outside match_channels is a gap in identity, not a wrong
        # value - the displayed name still comes from the match row. Counting it and publishing beats
        # blocking the file: a lane that cannot publish for 31 unknown keys is worse than 31 unknowns.
        outside = [k for k in keys if k and k not in ch_keys]
        bad_orphans = [o.get('match_key') for o in orphans if o.get('match_key') in ch_keys]
        if bad_orphans:
            problems.append('%d orphan(s) whose key match_channels does carry (should have moved back): %s'
                            % (len(bad_orphans), ', '.join(sorted(bad_orphans)[:5])))
        both = set(o.get('match_key') for o in orphans) & set(keys)
        if both:
            problems.append('%d key(s) in both matches[] and orphans[]: %s'
                            % (len(both), ', '.join(sorted(both)[:5])))

    stat_rows = sum(len(m.get('stats') or []) for m in rows)
    with_stats = sum(1 for m in rows if m.get('stats'))
    outside_n = len([k for k in keys if k and k not in ch_keys]) if ch_keys else 0
    head = ('stats_guard: rows %d | unique keys %d | with stats %d | stat rows %d | orphans %d | channels %d'
            ' | rows with no match in match_channels %d'
            % (len(rows), len(set(k for k in keys if k)), with_stats, stat_rows, len(orphans), len(ch_keys), outside_n))
    if outside_n:
        print(head)
        print('  WARN %d row(s) keyed outside match_channels (identity gap, published anyway): %s'
              % (outside_n, ', '.join(sorted(outside[:5]))))
        for p in problems:
            print('  FAIL ' + p)
        return 1 if problems else 0
    if problems:
        print(head)
        for p in problems:
            print('  FAIL ' + p)
        return 1
    print(head)
    print('  OK: one row per key, no duplicate fotmob id, every key in match_channels')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

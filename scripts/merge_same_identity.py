#!/usr/bin/env python3
"""One fixture = one row, even when the two rows carry different kick-offs.

Owner 2026-12-06 01:59Z: correcting a kick-off ADDED a row instead of moving the old one, so four fixtures were
published twice - once on the corrected time and once on the time the feed kept sending (Man Utd x Coventry
15:00/16:35, Al Jeel x Al Anwar 12:00/12:20, Al Orouba x Al Tai 12:00/12:20, Orlando Pirates 12-05/12-08). The
dedupe buckets by kick-off, so those two rows never met. Identity here is the canon cid pair, which does not move
when a time is corrected; the row carrying a recorded correction wins, then the richer row, then the later date.

A different DATE is a different fixture: the same two clubs meet twice, home and away. Only a move inside one day
is a correction. That rule is `same_fixture` below, and scripts/test_merge_same_identity.py holds it.
"""
import collections
import json
import sys

CH = '/downloads/match_channels.json'


def identity(m):
    c = (m.get('canon') or '').split('|')
    if len(c) == 3 and c[1] and c[2] and not c[1].startswith('n:') and not c[2].startswith('n:'):
        return tuple(sorted((c[1], c[2])))
    return None


def day(m):
    return (m.get('kickoff_utc') or m.get('date') or '')[:10]


def same_fixture(win, other):
    """Same canon pair AND same day. A missing or different day means two fixtures, not a corrected time."""
    d1, d2 = day(win), day(other)
    return bool(d1) and d1 == d2


def rank(m):
    return (1 if m.get('kickoff_source') else 0,
            len(m.get('pairs') or []) + len(m.get('broadcasts') or []),
            m.get('kickoff_utc') or '',
            m.get('date') or '')


def plan(rows):
    """Return (kept rows, merged count, log lines). Never mutates a row it keeps apart."""
    groups = collections.defaultdict(list)
    for i, m in enumerate(rows):
        ident = identity(m)
        if ident:
            groups[ident].append(i)
    drop = set()
    log = []
    for ident, idx in groups.items():
        if len(idx) < 2:
            continue
        idx.sort(key=lambda i: rank(rows[i]), reverse=True)
        win = rows[idx[0]]
        for j in idx[1:]:
            other = rows[j]
            if (other.get('kickoff_utc') or '') == (win.get('kickoff_utc') or ''):
                continue                      # same time: the kick-off dedupe already handled it
            if not same_fixture(win, other):
                log.append('  keep apart (different date, so a different fixture): %s vs %s'
                           % (win.get('match_key'), other.get('match_key')))
                continue
            win.setdefault('merged_duplicates', []).append(other)
            drop.add(j)
            log.append('  same identity, two times: kept %s (%s) | absorbed %s (%s)'
                       % (win.get('match_key'), win.get('kickoff_utc'),
                          other.get('match_key'), other.get('kickoff_utc')))
    kept = [m for i, m in enumerate(rows) if i not in drop]
    return kept, len(drop), log


def main(path=CH):
    doc = json.load(open(path, encoding='utf-8'))
    rows = doc.get('matches') or []
    kept, merged, log = plan(rows)
    for line in log:
        print(line)
    if not merged:
        print('merge_same_identity: no fixture carried two kick-offs')
        return 0
    doc['matches'] = kept
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('merge_same_identity: %d row(s) absorbed into their fixture' % merged)
    return 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))

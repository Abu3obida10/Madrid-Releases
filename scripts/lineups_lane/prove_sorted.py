#!/usr/bin/env python3
"""Prove the served eleven is in display order, band by band.

Owner 2026-12-09 (parent 00:19Z): "و`prove_sorted` يبقى في الريبو مش في /tmp، لأن حارس في /tmp مش محروس". This is
the same proof the lane ran from /tmp until now: it reads the published `expected_lineups.json` and a sample of the
per-match files under `lineups/`, and asks `lineup_order.display_order_defects()` about every side that carries an
eleven. The guard itself lives in `scripts/lineup_order.py`, next to the normaliser that produces the order, so a
reader of one is a reader of the other.

    python3 scripts/lineups_lane/prove_sorted.py [--repo .] [--sample 3]

Exit 0 when nothing is out of order, 1 when something is. A side is judged by its own bands - `rows` first, then the
formation, then the positions - never by comparing one player's position to another's across the eleven.
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import lineup_order  # noqa: E402


def sides_of(doc):
    """(key, side, body) for every side in a document, whichever of the three shapes it uses."""
    for r in doc.get('fixtures') or []:
        for s in ('home', 'away'):
            yield r.get('match_key'), s, r.get(s)
    for k, m in (doc.get('matches') or {}).items():
        for grp in ('lineup', 'predicted'):
            g = m.get(grp) or {}
            for s in ('home', 'away'):
                yield k, s, g.get(s)


def eleven_sides(doc):
    return [(k, s, b) for k, s, b in sides_of(doc) if len(((b or {}).get('starters') or [])) == 11]


def report(doc, label):
    bad = []
    for k, s, b in eleven_sides(doc):
        for why in lineup_order.display_order_defects(b):
            bad.append((k, s, why))
    n = len(eleven_sides(doc))
    print('%s: sides with an eleven %d | out of order %d' % (label, n, len(bad)))
    for x in bad[:5]:
        print('    ', x)
    return n, bad


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default=os.path.dirname(os.path.dirname(HERE)))
    ap.add_argument('--sample', type=int, default=3)
    a = ap.parse_args(argv)
    root = a.repo
    path = os.path.join(root, 'expected_lineups.json')
    total_bad = 0
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (IOError, OSError, ValueError) as e:
        print('cannot read the published expected_lineups.json: %s' % e)
        return 1
    n, bad = report(doc, 'PUBLISHED expected_lineups.json')
    total_bad += len(bad)
    files = sorted(glob.glob(os.path.join(root, 'lineups', '*.json')))
    sample = files[-a.sample:] if a.sample else []
    print('lineups/ sample (%d of %d files):' % (len(sample), len(files)))
    for p in sample:
        try:
            with open(p, encoding='utf-8') as fh:
                d = json.load(fh)
        except (IOError, OSError, ValueError) as e:
            print('  %-44s unreadable: %s' % (os.path.basename(p), e))
            continue
        n, bad = report(d, '  ' + os.path.basename(p))
        total_bad += len(bad)
    return 1 if total_bad else 0


if __name__ == '__main__':
    raise SystemExit(main())

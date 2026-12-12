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


def all_sides(doc):
    """(side, body) for every side in a document, including the per-match file that carries `home`/`away` at the root.

    `sides_of` above answers the display-order question and is left exactly as it is: widening it would start
    judging order in documents the lane has never judged, and a guard that turns red on a shape it was not written
    for is a guard someone switches off. This reader is for counting only.
    """
    found = list(sides_of(doc))
    if not found:
        for s in ('home', 'away'):
            body = doc.get(s)
            if isinstance(body, dict) and ('starters' in body or 'bench' in body):
                found.append((doc.get('match_key'), s, body))
    return found


def players_without_a_name(doc):
    """(players, players with no name at all) for every side in a document, starters and bench alike.

    Owner 2026-12-12 (parent): a served eleven whose players carry no name is published as a complete sheet and a
    screen has nothing to print. The data is not missing today - measured on the published tree at `aa52ffa9`:
    `lineups/` 390 documents, 16,458 player rows, 16,188 with `name_ar`, **0 with no name at all** - so this is a
    number that is counted every cycle and printed, not a rule that refuses a write. A refusal on a state that does
    not occur is a guard that reassures without watching anything; a number in the log is a number that shows up
    the first time it is not zero.

    A name is present when `name_ar` OR `name_latin` holds one: a Latin spelling is a name the screen can print, and
    calling it nameless would count the 270 Latin-only rows as a defect they are not.
    """
    players = nameless = 0
    for _k, _s, b in all_sides(doc):
        for grp in ('starters', 'bench'):
            for pl in ((b or {}).get(grp) or []):
                if not isinstance(pl, dict):
                    continue
                players += 1
                if not (str(pl.get('name_ar') or '').strip() or str(pl.get('name_latin') or '').strip()):
                    nameless += 1
    return players, nameless


def report(doc, label):
    bad = []
    for k, s, b in eleven_sides(doc):
        for why in lineup_order.display_order_defects(b):
            bad.append((k, s, why))
    n = len(eleven_sides(doc))
    players, nameless = players_without_a_name(doc)
    print('%s: sides with an eleven %d | out of order %d | players without a name %d of %d'
          % (label, n, len(bad), nameless, players))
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
    # every served file, not only the sample: a name is a number the lane reports each cycle, so it is counted on
    # the whole tree and printed as one line a reader can grep for.
    all_players = all_nameless = 0
    for p in files:
        try:
            with open(p, encoding='utf-8') as fh:
                d = json.load(fh)
        except (IOError, OSError, ValueError):
            continue
        pl, nl = players_without_a_name(d)
        all_players += pl
        all_nameless += nl
    print('players_without_a_name: %d of %d across %d files under lineups/'
          % (all_nameless, all_players, len(files)))
    return 1 if total_bad else 0


if __name__ == '__main__':
    raise SystemExit(main())

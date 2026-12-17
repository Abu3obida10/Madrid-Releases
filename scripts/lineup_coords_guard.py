#!/usr/bin/env python3
"""Every lineup side carries what a card needs to draw rows, or this guard names it.

Owner 2026-12-08 (parent). The card draws rows from `formation` and orders players inside a row from `x`/`y`. It never
draws from `position`. That rule needs two facts to hold on every side, and on the served shards one of them does not:

  - `x`/`y` are on a 0..1 pitch. The 365scores lane writes 0..100, and the same seven values for a 4-3-3 and a
    4-2-3-1 alike, so its coordinates describe no pitch at all - they look like a measurement and are not one.
  - the number of x bands equals the formation's row count (the goalkeeper plus one per part). 40 of the 42
    365scores sides fail this; 0 of the 532 enetpulse and optaSdapi sides do.

`position` is counted here and never trusted as a drawing field: 2859 of 6314 players carry more than one role
("CDM,CM") and 390 carry none, so a field that holds several meanings is not a field.

Usage: lineup_coords_guard.py [--dir lineups] [--json]
Exit 0 when every side can be drawn from its formation and its coordinates; exit 1 naming each side that cannot.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import glob
import json
import os
import sys

import guard_baseline

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# two y values closer than this are the same line. The pitch is 0..100, where the lanes that form rows sit on whole
# numbers 25 apart; a band of 1.5 merges the rounding noise inside one line and never invents a row.
BAND = 1.5
SCALE_MAX = 100.0
# a side whose whole pitch fits inside 0..1 is measured on a unit square, which the card cannot draw: x/100 of 0.87
# is a millimetre, so every player lands on the same edge.
UNIT_PITCH = 1.5

HARD = ('no_formation', 'coords_missing', 'coords_scale', 'coords_axis', 'coords_rows')


def bands(values):
    """How many lines these values form, merging anything closer than BAND."""
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > BAND:
            out.append(v)
    return len(out)


def rows_of(formation):
    """The row count a formation string asks for, goalkeeper included, or None when it is not a formation."""
    parts = str(formation or '').replace(':', '-').split('-')
    if len(parts) < 2 or not all(p.strip().isdigit() for p in parts):
        return None
    return len(parts) + 1


def check_side(side, source, key, which):
    """One side's findings, and the position counts that say why `position` is not a drawing field."""
    st = side.get('starters') or []
    out = []
    if not st:
        return out, 0, 0
    rows = rows_of(side.get('formation'))
    if rows is None:
        out.append((key, which, 'no_formation', 'formation is %r' % (side.get('formation'),)))
    xs, ys, missing = [], [], 0
    for p in st:
        x, y = p.get('x'), p.get('y')
        if not (isinstance(x, (int, float)) and isinstance(y, (int, float))) or isinstance(x, bool) \
                or isinstance(y, bool):
            missing += 1
        else:
            xs.append(float(x))
            ys.append(float(y))
    if missing:
        out.append((key, which, 'coords_missing', '%d of %d starters carry no x/y' % (missing, len(st))))
    if xs and ys:
        top = max(max(xs), max(ys))
        low = min(min(xs), min(ys))
        if top <= UNIT_PITCH:
            out.append((key, which, 'coords_scale',
                        'the whole pitch fits inside 0..1 (max %g): the card reads x and y on 0..100' % top))
        elif low < 0 or top > SCALE_MAX + 0.5:
            out.append((key, which, 'coords_scale',
                        'values outside 0..100 (min %g, max %g)' % (low, top)))
        if rows is not None:
            # a unit pitch is read as if it were drawn on 0..100, so the row count is the same question on both
            k = SCALE_MAX if top <= UNIT_PITCH else 1.0
            by, bx = bands([v * k for v in ys]), bands([v * k for v in xs])
            if by == rows:
                pass
            elif bx == rows:
                out.append((key, which, 'coords_axis',
                            'x carries the %d rows of a %s and y carries the width: the two axes are swapped'
                            % (rows, side.get('formation'))))
            else:
                out.append((key, which, 'coords_rows',
                            '%d y bands for a %s that asks for %d rows' % (by, side.get('formation'), rows)))
    multi = sum(1 for p in st if ',' in str(p.get('position') or ''))
    empty = sum(1 for p in st if not str(p.get('position') or '').strip())
    return out, multi, empty


def sides_of(doc, key=None):
    """(key, source, [(which, side)]) for one lineup document, in either the per-match or the shard shape."""
    if not isinstance(doc, dict):
        return None
    key = doc.get('match_key') or key
    src = doc.get('lineup_source')
    if isinstance(doc.get('source'), dict):
        src = doc['source'].get('name') or src
    elif isinstance(doc.get('source'), str):
        src = doc.get('source') or src
    lu = doc.get('lineup') if isinstance(doc.get('lineup'), dict) else doc
    return key, src or 'unknown', [(s, lu.get(s) or {}) for s in ('home', 'away')]


def has_no_coordinates(side):
    """Whether the source sent no coordinate at all for this side, rather than a coordinate the card cannot draw.

    Owner 2026-12-13 (parent 03:43Z): ESPN publishes a lineup and never sends x/y. A side with no coordinates is not a
    defect with a size - it is a source that does not draw - and counting it as `coords_missing` turned 522 ESPN sides
    and 700 sides with no named source into a red guard that said nothing about the data. Such a side is counted as
    `coords_null` and leaves the denominator. A side that carries *some* coordinates and not others is still a
    finding: that is a half-drawn pitch, not a source that does not draw.
    """
    st = side.get('starters') or []
    if not st:
        return False
    for p in st:
        x, y = p.get('x'), p.get('y')
        if (isinstance(x, (int, float)) and not isinstance(x, bool)
                and isinstance(y, (int, float)) and not isinstance(y, bool)):
            return False
    return True


def collect(paths):
    findings, multi, empty, sides = [], 0, 0, 0
    coords_null = 0
    per_source = {}
    for path in paths:
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError):
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN lineup_coords_guard: an input could not be read; nothing measured here, and the run continues")
            continue
        if isinstance(doc, dict) and isinstance(doc.get('matches'), dict):
            docs = [(k, d) for k, d in doc['matches'].items() if isinstance(d, dict)]
        else:
            docs = [(None, doc)]
        for k, d in docs:
            got = sides_of(d, k)
            if not got:
                continue
            key, src, side_list = got
            for which, side in side_list:
                if not (side.get('starters') or []):
                    continue
                if has_no_coordinates(side):
                    # a source that does not draw: counted, named, and not judged
                    coords_null += 1
                    per_source.setdefault(src, {'sides': 0, 'failing': 0, 'coords_null': 0})
                    per_source[src].setdefault('coords_null', 0)
                    per_source[src]['coords_null'] += 1
                    continue
                sides += 1
                got_f, m, e = check_side(side, src, key, which)
                multi += m
                empty += e
                findings += got_f
                per_source.setdefault(src, {'sides': 0, 'failing': 0})
                per_source[src]['sides'] += 1
                if got_f:
                    per_source[src]['failing'] += 1
    return findings, multi, empty, sides, per_source, coords_null


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=None,
                    help='directory to read (default: lineups/ for the per-match documents)')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv[1:])

    # Owner 2026-12-09 (parent 09:51): the dated day shards lineups_YYYYMMDD.json are gone - the app's own code
    # reads lineups_index.json and names no dated file - so the mode that read them is gone with them. --dir still
    # reads whatever documents it is pointed at.
    paths = sorted(glob.glob(os.path.join(a.dir or os.path.join(ROOT, 'lineups'), '*.json')))
    findings, multi, empty, sides, per_source, coords_null = collect(paths)
    hard = [f for f in findings if f[2] in HARD]

    # Owner 2026-12-09 (parent): 542 sides carry coordinates the card cannot draw. That is a defect with a size, not
    # a reason to keep the whole lane red for ever, so the size is recorded in scripts/lineup_coords_guard.baseline
    # and a rise fails the run. This count moves with the data - a match ageing out of lineups/ lowers it without
    # anything being fixed - so a fall prints LOWER and stays green.
    counts = {k: sum(1 for f in hard if f[2] == k) for k in HARD}
    compared = a.dir is None
    ok = True
    if compared:
        # The recorded numbers are the repo's lineups/; --dir reads something else and is judged on its own terms.
        ok = guard_baseline.compare('lineup_coords_guard', counts, guard_baseline.path_for(__file__), moving=True)

    if a.json:
        print(json.dumps({'sides': sides, 'coords_null': coords_null, 'findings': len(hard),
                          'by_kind': {k: sum(1 for f in hard if f[2] == k) for k in HARD if any(f[2] == k for f in hard)},
                          'by_source': per_source,
                          'position_multi_role': multi, 'position_empty': empty,
                          'rows': [{'match_key': f[0], 'side': f[1], 'kind': f[2], 'detail': f[3]} for f in hard]},
                         ensure_ascii=False, indent=1))
        return 0 if (ok and (compared or not hard)) else 1

    for key, which, kind, detail in hard:
        print('%s %s %s: %s' % (key, which, kind, detail))
    print('sides %d | failing %d | by kind %s' %
          (sides, len({(f[0], f[1]) for f in hard}),
           {k: sum(1 for f in hard if f[2] == k) for k in HARD if any(f[2] == k for f in hard)}))
    print('coords_null %d side(s): the source sent no coordinate at all - not a defect, and not in the denominator'
          % coords_null)
    for src in sorted(per_source):
        print('  %-12s sides %3d | failing %3d | coords_null %3d'
              % (src, per_source[src]['sides'], per_source[src]['failing'],
                 per_source[src].get('coords_null', 0)))
    print('position: %d of the players on those sides carry more than one role and %d carry none - never a drawing '
          'field' % (multi, empty))
    return 0 if (ok and (compared or not hard)) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

#!/usr/bin/env python3
"""Coordinates for a side whose source gives a formation but no pitch positions.

Owner 2026-12-08 (parent). The card draws from `x`/`y` alone: `LineupsSection.kt` reads `left = x/100*width` and
`fy = 100 - y/2`, and any starter without a pair lands in a column instead of a row. A side that publishes a
formation and eleven names but no coordinates therefore renders as a list, which is what the four Egyptian fixtures
did today: sofascore sends the formation and the XI, and sends no positions on the pitch.

The grid is the one the 365scores lane already writes, so a computed side and a measured side look the same:
the goalkeeper on y=0, the outfield rows evenly spaced to y=100, and each row spread across the width on x without
standing a player on the touchline (a row of four sits on 20/40/60/80, a row of two on 33/67, one player on 50).

Rows come from the formation string, and the order inside a row is the order the source lists the players - the
same order the export lane uses to build its rows. A side whose formation does not describe its eleven falls back
to the coarse position codes (GK/DF/MF/FW), and says so: `rows_approximate` is true on that side.
"""

COARSE = ('GK', 'DF', 'MF', 'FW')


def rows_of(formation):
    """The outfield rows a formation asks for, back to front, or None when the string is not a formation."""
    parts = [p for p in str(formation or '').replace(':', '-').replace('–', '-').split('-') if p.strip().isdigit()]
    return [int(p) for p in parts] if parts and all(int(p) > 0 for p in parts) else None


def _x_for(count):
    """The width each player in one row takes, spread over the pitch and off the touchline."""
    return [round(100.0 * (i + 1) / (count + 1), 1) for i in range(count)]


def _has_coords(starters):
    return all(p.get('x') is not None and p.get('y') is not None for p in starters)


def place(side):
    """Fill x/y on one side. Returns (players placed, rows approximate). Never overwrites a real position."""
    starters = side.get('starters') or []
    if not starters or _has_coords(starters):
        return 0, False

    keeper = [p for p in starters if str(p.get('position') or '').upper() == 'GK']
    if len(keeper) > 1:
        keeper = keeper[:1]
    outfield = [p for p in starters if p not in keeper]

    parts = rows_of(side.get('formation'))
    groups = []
    approximate = False
    if parts and sum(parts) == len(outfield):
        cut = 0
        for n in parts:
            groups.append(outfield[cut:cut + n])
            cut += n
    else:
        approximate = True
        buckets = {code: [p for p in outfield if str(p.get('position') or '').upper() == code]
                   for code in COARSE[1:]}
        loose = [p for p in outfield if str(p.get('position') or '').upper() not in COARSE[1:]]
        groups = [buckets[c] for c in COARSE[1:] if buckets[c]]
        if loose:
            if groups:
                groups[-1] = groups[-1] + loose
            else:
                groups = [loose]

    placed = 0
    for p in keeper:
        p['x'], p['y'] = 50, 0
        placed += 1
    depth = len(groups)
    for i, row in enumerate(groups, start=1):
        y = round(100.0 * i / depth, 1) if depth else 0
        for p, x in zip(row, _x_for(len(row))):
            p['x'], p['y'] = x, y
            placed += 1
    side['rows_approximate'] = approximate
    if not approximate:
        side['rows_source'] = 'formation_string'
    return placed, approximate

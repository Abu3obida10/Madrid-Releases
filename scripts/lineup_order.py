#!/usr/bin/env python3
"""Publish-time normalisation of a lineup side: display order, and what to draw when a photo is missing.

Owner 2026-12-09 00:09 Cairo (from the lineup screen): the served `expected_lineups.json` listed 120 of its 130
sides out of display order - a forward in goal, the goalkeeper last (2026-12-09|20:00|ys:9825|ys:8633 lists GK at
index 10 on both sides). A screen that draws the eleven in the order it receives them puts the wrong player in
goal, so the array itself is ordered here: goalkeeper, then defence, midfield, attack, the source's own order kept
inside each band. Nothing is dropped, no position is rewritten, and running it twice changes nothing.

The same pass records what a screen draws instead of an empty photo: `photo_missing` and `photo_fallback`
('shirt_number' when the source gave a number, 'initials' otherwise).

Used by build_expected_lineups.py, which writes the document the app reads for a predicted XI.
"""
ORDER = {'GK': 0, 'DF': 1, 'MF': 2, 'FW': 3}


def _pos(player):
    return str((player or {}).get('position') or '').strip().upper()


def bands_of(side):
    """[(from, to, label)] tiling one side's starters, and where the bands came from.

    Owner 2026-12-09 (parent 00:19Z): "قارن فهرس الشريحة (rows[].from) مش مركز اللاعب". The band sizes come from
    the most authoritative thing the side carries: its own `rows`, then its formation string, then the positions
    themselves. The order matters - a side that carries `rows` has already been told what its bands are, and a
    guard that overrules that with a position order is the guard that fired on a correct 4-2-3-1
    (2026-12-09|19:00|ys:8370|ys:8315, whose fourth band is labelled MF and holds FW, MF, FW).
    """
    starters = side.get('starters') or []
    rows = side.get('rows')
    if isinstance(rows, list) and rows and all(
            isinstance(r, dict) and isinstance(r.get('count'), int) and not isinstance(r.get('count'), bool)
            and r['count'] > 0 for r in rows):
        out, at = [], 0
        for r in rows:
            out.append((at, at + r['count'], str(r.get('position') or '').strip().upper() or None))
            at += r['count']
        return out, 'rows'
    want = None
    try:
        import formation_pitch
        want = formation_pitch.rows_of(side.get('formation'))
    except Exception:
        want = None
    if want and sum(want) + 1 == len(starters):
        out, at = [], 0
        for n in [1] + want:
            out.append((at, at + n, None))
            at += n
        return out, 'formation'
    out, i = [], 0
    while i < len(starters):
        p = _pos(starters[i])
        j = i + 1
        while j < len(starters) and _pos(starters[j]) == p:
            j += 1
        out.append((i, j, p))
        i = j
    return out, 'positions'


def display_order_defects(side):
    """Every reason this side's eleven is not in display order. An empty list means it is.

    The eleven is judged band by band, never player by player: the goalkeeper's band must be the first and must hold
    no outfield player, the bands must tile the eleven, and a band may not appear behind a later one - the only
    repeat allowed is a band next to itself, which is what a 4-2-3-1's two midfield bands are. What a player's own
    position says inside a band is the source's business: a winger in a midfield band is a formation, not a defect.
    """
    starters = side.get('starters') or []
    if len(starters) < 2:
        return []
    bands, source = bands_of(side)
    out = []
    if source == 'rows':
        at = 0
        for i, (f, t, _label) in enumerate(bands):
            if f != at:
                out.append('rows do not tile the eleven: band %d starts at %d, expected %d' % (i, f, at))
                break
            at = t
        if bands and bands[-1][1] != len(starters):
            out.append('rows end at %d, the eleven has %d' % (bands[-1][1], len(starters)))
    gk_bands = [i for i, (f, t, label) in enumerate(bands) if label == 'GK']
    if len(gk_bands) > 1:
        out.append('the goalkeeper band appears %d times' % len(gk_bands))
    if gk_bands and gk_bands[0] != 0:
        out.append('the goalkeeper band is band %d, not the first' % gk_bands[0])
    for i, (f, t, _label) in enumerate(bands):
        if i == 0:
            continue
        for k in range(f, min(t, len(starters))):
            if _pos(starters[k]) == 'GK':
                out.append('the goalkeeper at index %d sits in band %d' % (k, i))
                break
    last, prev = -1, None
    for i, (f, t, label) in enumerate(bands):
        if label is None:
            continue
        if label == prev:
            continue
        rank = ORDER.get(label, 9)
        if rank < last:
            out.append('band %d is %s after %s' % (i, label, prev))
            break
        last, prev = rank, label
    return out


def order_side(side):
    """Sort one side's starters into display order in place. Returns 1 when the order changed."""
    starters = side.get('starters') or []
    if len(starters) < 2:
        return 0
    idx = sorted(range(len(starters)),
                 key=lambda i: (ORDER.get(str((starters[i] or {}).get('position') or '').upper(), 9), i))
    if idx == list(range(len(starters))):
        return 0
    side['starters'] = [starters[i] for i in idx]
    return 1


def mark_photos(side):
    """Name the fallback for every player without a photo. Returns the number of players marked."""
    n = 0
    for group in ('starters', 'bench'):
        for p in side.get(group) or []:
            if not isinstance(p, dict):
                continue
            missing = not bool(p.get('photo'))
            p['photo_missing'] = missing
            if missing:
                # truthy, not `is not None`: a stray 0 means "not known" and must draw the initials
                p['photo_fallback'] = 'shirt_number' if p.get('shirt_number') else 'initials'
                n += 1
            else:
                p['photo_fallback'] = None
    return n


def normalise(obj):
    """Walk any document shape and normalise every side that carries starters.

    The three writers here do not agree on a shape (`fixtures[].home`, `homeTeam`, `home`), so this walks the
    tree instead of assuming one. A side is any dict with a `starters` list of dicts; anything else is skipped.
    Returns (sides_seen, sides_reordered, players_without_photo).
    """
    seen = reordered = no_photo = 0
    stack = [obj]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            starters = node.get('starters')
            if isinstance(starters, list) and starters and isinstance(starters[0], dict):
                seen += 1
                reordered += order_side(node)
                no_photo += mark_photos(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return seen, reordered, no_photo

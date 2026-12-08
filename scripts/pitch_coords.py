#!/usr/bin/env python3
"""The card's pitch in one place: x is the width, y is the depth from the side's own goal line, both on 0..100.

Owner 2026-12-08 (parent). `LineupsSection.kt` places a player at `left = x/100*width` and `fy = 100 - y/2` for the
side defending the bottom (`y/2` for the other), so the reader's contract is fixed and every writer has to speak it:

  - 365scores already does. x spreads across the width, y sits on whole-number depth bands, and on the served files
    its y bands are its formation's rows on 42 of 42 sides.
  - enetpulse and optaSdapi measure a unit square with the depth in x: their x carries the formation's rows (270 and
    249 sides) and their y carries the width. Handed to the card unchanged, those sides are drawn transposed and
    crushed against one edge, because x/100 of 0.87 is a millimetre.

`normalise` is the one place that conversion happens, so no reader has to know which lane a side came from, and a
side whose coordinates cannot be placed on the card's pitch says so by carrying none rather than by carrying a guess.
"""

SCALE = 100.0
# a whole side inside 0..1 is a unit square, not a compressed 0..100 pitch: no real XI packs eleven players into a
# hundredth of the width of the pitch.
UNIT = 1.5


def normalise(x, y):
    """(x, y) in the card's contract, or (None, None) when the pair cannot be placed on it."""
    if isinstance(x, bool) or isinstance(y, bool):
        return None, None
    if not (isinstance(x, (int, float)) and isinstance(y, (int, float))):
        return None, None
    if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
        return round(y * SCALE, 2), round(x * SCALE, 2)
    if 0.0 <= x <= SCALE and 0.0 <= y <= SCALE:
        return x, y
    return None, None


def starter(player, keys):
    """One starter copied with `keys`, plus x/y in the card's contract (both None when it has none)."""
    out = {k: player.get(k) for k in keys}
    out['x'], out['y'] = normalise(player.get('x'), player.get('y'))
    return out

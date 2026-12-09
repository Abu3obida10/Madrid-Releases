#!/usr/bin/env python3
"""The oldest sighting of a side's sheet, kept beside the current one.

Owner 2026-12-09 13:47 Cairo (parent): `first_seen_ever_utc` reached this lane's dataset on 4 of 256 sides, and those
four were exactly the sides the SofaScore overlay writes. The published document carries the field on 106 of 106, so
the gap was the lane's: the overlay was the only writer. A field that one writer fills is not a field, it is a gap
with a name.

`first_seen_utc` answers "since when is the sheet that is on the screen now here", and it resets when a sheet is
withdrawn and comes back. This ledger answers "when did we first see any sheet for this side", and it never resets.

Pure: no file, no clock. The caller owns both, so the rule is tested without running a cycle.
"""


def stamp(seen, ever, side_key, now_iso):
    """Record this sighting and return the oldest sighting ever recorded for the side.

    `seen` is the current-sheet ledger the builder already keeps. `ever` is the one that only grows. A side already in
    `ever` keeps that value whatever the current sheet's own first sighting says, and a side that is new to `ever`
    inherits the sighting `seen` already holds, never the build clock: the first stamp is the oldest fact we have, not
    the moment we started writing it down.
    """
    if side_key not in seen:
        seen[side_key] = now_iso
    if side_key not in ever:
        ever[side_key] = seen[side_key]
    return ever[side_key]

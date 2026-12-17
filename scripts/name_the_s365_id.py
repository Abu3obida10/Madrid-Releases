#!/usr/bin/env python3
"""One place names the 365 match number, so no row publishes a field that says `match_id` and means another system's.

2026-12-17 (parent 11:40 Cairo). Measured on the served files: `ys_match_id` carried a 365 match number on 487 rows -
189 in `match_events.json` and 298 in `match_scorers.json` - and not one of those values was the ys id inside the
row's own `match_key`. `fotmob_match_id` had already been removed for the same reason; the number had simply moved to
a field whose name still claims to be a match id.

The field is published as `s365_match_id`, and `s365_match_id_source` says where the number came from, because a value
with no source is a value nobody can check. `ys_match_id` stays in place until the nineteen scripts that read it are
moved: a rename that lands before its readers is a broken file, not a fixed one.

This module exists so the value is written in one function instead of the eight places it was written in. Those eight
are the defect the rename exposes: a field written in eight places can hold eight answers, and one of them
(`live_from_lane.py`, `after or None`) can empty it.
"""

KEY = 's365_match_id'
SOURCE = 's365_match_id_source'


def stamp(rows, default_source=None):
    """Copy the 365 number onto `s365_match_id` and record where it came from. Returns how many rows it touched.

    Idempotent: a row already carrying the same value and source is left alone, so a builder that calls this twice
    does not change its own output the second time.
    """
    touched = 0
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        value = row.get('ys_match_id')
        if value in (None, ''):
            continue
        if row.get(KEY) != value:
            row[KEY] = value
            touched += 1
        # 2026-12-17 (measured on the served match_scorers.json at 10:51Z): 229 of its 298 rows carried the value
        # and no source. Those rows do name their origin, under the older key `ys_id_source`
        # ('verified_team_pages'), which `build_match_scorers` writes at the same site it writes the number. A
        # source the row already states is read, not overwritten and not left empty.
        source = row.get('ys_match_id_source') or row.get('ys_id_source') or default_source
        if source and row.get(SOURCE) != source:
            row[SOURCE] = source
    return touched

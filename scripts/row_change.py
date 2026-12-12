"""Which kind of change a published row went through: its values, or the set of fields it carries.

`changed_at_utc` is read as "this row's data changed then". It was also being stamped whenever the
*shape* of the row moved - a deploy that added a published field rewrote every row in the file and
stamped them all with one instant. Measured on 2026-12-12: 288 stamped rows carried only 19 distinct
instants, and 223 of them were two whole-file passes (2026-12-11T14:17:01Z on 116 rows,
2026-12-11T15:47:12Z on 107). A reader looking at such a stamp was told the data moved on a day when
only the code had.

Two names for two facts: `changed_at_utc` for a value that moved, `schema_changed_at_utc` for a field
that appeared or disappeared. This module decides which one a given pair of rows is.
"""

VALUE = 'value'
SCHEMA = 'schema'
BOTH = 'both'


def change_kind(before, after):
    """('value'|'schema'|'both'|None) for one row's before/after dicts.

    A field that exists on both sides and holds a different value is a value change. A field that
    exists on one side only is a schema change: the row did not learn anything new about the match,
    the file started or stopped carrying a field. Both can happen in one cycle.
    """
    if not isinstance(before, dict) or not isinstance(after, dict):
        return VALUE
    common = set(before) & set(after)
    value_moved = any(before[k] != after[k] for k in common)
    keys_moved = set(before) != set(after)
    if value_moved and keys_moved:
        return BOTH
    if value_moved:
        return VALUE
    if keys_moved:
        return SCHEMA
    return None

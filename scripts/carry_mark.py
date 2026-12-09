#!/usr/bin/env python3
"""A carried value says which file it came from and which read it rests on.

Owner 2026-12-09 (parent): twelve paths copy a value out of a previously published file instead of reading it
again, and each recorded a boolean (`carried_forward`) or a note. A boolean cannot be measured: it says "not
read this cycle" without saying what it rests on, so nothing counted how much of what the screen shows has no
read behind it at all.

Two questions, and they are not the same question:

* **Is there a read behind this value?** A carried value with no `carried_read_at` has no known source, and
  that is the defect: `no_read_block` counts it, expects zero, and any number above zero is red.
* **How old is it?** Age alone is not a defect. A player's name does not change, so a name read ten hours ago
  is not a problem and re-reading 3902 names every cycle would burn requests on a constant. The age guard is
  kept for the fields that do change - the score, the status, the kickoff - and nowhere else.

A mark already on a row stands: a second carry is not a second read. `carried_read_at_kind` says whether the
time is the source's own read (`read`) or the last write of the file it was copied from (`file_write`), so a
value carried on from a file that never recorded a read is not dressed up as one.
"""

STALE_HOURS = 6
MARK_FROM = 'carried_from'
MARK_AT = 'carried_read_at'
MARK_KIND = 'carried_read_at_kind'

import datetime as dt  # noqa: E402  (kept after the constants so the module reads top-down)


def mark(row, source_file, read_at, kind='read'):
    """Write the carry mark on a row whose value came from an older file."""
    if not isinstance(row, dict):
        return row
    row.setdefault(MARK_FROM, source_file)
    if read_at and not row.get(MARK_AT):
        row[MARK_AT] = read_at
        row[MARK_KIND] = kind
    return row


def _ts(value):
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t


def _rows(container):
    if isinstance(container, dict):
        return [r for r in container.values() if isinstance(r, dict)]
    return [r for r in (container or []) if isinstance(r, dict)]


def carried_rows(container):
    return [r for r in _rows(container) if MARK_FROM in r]


def no_read_rows(container):
    """The carried values with no read recorded behind them: an unknown source, not an old one."""
    return [r for r in carried_rows(container) if not r.get(MARK_AT)]


def no_read_block(container):
    """The guard that expects zero: a carried value must say what read it rests on."""
    carried = carried_rows(container)
    blind = no_read_rows(container)
    return {'carried': len(carried), 'no_read': len(blind),
            'reason': ('%d value(s) here were written from an older file instead of read this cycle, and %d of '
                       'them name no read at all - a value whose source is unknown, not merely an old one'
                       % (len(carried), len(blind)))}


def stale_rows(container, now=None, hours=STALE_HOURS):
    """Carried values older than `hours`, for the fields that change. Not a defect on its own."""
    now = now or dt.datetime.now(dt.timezone.utc)
    cut = dt.timedelta(hours=hours)
    out = []
    for r in carried_rows(container):
        t = _ts(r.get(MARK_AT))
        if t is not None and (now - t) >= cut:
            out.append(r)
    return out


def stale_block(container, now=None, hours=STALE_HOURS):
    """The age of carried values, for a file whose carried fields are the ones that change."""
    carried = carried_rows(container)
    old = stale_rows(container, now=now, hours=hours)
    return {'hours': hours, 'carried': len(carried), 'older_than_hours': len(old),
            'fields': 'the score, the status and the kickoff: the fields that change. A name, a venue or a '
                      'referee is not judged by age',
            'reason': ('%d carried value(s) here rest on a read older than %d hours. This is an age, not a defect: '
                       'it is reported for the fields that change' % (len(old), hours))}

#!/usr/bin/env python3
"""What one page read leaves on a row: a read time only when the page came back.

Owner 2026-12-09 13:53 Cairo (parent): the lane wrote `"checked_at": LAST_FETCH["read_at"] or now.isoformat()`, so a
read that FAILED - `read_at` empty, `mode` "error" - was stamped with the build clock. The row then carried the
newest timestamp in the file for a page that never answered, and a freshness count read it as fresh. That is the same
defect 0030 fixed in the published builder; this is the copy the lane kept.

The rule: `checked_at` is a read time or nothing. The attempt gets its own field, so a failed read is a state a reader
can see rather than a stamp that lies. Pure, so it is tested without a cycle.
"""


def stamps(fetch, now_iso):
    """(checked_at, attempted_at) for a row built from one `get()`.

    `fetch` is the lane's LAST_FETCH record: mode live|cache|error, read_at, age_s. A live or cached read keeps the
    time the bytes were actually fetched - for a cached page that is the cache file's mtime, never the rebuild's
    clock. An error, or a record with no read time at all, gives checked_at None and an attempted_at of this build.
    """
    fetch = fetch or {}
    read_at = fetch.get('read_at')
    if fetch.get('mode') == 'error' or not read_at:
        return None, now_iso
    return read_at, None

#!/usr/bin/env python3
"""One definition of "the bytes changed, so the stamp moves".

Why this exists (parent 2026-12-07): updated_at tracked the last full build rather than the last write. Five times
today a patched file carried a frozen stamp - match_stats between 07:42 and 07:59 with the stamp at 05:34:37Z,
match_channels twice, match_stats again on the استقلال rekey, and match_center on the 13 key moves - and each time the
next full rebuild moved it, which is why it looked right most of the time and wrong exactly when someone had just
patched something. A reader cannot tell "this is old" from "this was patched a minute ago", and twice this morning
that cost a wrong conclusion.

So every writer of a published file stamps the write, not just the builder. The field means "last time these bytes
changed"; the sha already answers "which bytes", and a reader should not need both.
"""
import time


def now_z():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def touch(doc, stamp=None):
    """Set updated_at to the write time on a published document. Returns the stamp used."""
    if not isinstance(doc, dict) or 'updated_at' not in doc:
        return None
    doc['updated_at'] = stamp or now_z()
    return doc['updated_at']

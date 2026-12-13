#!/usr/bin/env python3
"""Write a json file as a whole file, then move it into place.

Owner 2026-12-13 (parent 03:49Z): `data/lane_steps/*.json` were written in place, two runs of the channels lane
overlapped, and a reader that opened a record between the truncate and the last byte saw half a document - so a
step that ran fine read as a step that never ran and the lane failed on its own bookkeeping. A file that is read
while it is being written is worse than a file that is missing: a missing file says "not there", and a half file
says something false.

This is the one way to write a file another process may be reading:

    from write_json_atomic import write_json
    write_json(path, doc)                 # indent 1, a trailing newline, like the rest of the tree

The temporary file is written beside the target (so the move stays on one filesystem and is atomic), the content
is flushed and fsynced before the move, and the temporary file is removed if anything fails, so a failed write
leaves the previous file exactly as it was instead of leaving a `.tmp` for the next lane to trip over.
"""
import json
import os


def write_json(path, doc, indent=1, newline=True):
    """Write `doc` to `path` atomically. Returns the number of bytes written."""
    path = str(path)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = '%s.tmp%d' % (path, os.getpid())
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=indent)
            if newline:
                fh.write('\n')
            fh.flush()
            os.fsync(fh.fileno())
        size = os.path.getsize(tmp)
        os.replace(tmp, path)
        return size
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise

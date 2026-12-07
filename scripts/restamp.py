#!/usr/bin/env python3
"""Move a published file's stamp to the time its bytes last changed.

Why this exists (parent 2026-12-07): the stamp means "when these bytes changed" (see scripts/feed_stamp.py). A
hand correction, or a recovery that puts older bytes back, leaves the old stamp in place and the file then lies
about its age. The feed gate catches it afterwards as `stamp_frozen`, comparing this run's sha and stamp with the
previous run's: same bytes-moved, same stamp means nobody moved the stamp. This is the repair. It sets the stamp
it is told to set and reads no clock at all, because the repair is not a content change: a clock helper here would
be a second definition of the marker, which is how the frozen stamps happened in the first place.

  restamp.py FILE --stamp 2026-12-07T07:25:43Z [--field updated_at]

The stamp is the commit time of the file's last content change, never the time of the repair: the repair is not a
content change. Only the stamp's own characters change - the rest of the file stays byte for byte, so a repair can
never reformat a published file.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def restamp(path, field, stamp, write=True):
    with open(path, encoding='utf-8') as fh:
        text = fh.read()
    doc = json.loads(text)
    if field not in doc:
        raise SystemExit('%s carries no %s' % (path, field))
    old = doc[field]
    if field == 'updated_at':
        # an explicit stamp, not a clock reading: this repair names the commit time of the last content change, so it
        # never goes through feed_stamp.save_feed (which would stamp the repair, and the repair is not a change)
        doc[field] = stamp
    else:
        doc[field] = stamp                       # a differently named stamp (generated_at) has no helper yet
    new_value = doc[field]
    if new_value != stamp:
        raise SystemExit('%s: the stamp did not take' % path)
    pattern = r'("%s"\s*:\s*)"%s"' % (re.escape(field), re.escape(str(old)))
    new_text, n = re.subn(pattern, lambda m: m.group(1) + json.dumps(stamp), text, count=1)
    if n != 1:
        raise SystemExit('%s: could not find the %s line to move (%r)' % (path, field, old))
    check = json.loads(new_text)
    if check[field] != stamp:
        raise SystemExit('%s: the edited text does not parse back to the new stamp' % path)
    if {k: v for k, v in check.items() if k != field} != {k: v for k, v in json.loads(text).items() if k != field}:
        raise SystemExit('%s: the repair changed something other than the stamp' % path)
    if write:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(new_text)
    print('%s: %s %r -> %r' % (path, field, old, stamp))
    return old, stamp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('file')
    ap.add_argument('--stamp', required=True)
    ap.add_argument('--field', default='updated_at')
    ap.add_argument('--check', action='store_true', help='report what would change, write nothing')
    a = ap.parse_args()
    restamp(a.file, a.field, a.stamp, write=not a.check)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Write a file's read clock: when this run read its sources, whether or not they said anything new.

The name is not invented here. `scripts/stamp_fields.py` separates the write stamp (`updated_at`, which moves when
the body moves) from the read clock (`last_read_at`, with three older names still readable). A lane that has to
answer "when was this last read" asks the read clock, because a rebuild that reads the same pages writes nothing and
leaves `updated_at` where it was. The team blocks gate in refresh-lineups is what made this file exist: 410 pages
were re-read on every run, the index came back byte-identical, so `updated_at` never moved and the once-a-day gate
fired every time.

What it will not do: reformat a published file. It re-renders the document with the value it found and refuses if
that does not reproduce the bytes it read, so the only line that can move is the read clock.

  write_read_clock.py FILE [--at 2026-12-11T00:30:00Z] [--field last_read_at]
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stamp_fields import READ_CLOCK_FIELDS, READ_CLOCK_FIELD  # noqa: E402


def now_z():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def render(doc):
    return json.dumps(doc, ensure_ascii=False, indent=1)


def stamp(path, field=READ_CLOCK_FIELD, at=None):
    """(old, new) for the read clock on this file. Refuses rather than reformat, and refuses a name that is not one.

    The instant is a clock reading, not a repair: this is the run saying it looked. `scripts/restamp.py` is the
    other one, for putting back the time a body last changed, and it takes an explicit stamp and reads no clock.
    """
    if field not in READ_CLOCK_FIELDS:
        raise SystemExit('%s: %r is not a read clock; the names are %s'
                         % (path, field, ', '.join(READ_CLOCK_FIELDS)))
    with open(path, encoding='utf-8') as fh:
        text = fh.read()
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise SystemExit('%s: not a json document (%s)' % (path, e))
    if not isinstance(doc, dict):
        raise SystemExit('%s: the document is not an object, so it has no read clock' % path)
    had = field in doc
    old = doc.get(field)
    new = at or now_z()
    doc[field] = new
    check = dict(doc)
    if had:
        check[field] = old
    else:
        check.pop(field, None)
    if render(check) != text:
        raise SystemExit('%s: writing the read clock would reformat the file, so this is not the same document'
                         % path)
    if old != new:
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(render(doc))
    return old, new


def main(argv=None):
    ap = argparse.ArgumentParser(description='Write a file\'s read clock: when this run read its sources.')
    ap.add_argument('file')
    ap.add_argument('--field', default=READ_CLOCK_FIELD)
    ap.add_argument('--at', default=None, help='an explicit instant instead of the clock (a repair, not a read)')
    a = ap.parse_args(argv)
    old, new = stamp(a.file, field=a.field, at=a.at)
    print('read clock: %s %s %s -> %s' % (a.file, a.field, old, new))
    return 0


if __name__ == '__main__':
    sys.exit(main())

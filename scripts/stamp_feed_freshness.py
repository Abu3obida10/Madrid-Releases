"""Say when the served feed was last looked at, even when looking found nothing new.

A version marker that moves only with the rows cannot answer "is this file fresh": a lane that ran and found the
same rows leaves the file byte-identical, so the marker stands still and a quiet file and a stale one look the
same. This writes `checked_at` on every run through the one writer, so the marker moves with it, and an old file
then means the lane did not run rather than that nothing changed.
"""
import json
import os
import sys

import feed_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDS = ('match_channels.json',)


def stamp(path, checked_at=None):
    """Write `checked_at` on the feed at path; returns (changed, version marker)."""
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    doc['checked_at'] = checked_at or feed_stamp.now_z()
    return feed_stamp.save_feed(path, doc)


def main(argv):
    for name in FEEDS:
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            print('%s: not in the tree, skipped' % name)
            continue
        moved, marker = stamp(path)
        print('%s: checked_at written, version marker %s (%s)'
              % (name, marker, 'moved' if moved else 'unchanged'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

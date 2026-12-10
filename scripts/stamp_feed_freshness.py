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
    return feed_stamp.save_feed(path, doc, scope=feed_stamp.scope_for(path, 'stamp_feed_freshness'))


def fetch_round_ok(path=None):
    """Whether the round this cycle just ran actually read its source: (ok, why).

    A stamp that moves when the pages all failed says "updated" while nothing was read, which is the same lie as
    a marker that never moves. The round the cycle wrote is the only thing that can answer it, so the stamp is
    refused unless that round is there, error-free and read at least one page.
    """
    path = path or os.path.join(ROOT, 'pipeline', 'ys_fetch_log.json')
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        return False, 'no fetch log (%s)' % e
    rounds = doc.get('rounds') or []
    if not rounds:
        return False, 'no round recorded'
    last = rounds[-1]
    if last.get('first_error'):
        return False, 'the last round errored: %s' % last['first_error']
    if not (last.get('pages') or 0):
        return False, 'the last round read no page'
    return True, 'round %s read %s page(s)' % (last.get('at'), last.get('pages'))


def main(argv):
    ok, why = fetch_round_ok()
    if not ok:
        print('::error::stamp refused: %s - the feed was not read this cycle, so its marker must not move' % why)
        return 1
    print('fetch round: %s' % why)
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

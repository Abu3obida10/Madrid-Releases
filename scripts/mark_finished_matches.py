"""Write `finished: true` on the rows whose own fixture the centre says is over.

Owner 2026-12-19 (parent 17:41 EET): «الصف يكتب finished: true لما المركز يقول إن الماتش خلص، ومعاه
finished_source و finished_read_at». The channels file is the one match-keyed file the content guard does not read
by its kickoff window: `scripts/guard_content_not_lost.py` lets a key leave a window-scoped file once its fixture has
started, but for `match_channels.json` it asks `row_finished(row)` - `finished is True`, or a `status` in
FINISHED_STATES. The rows this lane publishes carry `status: null` and a note about where the kickoff came from, so
no row can ever prove it is over, no row may ever leave, and every build that drops one is refused. Measured on
match-channels-file runs 509, 510, 511, 512 and 513: all refused on `4 key(s) may not leave`, and match_channels.json
stood at 15:02:02Z for over an hour while the card showed the old rows.

The proof is the centre's own status, and it is only written when the centre actually says the fixture is finished:
a row that claims to be over while it is not is a score frozen on the screen, which is worse than a row that stays.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The guard's own list, imported rather than copied: two lists of finished states drift, and the one the guard reads
# is the one that decides.
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from guard_content_not_lost import FINISHED_STATES  # noqa: E402

CENTRE = os.path.join(ROOT, 'match_center.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')


def finished_keys(centre):
    """{match_key: status} for every fixture the centre reports as over, and the stamp of that report."""
    out = {}
    for row in centre.get('matches') or []:
        key = row.get('match_key')
        status = str(row.get('status') or '').strip().lower()
        if key and status in FINISHED_STATES:
            out[key] = status
    return out


def mark(rows, done, centre_stamp, read_at):
    """Set the proof on the rows whose fixture is over; returns (marked, already)."""
    marked = already = 0
    for row in rows or []:
        key = row.get('match_key')
        status = done.get(key)
        if not status:
            continue
        if row.get('finished') is True:
            already += 1
            continue
        row['finished'] = True
        row['finished_source'] = ('match_center.json status "%s"' % status)
        row['finished_read_at'] = read_at
        row['finished_centre_stamp'] = centre_stamp
        marked += 1
    return marked, already


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--channels', default=CHANNELS)
    args = ap.parse_args()
    centre = json.load(open(args.centre, encoding='utf-8'))
    doc = json.load(open(args.channels, encoding='utf-8'))
    done = finished_keys(centre)
    read_at = centre.get('generated_utc') or centre.get('generated_at')
    marked, already = mark(doc.get('matches') or [], done, read_at, read_at)
    print(json.dumps({'centre_stamp': read_at, 'finished_in_centre': len(done),
                      'rows_marked_now': marked, 'rows_already_marked': already,
                      'rows_total': len(doc.get('matches') or [])}, ensure_ascii=False))
    if args.write and marked:
        with open(args.channels, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

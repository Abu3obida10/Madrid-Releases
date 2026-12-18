#!/usr/bin/env python3
"""A read that failed is not an announcement waiting for a date.

2026-12-18 (parent 05:41 EET): three fixtures in the next-48h window carried HTTP 500 from the ysscores
match page and reached the screen as «القناة لسه ماتعلنتش · تتعاد القراية 2026-12-16T14:30:00Z» - a retry
date two days gone, on a read that never succeeded. A failed read and an unannounced match are two
different facts: the first is ours to fix, the second is the source's to publish. This guard refuses the
feed when they are the same row.

It fails on either of these, because both put a date on the screen that nothing will honour:

  1. `channel_status == 'channel_not_announced_yet'` on a row whose own absence says
     `reason == 'read_failed'` - the row answers the same question twice, and one answer is untrue.
  2. `channel_status == 'channel_not_announced_yet'` with an `announce_by` in the past - the read window
     opened and nothing read the page.

Usage: assert_a_failed_read_is_not_a_pending_announcement.py [FEED] [--now 2026-12-18T05:41:00Z]
Exit 0 = clean, 1 = the rows named above, 3 = the feed could not be read (unknown, and unknown is not clean).
"""
import datetime
import json
import sys

DEFAULT_FEED = 'pipeline/channels_freq_feed.json'


def _now(argv):
    if '--now' in argv:
        i = argv.index('--now')
        if i + 1 < len(argv):
            return datetime.datetime.fromisoformat(argv[i + 1].replace('Z', '+00:00'))
    return datetime.datetime.now(datetime.timezone.utc)


def _path(argv):
    out = []
    skip = False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == '--now':
            skip = True
            continue
        if a.startswith('--'):
            continue
        out.append(a)
    return out[0] if out else DEFAULT_FEED


def _at(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def check(doc, now):
    """The rows that carry a retry date nothing will honour, with the rule each one broke."""
    problems = []
    for m in doc.get('matches') or []:
        key = m.get('match_key') or ''
        status = m.get('channel_status')
        absent = m.get('channel_absent') or {}
        reason = absent.get('reason')
        if status == 'channel_not_announced_yet' and reason == 'read_failed':
            problems.append({'match_key': key,
                             'rule': 'a_failed_read_is_written_as_not_announced_yet',
                             'channel_status': status,
                             'reason': reason,
                             'http': absent.get('http'),
                             'read_at_utc': absent.get('read_at_utc')})
            continue
        if status == 'channel_not_announced_yet' and m.get('announce_by'):
            by = _at(m['announce_by'])
            if by is not None and by <= now:
                problems.append({'match_key': key,
                                 'rule': 'the_read_window_opened_and_nothing_read_the_page',
                                 'channel_status': status,
                                 'announce_by': m['announce_by'],
                                 'hours_to_kickoff': m.get('hours_to_kickoff')})
    return problems


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    path = _path(argv)
    now = _now(argv)
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except Exception as exc:                       # noqa: BLE001
        print('::error::could not read the feed %s: %s' % (path, exc))
        return 3
    problems = check(doc, now)
    stamp = doc.get('generated_at_utc') or 'no stamp'
    if not problems:
        print('a failed read is not a pending announcement: 0 rows (feed %s, generated_at_utc %s, %d matches)'
              % (path, stamp, len(doc.get('matches') or [])))
        return 0
    print('a failed read is not a pending announcement: %d row(s) on a feed generated_at_utc %s'
          % (len(problems), stamp))
    for p in problems:
        print('  %s' % json.dumps(p, ensure_ascii=False, sort_keys=True))
    print('::error::%d row(s) carry a retry date nothing will honour; see the rows above' % len(problems))
    return 1


if __name__ == '__main__':
    sys.exit(main())

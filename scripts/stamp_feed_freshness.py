"""Say when the served feed was last looked at, even when looking found nothing new.

Owner 2026-12-19 (parent 14:39 EET): the served copy also has to say how old its SOURCE is, in the file the app
reads - not in a diagnostic nobody opens on a television. Measured that day: match_channels.json stood at
11:28:02Z for 70 minutes while every input was healthy, and nothing in the file could tell a reader whether the
channels behind it were 2 minutes old or 70. The block below is written on every run of this lane, so the number
ages with the file instead of freezing at the last real change:
  source_generated_utc  the newest build of the channels lane this file was built from
  source_age_minutes    how old that build was when this file was written
  channels_lane_stale   true past STALE_AFTER_MIN (20) - the ceiling the owner set
  stale_reason          the sentence a reader needs, with both numbers in it
  channels_unusable     true past UNUSABLE_AFTER_MIN (6 h) - past that the screen says the channels are
                        unavailable rather than showing yesterday's data as if it were today's

A version marker that moves only with the rows cannot answer "is this file fresh": a lane that ran and found the
same rows leaves the file byte-identical, so the marker stands still and a quiet file and a stale one look the
same. This writes `checked_at` on every run through the one writer, so the marker moves with it, and an old file
then means the lane did not run rather than that nothing changed.
"""
import datetime
import json
import os
import sys

import feed_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEEDS = ('match_channels.json',)
SOURCE = 'channels_freq_feed.json'
# Owner 2026-12-19 (parent 16:35 EET): the lane writes its feed in `pipeline/` and only some builds also leave a copy
# at the repo root. Reading the root alone found nothing and published `channels_lane_stale: true` on a file minutes
# old - a false alarm is worse than a missing field, because whoever reads it believes it. Both places are searched,
# and the one that answered is named in `source_path` so the reading can be checked.
SOURCE_CANDIDATES = ('channels_freq_feed.json', os.path.join('pipeline', 'channels_freq_feed.json'))
STALE_AFTER_MIN = 20
UNUSABLE_AFTER_MIN = 6 * 60


def _parse(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None


def staleness(now, source_generated_utc):
    """The age block written into the served file. Pure: (now, source stamp) -> dict."""
    generated = _parse(source_generated_utc)
    if generated is None:
        return {
            'source_generated_utc': None,
            'source_age_minutes': None,
            'channels_lane_stale': True,
            'stale_reason': 'no build of the channels lane names when it was made, so the age of this file cannot be '
                            'read from it; treat the channels as older than the %d-minute ceiling' % STALE_AFTER_MIN,
            'channels_unusable': False,
            'channels_unusable_reason': None,
        }
    age = int(round((now - generated).total_seconds() / 60.0))
    stale = age > STALE_AFTER_MIN
    unusable = age > UNUSABLE_AFTER_MIN
    reason = None
    if stale:
        reason = ('the channels lane\'s newest build is %d minutes old (built %s, this file written %s); the ceiling '
                  'is %d minutes' % (age, generated.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                     now.strftime('%Y-%m-%dT%H:%M:%SZ'), STALE_AFTER_MIN))
    return {
        'source_generated_utc': generated.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'source_age_minutes': age,
        'channels_lane_stale': stale,
        'stale_reason': reason,
        'channels_unusable': unusable,
        'channels_unusable_reason': (
            'the channels lane has not built anything for %d minutes, past the %d-hour limit; the channels on this '
            'file are not being read any more' % (age, UNUSABLE_AFTER_MIN // 60)) if unusable else None,
    }


def read_source(path=None):
    """(build stamp, repo-relative path that answered) for the channels lane feed, or (None, None).

    A path given explicitly is the only one read; otherwise every candidate is tried in order and the first that
    carries a stamp wins, so the answer says which file it came from.
    """
    candidates = (path,) if path else [os.path.join(ROOT, rel) for rel in SOURCE_CANDIDATES]
    for candidate in candidates:
        try:
            with open(candidate, encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        for key in ('content_generated_utc', 'generated_at_utc', 'generated_utc', 'feed_built_utc'):
            value = doc.get(key)
            if isinstance(value, str) and value.strip():
                try:
                    rel = os.path.relpath(candidate, ROOT).replace(os.sep, '/')
                except ValueError:
                    rel = candidate
                return value, rel
    return None, None


def source_generated_utc(path=None):
    """The newest build stamp of the channels lane this repo carries, or None."""
    return read_source(path)[0]


def stamp(path, checked_at=None, source_stamp=None, now=None):
    """Write `checked_at` and the source-age block on the feed at path; returns (changed, version marker)."""
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    when = now or datetime.datetime.now(datetime.timezone.utc)
    doc['checked_at'] = checked_at or feed_stamp.now_z()
    if source_stamp is None:
        source_stamp, source_path = read_source()
    else:
        source_path = None
    block = staleness(when, source_stamp)
    block['source_path'] = source_path
    doc.update(block)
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
    # 2026-12-18 (parent 23:26 EET): a round that asked nothing and a round that asked and read nothing are two
    # facts, and this guard read them as one. Measured on match-channels-file #473:
    # `pages=0 ok=0 refused=0 first_error=None` - nothing was due, the round requested no page, and the marker was
    # refused as if the source had failed. `pages_requested` says how many GETs the round attempted: zero requested
    # means the round had nothing to do and the marker may move on what the lane built; anything requested with
    # nothing read is the lie this guard exists for.
    requested = last.get('pages_requested')
    if not (last.get('pages') or 0):
        if requested == 0:
            return True, ('round %s requested no page - nothing was due, so it is not a failed read'
                          % last.get('at'))
        return False, ('the last round requested %s page(s) and read none' % requested
                       if requested else 'the last round read no page')
    return True, 'round %s read %s of %s page(s)' % (last.get('at'), last.get('pages'), requested if requested else '?')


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
        doc = json.load(open(path, encoding='utf-8'))
        print('%s: source age %s minutes, stale=%s, unusable=%s'
              % (name, doc.get('source_age_minutes'), doc.get('channels_lane_stale'), doc.get('channels_unusable')))
        if doc.get('stale_reason'):
            print('::warning::%s: %s' % (name, doc['stale_reason']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

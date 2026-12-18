#!/usr/bin/env python3
"""Say out loud when the channel layer is stale, and refuse only when it is too old to trust.

Why: channel_ys_layer.json sat stale from 01:35Z to 08:14Z on 2026-12-06 because the workflow that
refreshed it stopped firing, and nothing in the pipeline noticed - the publish kept going out with
whatever the layer last said. A stale footer is invisible to everyone; a log line is not.

Two stages, because a stale timestamp and a wrong channel are not the same thing:
  * older than --warn-hours (4): one loud warning line naming the age. The build carries on.
    A channel read four hours ago is still the channel; channels do not move during a match.
  * older than --max-hours (12, a full match day): exit 1. Past that the layer is not describing
    today and publishing from it is a guess.

Which stamp it reads, and why that is the whole point of this file:

  Owner 2026-12-15 13:00 Cairo (parent): the guard read the layer's `updated` field, which moves when the FILE is
  written, not when its source was read. On 2026-12-15 it passed step 6 of refresh-channels-30 at 10:00Z while the
  newest page read inside the layer was 27.0 hours old: the file was rewritten hourly and carried nothing new. A
  guard that measures a file write and calls it freshness is the defect it was written to catch. It reads the
  newest `matches[].fetched_at` now. `updated` is the fallback only when no row carries a readable read time, and
  the line says so, so a fallback can never be mistaken for a read.

Usage: channel_layer_guard.py [--warn-hours 4] [--max-hours 12] [--path channel_ys_layer.json]
"""
import datetime
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


STAMP_FORMAT = '%Y-%m-%dT%H:%M:%SZ'


def newest_read(doc):
    """The newest page read inside the layer, and where that number came from.

    `fetched_at` on a row is when the page behind it was read. `updated` is when this file was last written, which
    moves on a refresh that read nothing new, so it is a fallback and is labelled as one.
    """
    newest, count = '', 0
    for r in doc.get('matches') or []:
        if not isinstance(r, dict):
            continue
        raw = str(r.get('fetched_at') or '').strip()
        if not raw:
            continue
        try:
            datetime.datetime.strptime(raw, STAMP_FORMAT)
        except Exception:
            continue
        count += 1
        if raw > newest:
            newest = raw
    if newest:
        return newest, 'matches[].fetched_at over %d row(s)' % count, False
    return str(doc.get('updated') or ''), 'updated', True


def main(argv):
    warn_h = 4.0
    max_h = 12.0
    path = os.path.join(ROOT, 'channel_ys_layer.json')
    i = 1
    while i < len(argv):
        if argv[i] == '--warn-hours':
            i += 1
            warn_h = float(argv[i])
        elif argv[i] == '--max-hours':
            i += 1
            max_h = float(argv[i])
        elif argv[i] == '--path':
            i += 1
            path = argv[i]
        i += 1
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except OSError as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::CHANNELS LANE STALE: %s could not be read (%s) - the layer is not judged this run' % (path, e))
        return 3
    rows = len(doc.get('matches') or [])
    stamp_s, stamp_source, fell_back = newest_read(doc)
    try:
        stamp = datetime.datetime.strptime(stamp_s, STAMP_FORMAT)
    except Exception:
        print('::error::CHANNELS LANE STALE: %s carries no readable read time (%r from %s, updated %r), %d rows'
              % (path, stamp_s, stamp_source, doc.get('updated') or '', rows))
        return 1
    age_h = (datetime.datetime.utcnow() - stamp).total_seconds() / 3600.0
    print('channel_ys_layer.json source_read=%s (%s) rows=%d age=%.1f h (warn %.1f h, fail %.1f h)'
          % (stamp_s, stamp_source, rows, age_h, warn_h, max_h))
    if fell_back:
        print('::warning::CHANNELS LANE: no row in %s carries a fetched_at, so this age is the FILE WRITE time '
              '(%s), not a read. A fresh write over an unread layer reads green here.' % (path, stamp_s))
    if age_h > max_h:
        print('::error::CHANNELS LANE STALE: the layer is %.1f h old, past the %.1f h limit, so it is no longer '
              'describing today. Refusing to publish channels from it.' % (age_h, max_h))
        return 1
    if age_h > warn_h:
        print('::warning::CHANNELS LANE DID NOT RUN: the newest page read in channel_ys_layer.json is %.1f h old '
              '(last %s). Channels are '
              'being published from a layer that old - correct for a fixture that has not kicked off, but the '
              'refresh is not happening and that is the thing to fix.' % (age_h, stamp_s))
    else:
        print('CHANNELS LANE: layer is fresh (%.1f h since the newest page read), nothing to flag' % age_h)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

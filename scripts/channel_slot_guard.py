#!/usr/bin/env python3
"""Two different defects wear the same empty channel slot, and this names both - in two halves.

Owner 2026-12-16 19:49 Cairo (parent), split the same evening:

  1. A channel that WAS there and is gone. That is a regression, and it is refused BEFORE the publish:
     `lost_channels()` is called by `build_match_center.py` on the rows it is about to write, against the
     centre it read, and a non-empty answer stops the build - so `push.sh` is never reached.
  2. A row that has no channel at all, or whose only way to watch is an app. That is a fact about a fixture,
     not a fault in the build. It is printed AFTER the publish and the run carries on.

The split is measured off `channels[].kind`: `tv` against `app`. A row with neither is counted as `unknown_kind`
rather than being called either, because guessing is what this file exists to stop.

The owner's complaint that put «ثمانية» in the channel slot is the reason an app is never a channel: an app-only
row carries `channel_app`, and the card says «مفيش قناة — على <app>» instead of putting a platform in the slot.
"""
import argparse
import json
import os

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A fixture that was called off has no channel to carry, so losing one there is not a regression.
SETTLED_STATES = ('postponed', 'cancelled', 'canceled')


def _slot(r):
    return (str(r.get('channel_ar') or '').strip(), str(r.get('channel_app') or '').strip())


def lost_channels(rows, previous_rows):
    """Rows that carried a channel in the centre we read and carry none in the build we are about to publish.

    Compared by `match_key`, and only for rows present in both: a row that disappeared is a different question
    (the fixture went away), and this half exists to catch a fact being dropped, not a fixture being removed.
    """
    prev = {}
    for p in previous_rows or ():
        if isinstance(p, dict):
            prev[str(p.get('match_key') or '')] = p
    out = []
    for r in rows or ():
        if not isinstance(r, dict):
            continue
        p = prev.get(str(r.get('match_key') or ''))
        if not p:
            continue
        par, pap = _slot(p)
        if not (par or pap):
            continue
        if str(r.get('channel_state') or '').strip() in SETTLED_STATES:
            continue
        ar, ap = _slot(r)
        if not (ar or ap):
            out.append({'match_key': r.get('match_key'), 'home': r.get('home_ar'), 'away': r.get('away_ar'),
                        'was': par or pap, 'state': r.get('channel_state')})
    return out


def judge(rows):
    """The three shapes of an announced row with no `channel_ar`, named apart."""
    tv_pending, app_only, unknown = [], [], []
    for r in rows or ():
        if not isinstance(r, dict):
            continue
        if str(r.get('channel_state') or '') != 'announced':
            continue
        ar, ap = _slot(r)
        if ar:
            continue
        chans = [c for c in (r.get('channels') or []) if isinstance(c, dict)]
        tv = [c.get('name') for c in chans if str(c.get('kind') or '') == 'tv' and str(c.get('name') or '').strip()]
        app = [c.get('name') for c in chans if str(c.get('kind') or '') == 'app' and str(c.get('name') or '').strip()]
        entry = {'match_key': r.get('match_key'), 'home': r.get('home_ar'), 'away': r.get('away_ar'),
                 'channel_primary': r.get('channel_primary'), 'channel_app': ap, 'tv': tv, 'app': app}
        if tv:
            tv_pending.append(entry)
        elif app or ap:
            app_only.append(entry)
        else:
            unknown.append(entry)
    return tv_pending, app_only, unknown


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--previous', default=None, help='the centre this build replaced, for the lost-channel half')
    ap.add_argument('--mode', choices=('report', 'strict'), default='report')
    a = ap.parse_args(argv)
    with open(a.path, encoding='utf-8') as fh:
        doc = json.load(fh)
    rows = doc.get('matches') or []

    if a.previous:
        with open(a.previous, encoding='utf-8') as fh:
            prev = json.load(fh)
        lost = lost_channels(rows, prev.get('matches') or [])
    else:
        lost = []
    tv_pending, app_only, unknown = judge(rows)
    head = 'channel slot: '
    if a.previous:
        head += '%d lost a channel they had | ' % len(lost)
    print(head + '%d announced with no channel_ar (%d name a TV channel, %d app-only, %d of no known kind)'
          % (len(tv_pending) + len(app_only) + len(unknown), len(tv_pending), len(app_only), len(unknown)))
    for e in lost:
        print('::error::CHANNEL SLOT LOST: %s (%s x %s) carried %r and carries none now'
              % (e['match_key'], e['home'], e['away'], e['was']))
    for e in app_only:
        print('CHANNEL SLOT app_only: %s (%s x %s) - %s'
              % (e['match_key'], e['home'], e['away'], ', '.join(e['app']) or e['channel_app']))
    for e in unknown:
        print('::warning::CHANNEL SLOT: %s (%s x %s) is announced with no channel and no kind to judge it by'
              % (e['match_key'], e['home'], e['away']))
    if a.mode == 'strict':
        return 1 if lost else 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

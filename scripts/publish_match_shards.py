#!/usr/bin/env python3
"""One file per match, so a 1 GB television can open a match screen without downloading the season.

Owner 2026-12-15 02:00 Cairo: "match_events.json 6.8 ميجا مش هينفع يتحمّل على التلفزيون ... لازم ملف لكل ماتش".
Measured on the published files that night: one match's timeline is 14,348 bytes on average and 39,109 at its
largest, its lineup row 8,231 on average, and the two together 43,980 on average with a 63,343 worst case - before
momentum. The limit the owner set is 40 KB per file: a match whose shard would go over it keeps its timeline and its
lineup, and its momentum moves to `momentum/<name>.json`, because momentum is the last thing the screen needs.

What it writes, one row at a time:

  match_events/<name>.json   {schema, match_key, match, events[], momentum{...} or momentum_absent, lineups{...}}
  momentum/<name>.json       only when the shard without it would still be over the limit

`<name>` is the match key with the characters a filesystem and a URL will not take turned into underscores, the same
shape `lineups/` already uses: `2026-12-10|18:00|ys:101752|ys:101745` -> `2026_12_10_18_00_ys_101752_ys_101745`.

Nothing is invented: the timeline comes from match_events.json, the lineups and the ratings from
expected_lineups.json, and a side with no lineup is published as `null` with the state the row already carries. A
match with neither is not written at all, so a shard on disk is a match with something to show.
"""
import argparse
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENTS = os.path.join(ROOT, 'match_events.json')
LINEUPS = os.path.join(ROOT, 'expected_lineups.json')
OUT_EVENTS = os.path.join(ROOT, 'match_events')
OUT_MOMENTUM = os.path.join(ROOT, 'momentum')

MAX_BYTES = 40 * 1024

# 2026-12-16 (parent 01:47 Cairo): a fixture leaves expected_lineups.json when the match falls out of its window
# (that file carries today and tomorrow), and a shard rebuilt without one lost the keys the published shard carried.
# Seven 2026-12-14 shards each lost lineups_state, lineups_checked_at and lineups_reason_ar, and
# guard_content_not_lost.py refused every refresh-stats push over those 21 keys from run 840 to run 849 while
# match_stats.json stood still at 22:39:19Z.
#
# The keys stay; the values are this build's truth, not the old claim. Inheriting the published state would put
# "a lineup was read" over a match nothing is reading any more - a stamp moving above a stopped read. So the state
# says out_of_window, the reason says it in Arabic, and checked_at is the last REAL read (the published copy's),
# never the moment this file was written.
OUT_OF_WINDOW_STATE = 'out_of_window'
OUT_OF_WINDOW_REASON_AR = ('الماتش خرج من نافذة التشكيلات، ومفيش قراءة تشكيل جديدة؛ '
                           'آخر قراءة حقيقية كانت %s')
OUT_OF_WINDOW_NEVER_READ_AR = 'الماتش خرج من نافذة التشكيلات، ومفيش قراءة تشكيل مسجّلة عليه'
LINEUP_KEYS = ('lineups_state', 'lineups_checked_at', 'lineups_reason_ar')


def _page_of(events):
    """The page the events were read from, named once instead of on every event."""
    for e in events or []:
        for u in (e.get('source_urls') or []):
            if isinstance(u, dict) and u.get('url'):
                return u['url']
    return None


def _lean_events(events):
    """The events without the per-event `source_urls` array: the same page repeated 24 times is 3 KB of a 39 KB file.

    Measured on the largest shard, `2026-12-09|19:00|ys:8370|ys:8315`: 39,109 bytes with the array on every event,
    35,677 without it. The provenance is not dropped - the shard names its page once at the top, and the root
    match_events.json still carries the per-event record for anyone auditing it.
    """
    out = []
    for e in events or []:
        if isinstance(e, dict):
            out.append({k: v for k, v in e.items() if k != 'source_urls'})
        else:
            out.append(e)
    return out


def key_to_name(key):
    """The file name for a match key: no pipe, no colon, no spaces."""
    s = str(key or '').strip()
    s = re.sub(r'[^A-Za-z0-9]+', '_', s)
    return s.strip('_') + '.json'


def shard(row, fixture):
    """The one file a match screen reads: the timeline, the momentum, and both lineups with their ratings."""
    out = {
        'schema': 'match-shard/1',
        'match_key': row.get('match_key'),
        'match': {k: row.get(k) for k in ('competition_ar', 'home_name_ar', 'away_name_ar', 'kickoff_utc',
                                          'final_score', 'shootout', 'game_id_365') if k in row},
        'events': _lean_events(row.get('events') or []),
        'source_url': _page_of(row.get('events') or []),
        'lineups': None,
    }
    if fixture:
        out['lineups'] = {s: (fixture.get(s) or None) for s in ('home', 'away')}
        out['lineups_state'] = fixture.get('state')
        out['lineups_checked_at'] = fixture.get('checked_at')
        out['lineups_reason_ar'] = fixture.get('reason_ar')
    mom = row.get('momentum')
    out['momentum'] = mom if mom else {'state': 'not_in_source',
                                       'why': 'the page this match was read from carried no shot chart'}
    return out


def split(doc):
    """(shard, momentum or None): the shard with its momentum, and the momentum on its own when it must move out."""
    size = len(json.dumps(doc, ensure_ascii=False).encode())
    if size <= MAX_BYTES:
        return doc, None
    mom = doc.get('momentum')
    if not mom or not isinstance(mom, dict) or not mom.get('shots'):
        return doc, None
    lean = dict(doc)
    lean['momentum'] = {'state': 'published_separately',
                        'file': 'momentum/%s' % key_to_name(doc.get('match_key')),
                        'why': 'the whole file is over %d bytes with the momentum inside it' % MAX_BYTES}
    return lean, {'schema': 'match-momentum/1', 'match_key': doc.get('match_key'), 'momentum': mom}


def build(events_doc, lineups_doc):
    """{name: (shard, momentum_or_None)} for every match that has a timeline or a lineup."""
    fixtures = {f.get('match_key'): f for f in (lineups_doc or {}).get('fixtures') or []}
    out = {}
    for row in (events_doc or {}).get('matches') or []:
        if not isinstance(row, dict) or not row.get('match_key'):
            continue
        name = key_to_name(row['match_key'])
        out[name] = split(shard(row, fixtures.get(row['match_key'])))
    for key, fx in fixtures.items():
        name = key_to_name(key)
        if name in out or not (fx.get('home') or fx.get('away')):
            continue
        out[name] = split(shard({'match_key': key}, fx))
    return out


def keep_lineup_keys_saying_out_of_window(doc, out_events=OUT_EVENTS):
    """A match this build has no fixture for keeps the lineup keys the published shard carried, and says why.

    Only the keys are kept. `lineups` stays null: this build read no lineup for the match, and the lineup a reader
    can still show lives in lineups/<name>.json, which this lane does not touch.
    """
    if doc.get('lineups_state') is not None:
        return doc          # this build found a fixture: its own values stand
    path = os.path.join(out_events, key_to_name(doc.get('match_key')))
    old = None
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as fh:
                old = json.load(fh)
        except (OSError, ValueError):
            old = None
    if not isinstance(old, dict) or old.get('match_key') != doc.get('match_key'):
        return doc
    if not any(k in old for k in LINEUP_KEYS):
        return doc          # the published copy carried no lineup claim, so there is none to keep honest
    checked = old.get('lineups_checked_at')
    doc['lineups_state'] = OUT_OF_WINDOW_STATE
    doc['lineups_checked_at'] = checked
    doc['lineups_reason_ar'] = (OUT_OF_WINDOW_REASON_AR % checked) if checked else OUT_OF_WINDOW_NEVER_READ_AR
    return doc


def write(shards, out_events=OUT_EVENTS, out_momentum=OUT_MOMENTUM):
    """Write every shard, and remove a momentum file whose match no longer needs one."""
    for d in (out_events, out_momentum):
        os.makedirs(d, exist_ok=True)
    written = split_out = 0
    for name, (doc, mom) in shards.items():
        doc = keep_lineup_keys_saying_out_of_window(doc, out_events)
        with open(os.path.join(out_events, name), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)
        written += 1
        mp = os.path.join(out_momentum, name)
        if mom:
            with open(mp, 'w', encoding='utf-8') as fh:
                json.dump(mom, fh, ensure_ascii=False)
            split_out += 1
        elif os.path.exists(mp):
            os.remove(mp)
    return written, split_out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--events', default=EVENTS)
    ap.add_argument('--lineups', default=LINEUPS)
    ap.add_argument('--max-bytes', type=int, default=MAX_BYTES)
    a = ap.parse_args(argv)
    globals()['MAX_BYTES'] = a.max_bytes
    events_doc = json.load(open(a.events, encoding='utf-8')) if os.path.exists(a.events) else {}
    lineups_doc = json.load(open(a.lineups, encoding='utf-8')) if os.path.exists(a.lineups) else {}
    shards = build(events_doc, lineups_doc)
    sizes = [len(json.dumps(d, ensure_ascii=False).encode()) for d, _ in shards.values()]
    over = [n for n, (d, _) in shards.items() if len(json.dumps(d, ensure_ascii=False).encode()) > MAX_BYTES]
    print('shards: %d match file(s) | mean %d bytes | largest %d | over the %d limit: %d'
          % (len(shards), (sum(sizes) // len(sizes)) if sizes else 0, max(sizes) if sizes else 0,
             MAX_BYTES, len(over)))
    for n in over[:10]:
        print('::warning:: %s is still over %d bytes after the split' % (n, MAX_BYTES))
    if a.write:
        written, split_out = write(shards)
        print('written: %d shard(s) in match_events/ | %d momentum file(s) in momentum/' % (written, split_out))
    return 0


if __name__ == '__main__':
    sys.exit(main())

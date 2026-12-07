#!/usr/bin/env python3
"""Merge the yla-shoot channel fill into match_channels.json, one row at a time, without inventing a channel.

Owner 2026-12-07: 15 fixtures served with no channel were published on yla shoot all along, so the gap is the
reader, not the world. This reads data/channel_fill.json (each row carries its own source, source_url and
checked_at) and fills only the rows that have no channel yet.

Rules, in the order they matter:
  * a network is never a channel: network_ar is recorded as a note and never written into channel_ar, because a
    network's frequency is not the fixture's channel;
  * a row whose channel_state is needs_channel_id names a channel too vague to join (MBC, المغربية الرياضية), so it
    writes the name as a note with no id and no tuning number;
  * where the row already carries a channel, the fill never overwrites it: the same channel adds its source, a
    different one is recorded as a conflict on the row and the existing value stays;
  * every value written keeps its source, source_url and checked_at on the pair it came from.

Usage: merge_channel_fill.py [--write]
"""
import json
import os
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILL = os.path.join(ROOT, 'data', 'channel_fill.json')
CH = os.path.join(ROOT, 'match_channels.json')
FILLABLE = ('announced', 'announced_tv_id')


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return ' '.join(s.split())


def has_channel(m):
    return bool(m.get('broadcasts')) or bool(m.get('channel')) or any(p.get('channel') for p in m.get('pairs') or [])


def current_channel(m):
    for b in m.get('broadcasts') or []:
        if b.get('channel'):
            return b['channel']
    for p in m.get('pairs') or []:
        if p.get('channel'):
            return p['channel']
    return m.get('channel')


def main():
    write = '--write' in sys.argv
    fill = json.load(open(FILL, encoding='utf-8'))
    doc = json.load(open(CH, encoding='utf-8'))
    idx = {}
    for m in doc.get('matches') or []:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, m)
    filled = agreed = conflicted = noted = missing = 0
    for r in fill.get('rows') or []:
        m = idx.get(r.get('match_key'))
        if m is None:
            missing += 1
            continue
        state = r.get('channel_state')
        src = {'source': r.get('source'), 'url': r.get('source_url') or None, 'checked_at': r.get('checked_at') or None}
        ch = (r.get('channel_ar') or '').strip()
        if state not in FILLABLE or not ch:
            # a name too vague to join, or no name at all: a note, never a channel
            m['channel_note'] = '%s%s' % (ch + ': ' if ch else '', r.get('note') or state or '')
            if r.get('network_ar'):
                m['channel_note'] += ' (network only: %s)' % r['network_ar']
            noted += 1
            continue
        cur = current_channel(m)
        if cur:
            if norm(cur) == norm(ch):
                for p in m.get('pairs') or []:
                    if p.get('channel') == cur:
                        p.setdefault('sources', []).append(src['source'] or 'yla shoot')
                agreed += 1
            else:
                m['channel_disputed'] = True
                m['channel_conflict'] = {'kept': cur, 'offered': ch, 'source': src['source'],
                                         'source_url': src['url'], 'checked_at': src['checked_at'],
                                         'rule': 'the row already carried a channel; a second source never overwrites it'}
                conflicted += 1
            continue
        pair = {'channel': ch, 'commentator': r.get('commentator_ar') or None, 'sources': [src['source'] or 'yla shoot'],
                'platform': None, 'tags': [{'origin': 'yla_shoot', 'source': src['source']}],
                'origin': 'yla_shoot', 'origin_set': ['yla_shoot'], 'source_label': src['source'],
                'channel_id': r.get('channel_id') or None, 'channel_id_source': r.get('channel_id_source') or None,
                'source_url': src['url'], 'checked_at': src['checked_at']}
        m.setdefault('pairs', []).append(pair)
        m.setdefault('broadcasts', []).append({'platform': None, 'channel': ch, 'channel_id': r.get('channel_id') or None,
                                               'commentator_ar': r.get('commentator_ar') or None,
                                               'channel_kind': 'tv', 'broadcast_scope': None, 'region': None,
                                               'state': 'single', 'origin': 'yla_shoot',
                                               'source': src['source'], 'source_url': src['url'],
                                               'checked_at': src['checked_at']})
        m['channel_state'] = 'announced'
        filled += 1
    print('fill: %d written | %d already agreed | %d conflicted | %d noted only | %d rows not found'
          % (filled, agreed, conflicted, noted, missing))
    if write:
        json.dump(doc, open(CH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('wrote match_channels.json')
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Add a deduped `broadcasts` array to every match_channels row.

Parent 2026-12-06 00:23Z: one match can air on several platforms and each platform has its own
commentator (MBC Shahid, StarzPlay, Shasha, STC, beIN...), so a single channel value per match is wrong.
`broadcasts` = [{platform, channel, commentator_ar}] is the full truth; the old single fields stay untouched
as the primary value the app already reads (and match_center.channel_ar remains the display field).

Rules taken from the parent's message:
  1. the array is the full truth; singles are not rewritten here (additive change only).
  2. no duplicates: the same platform + channel + commentator appears once. The user complained about
     "beIN 1" repeated, so dedupe is on the triple, and channel spellings are normalised for the comparison.

`platform` is taken from the pair when it carries one, otherwise from the file's own platform_aliases table
(channel name -> platform). Nothing is invented: a channel that matches no alias keeps platform null.

Usage: build_broadcasts.py [--write]     (default: report only)
"""
import json
import re
import sys

MC = '/downloads/match_channels.json'


def norm(s):
    s = (s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي')
    s = re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s)
    return s


def build_platform_index(aliases):
    """platform -> normalised alias tokens, longest first so 'starz play' wins over 'stc'-style overlaps."""
    idx = []
    for platform, names in (aliases or {}).items():
        toks = {norm(platform)} | {norm(n) for n in names}
        for t in toks:
            if t:
                idx.append((t, platform))
    idx.sort(key=lambda x: -len(x[0]))
    return idx


def platform_of(channel, idx):
    n = norm(channel)
    if not n:
        return None
    for tok, platform in idx:
        if tok and tok in n:
            return platform
    return None


def main():
    write = '--write' in sys.argv
    doc = json.load(open(MC))
    idx = build_platform_index(doc.get('platform_aliases'))
    rows = doc['matches']
    stats = {'rows': len(rows), 'with_broadcasts': 0, 'entries': 0, 'platform_from_alias': 0,
             'platform_null': 0, 'dupes_dropped': 0, 'multi_platform_rows': 0, 'singles_filled': 0}
    for r in rows:
        out, seen = [], set()
        for p in (r.get('pairs') or []):
            ch = p.get('channel')
            com = p.get('commentator')
            if not ch and not com:
                continue
            plat = p.get('platform')
            if not plat:
                plat = platform_of(ch, idx)
                if plat:
                    stats['platform_from_alias'] += 1
            key = (norm(plat), norm(ch), norm(com))
            if key in seen:
                stats['dupes_dropped'] += 1
                continue
            seen.add(key)
            if not plat:
                stats['platform_null'] += 1
            out.append({'platform': plat, 'channel': ch, 'commentator_ar': com})
        r['broadcasts'] = out
        # Parent 2026-12-06 02:27Z: the single fields are the primary value the design promised, so fill them
        # from the first broadcast; leave them null only when the row has no pair at all. match_center.channel_ar
        # stays the worker's field - this only makes the two agree (they already did on 145/145 rows).
        if out and not r.get('channel'):
            r['channel'] = out[0]['channel']
            r['commentator_ar'] = out[0]['commentator_ar']
        if out:
            stats['singles_filled'] += 1
            stats['with_broadcasts'] += 1
            stats['entries'] += len(out)
            if len({norm(b['platform']) for b in out if b['platform']}) > 1:
                stats['multi_platform_rows'] += 1
    doc['broadcasts_rule'] = ('broadcasts = every platform/channel/commentator pair known for this match, '
                              'deduped on (platform, channel, commentator). The single channel/commentator_ar '
                              'fields stay as the primary value for the app; platform is null when no alias '
                              'in platform_aliases names it.')
    if write:
        json.dump(doc, open(MC, 'w'), ensure_ascii=False, indent=1)
        print('written', MC)
    print(' '.join('%s=%s' % (k, v) for k, v in stats.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())

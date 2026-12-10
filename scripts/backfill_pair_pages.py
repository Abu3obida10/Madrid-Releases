#!/usr/bin/env python3
"""Put the page a name was already read from onto the pair that carries that name.

2026-12-10 04:12 Cairo: p13 stopped the three writers from producing a name with no page. It does
not touch the past, and the past is most of the gap: the ys lane only writes a pair when the row does not already
carry that channel, so the pairs written on earlier cycles keep `sources: ['ysscores']` and nothing else while
`channel_ys_layer.json` holds the `url` and `fetched_at` of the read that produced them. Copying those two fields
onto the pair is not inventing evidence - it is recovering evidence that was dropped, from the read that made the
name.

What is NOT read here, and why: `pipeline/commentator_urls.json` carries a `best` URL per fixture, but `best` is a
heuristic's pick, not a read. Writing it as the page would say "this name came from here" when nobody knows that.
A candidate becomes evidence only when a reader opens it and records the time.

Rules, in the order they matter:
  * the page and the moment come from the layer row and nowhere else; a row without both is skipped, not filled;
  * the name on the pair must be the name on the layer row, and the channel must be the channel the layer row
    named - the page printed both, and it is evidence for the pair that carries both;
  * only an empty page is filled. A pair that already carries one is counted and left alone: a pair with a page
    has a witness, and a second witness does not replace the first;
  * nothing is written when nothing would change, and a run that cannot find its input files refuses instead of
    reporting a clean zero.

Usage: backfill_pair_pages.py [--write] [--layer channel_ys_layer.json] [--channels match_channels.json]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')


def fold(s):
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', (s or '').lower())


def index(doc):
    out = {}
    for m in doc.get('matches') or []:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                out.setdefault(k, m)
    return out


def run(layer, channels):
    """Returns (rows changed, counts). No file is written here: the caller decides."""
    counts = {'filled': 0, 'kept_existing': 0, 'no_pair': 0, 'other_channel': 0, 'no_page_on_the_read': 0,
              'rows_changed': 0}
    idx = index(channels)
    for r in layer.get('matches') or []:
        name, ch = fold(r.get('commentator')), fold(r.get('channel'))
        url, at = r.get('url'), r.get('fetched_at')
        if not name or not ch:
            continue
        if not (url and at):
            counts['no_page_on_the_read'] += 1
            continue
        m = idx.get(r.get('match_key'))
        if m is None:
            counts['no_pair'] += 1
            continue
        hit, named_elsewhere = None, False
        for p in m.get('pairs') or []:
            if fold(p.get('commentator')) != name:
                continue
            if fold(p.get('channel')) != ch:
                named_elsewhere = True
                continue
            hit = p
            break
        if hit is None:
            counts['other_channel' if named_elsewhere else 'no_pair'] += 1
            continue
        if hit.get('source_url'):
            counts['kept_existing'] += 1
            continue
        hit['source_url'] = url
        hit['checked_at'] = at
        hit['commentator_read_at_utc'] = at
        counts['filled'] += 1
        counts['rows_changed'] += 1
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--layer', default=LAYER)
    ap.add_argument('--channels', default=CHANNELS)
    a = ap.parse_args()
    for path in (a.layer, a.channels):
        if not os.path.exists(path):
            print('refusing: %s is not here. A backfill with no layer row would report a clean zero and mean '
                  'nothing.' % path)
            return 2
    layer = json.load(open(a.layer, encoding='utf-8'))
    channels = json.load(open(a.channels, encoding='utf-8'))
    if not (layer.get('matches') and channels.get('matches')):
        print('refusing: %s has %d rows and %s has %d - a backfill over nothing is not a measurement.'
              % (a.layer, len(layer.get('matches') or []), a.channels, len(channels.get('matches') or [])))
        return 2
    counts = run(layer, channels)
    print('backfill: %d pairs given the page they were read from | %d already had one | %d no pair on the row | '
          '%d the layer names another channel | %d layer rows carry no page'
          % (counts['filled'], counts['kept_existing'], counts['no_pair'], counts['other_channel'],
             counts['no_page_on_the_read']))
    if a.write and counts['filled']:
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import feed_stamp
        changed, stamp = feed_stamp.save_feed(a.channels, channels, scope={'merged': False, 'by': 'backfill_pair_pages'})
        print('wrote %s, version marker %s (%s)'
              % (os.path.basename(a.channels), stamp, 'moved' if changed else 'unchanged'))
    return 0


if __name__ == '__main__':
    sys.exit(main())

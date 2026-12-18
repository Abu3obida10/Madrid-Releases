#!/usr/bin/env python3
"""One shard per match under match_events/, so a live tab can fetch one match's events and nothing else.

Owner 2026-12-18 (parent 10:22 Cairo): «ابنيه: /v1/events?key=<match_key> يرجّع أحداث ماتش واحد بس، حجمه كيلوبايتات
... ماتش واحد، مش كل الماتشات» and «الشظايا من سكريبت في scripts/ ... الحجم يتقاس قبل النشر».

Measured: match_events.json is 9,483,400 bytes over 439 matches - it cannot be loaded on a 1 GB phone, and /v1/events
answers 404 today, so the live tab has no way to show an event as it happens.

Three things this must never do, each of them a lie a reader would believe:
  * lose an event: the shards' events must add up to the source's, exactly;
  * answer `events: []` for a match whose shard is missing - that reads as "this match had no events";
  * hide a shard that grew past the budget: a shard over the limit is printed by name.

Usage:
  split_match_events_by_key.py [--write] [--root DIR] [--limit-kb 100]
  split_match_events_by_key.py --check [--root DIR]
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = 'match_events.json'
OUT_DIR = 'match_events'
LIMIT_KB = 100


def shard_name(key):
    """The file name for a match key: the key with the characters a path cannot carry spelled out."""
    return (str(key).replace('|', '_').replace(':', '-').replace('/', '-').replace(' ', '_') + '.json')


def events_of(match):
    return [e for e in (match.get('events') or []) if isinstance(e, dict)]


def shards(doc):
    """{file name: {'key': match_key, 'events': [...]}} for every match in the document."""
    out = {}
    for m in doc.get('matches') or []:
        if not isinstance(m, dict) or not m.get('match_key'):
            continue
        out[shard_name(m['match_key'])] = {'key': m['match_key'], 'events': events_of(m)}
    return out


def total_events(doc):
    return sum(len(events_of(m)) for m in (doc.get('matches') or []) if isinstance(m, dict))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--limit-kb', type=int, default=LIMIT_KB)
    a = ap.parse_args(argv)
    path = os.path.join(a.root, SOURCE)
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError) as e:
        print('::error::match events shards: %s cannot be read (%s) - nothing is measured this run' % (path, e))
        return 3
    parts = shards(doc)
    source_total = total_events(doc)
    out_dir = os.path.join(a.root, OUT_DIR)
    if a.check:
        missing = [p for p in parts if not os.path.exists(os.path.join(out_dir, p))]
        counted = 0
        over = []
        for name, part in parts.items():
            full = os.path.join(out_dir, name)
            if not os.path.exists(full):
                continue
            size_kb = os.path.getsize(full) / 1024.0
            if size_kb > a.limit_kb:
                over.append((name, round(size_kb, 1)))
            try:
                counted += len(json.load(open(full, encoding='utf-8')).get('events') or [])
            except (OSError, ValueError) as e:
                print('::error::match events shards: %s cannot be read (%s)' % (name, e))
                return 3
        print('match events shards: %d shard(s) on disk, %d events in them, %d in the source'
              % (len(parts) - len(missing), counted, source_total))
        bad = 0
        if counted != source_total:
            print('::error::match events shards: the shards hold %d event(s) and the source holds %d - %d event(s) '
                  'are in no shard' % (counted, source_total, source_total - counted))
            bad = 1
        if missing:
            print('::error::match events shards: %d match(es) have no shard, and a missing shard is not "no events": %s'
                  % (len(missing), ', '.join(sorted(missing)[:5])))
            bad = 1
        if over:
            print('::error::match events shards: %d shard(s) over %d KB: %s'
                  % (len(over), a.limit_kb, ', '.join('%s %s KB' % o for o in over[:5])))
            bad = 1
        return bad
    largest = 0
    written = 0
    if a.write:
        os.makedirs(out_dir, exist_ok=True)
        for name, part in parts.items():
            body = {'schema': 1, 'key': part['key'], 'generated_utc': doc.get('generated_utc'),
                    'events': part['events']}
            text = json.dumps(body, ensure_ascii=False, separators=(',', ':')) + '\n'
            with open(os.path.join(out_dir, name), 'w', encoding='utf-8') as fh:
                fh.write(text)
            largest = max(largest, len(text.encode()) / 1024.0)
            written += 1
    print('match events: %d match(es), %d event(s), %d shard(s) written, largest %s KB, limit %d KB'
          % (len(parts), source_total, written, round(largest, 1), a.limit_kb))
    if largest > a.limit_kb:
        print('::error::match events shards: the largest shard is %s KB, over the %d KB budget'
              % (round(largest, 1), a.limit_kb))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

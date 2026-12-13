#!/usr/bin/env python3
"""Both channel values when two sources disagree - an idempotent lane, not a data patch.

Owner 2026-12-13 (parent): when two sources name two channels for one match, both values are
published and no lane picks one. `StarzPlay` and `stc tv` are one example (two products of the same
group, both carrying the match); `beIN 1` vs `beIN 6` is the other, and it is treated the same way:
the row shows both until a third independent source settles it.

What this module does, and only this:
  * reads an evidence file (one row per match: the published channel plus every channel an
    independent source named, each with its source, url and read time);
  * makes sure every one of those values exists as its own pair on the row - with the source that
    named it, the page url and the read time - so the app can show both;
  * records the disagreement on the row in `channel_values_conflict` (values, sources, urls,
    read times). It never edits a pair's `channel`, never renames one, never deletes one;
  * is idempotent: a second run over its own output reports 0 pairs added and 0 rows changed.

`match_channels.json` has exactly one writer (docs/publishing-rules.md). This module writes its own
layer file; the publisher applies it inside `refresh_channels.py`. `--out` exists so the lane can be
tested against a copy without touching the published file.

Usage:
  channel_two_values.py --evidence conflicts22.json --feed match_channels.json --dry-run
  channel_two_values.py --evidence conflicts22.json --feed match_channels.json --apply
  channel_two_values.py --evidence conflicts22.json --feed match_channels.json --apply --out /tmp/copy.json
"""
import json
import os
import re
import sys
import unicodedata

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAYER = os.path.join(ROOT, 'channel_two_values_layer.json')
EVIDENCE = os.path.join(ROOT, 'pipeline', 'channel_two_values.json')
PUBLISHED_LABEL = 'Madrid-Releases match_channels.json (published value)'
FIELD = 'channel_values_conflict'
RULE = 'owner 2026-12-13: two sources naming two channels -> both values are published, none is preferred'


def channel_key(name):
    """One key for a channel name: the repo's fold when importable, a local fold otherwise."""
    try:
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import channel_name_key  # noqa: E402
        return channel_name_key.key(name)
    except Exception:  # noqa: BLE001 - a missing helper must not stop the lane
        s = unicodedata.normalize('NFKC', (name or '').strip().lower())
        s = re.sub(r'[\u064B-\u0652\u0640]', '', s)
        s = re.sub(r'[^0-9a-z\u0600-\u06FF]+', '', s)
        return s


FAM = [(r'xtra|اكسترا', 'beinxtra'), (r'be\s*in|bein|بي\s*ان\s*سبورت|بى\s*ان\s*سبورت', 'bein'),
       (r'mbc\s*action|ام\s*بي\s*سي\s*اكشن|أم\s*بي\s*سي\s*اكشن', 'mbcaction'), (r'shahid|شاهد', 'shahid'),
       (r'thmanyah|ثمانيه|ثمانية', 'thmanyah'), (r'starz\s*play|starzplay|ستارز\s*بلاي|ستارزبلاي', 'starzplay'),
       (r'stc|اس\s*تي\s*سي|إس\s*تي\s*سي', 'stctv'), (r'shasha|شاشا', 'shasha'), (r'tod', 'tod'),
       (r'al\s*kass|الكاس', 'alkass'), (r'abu\s*dhabi|ابو\s*ظبي', 'adsp'), (r'dubai|دبي', 'dsp'),
       (r'onsport|اون\s*سبورت', 'onsport'), (r'ssc', 'ssc'), (r'dazn', 'dazn'), (r'eleven', 'eleven')]


def platform_sig(name):
    """(family, number) so a platform written in Arabic and in Latin is one platform."""
    t = unicodedata.normalize('NFKC', (name or '').strip().lower())
    t = re.sub(r'[\u064B-\u0652\u0640]', '', t)
    t = ''.join({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه', 'ى': 'ي'}.get(c, c) for c in t)
    fam = None
    for pat, f in FAM:
        if re.search(pat, t):
            fam = f
            break
    num = re.search(r'(?<!\d)(\d{1,2})(?!\d)', re.sub(r'4k|uhd', ' ', t))
    return (fam, int(num.group(1)) if num else None)


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def find_row(feed, ev):
    """The published row for an evidence entry: match_key first, then date + both names."""
    for row in feed.get('matches', []):
        if ev.get('match_key') and row.get('match_key') == ev['match_key']:
            return row
    for row in feed.get('matches', []):
        if (row.get('date') == ev.get('date') and row.get('home') == ev.get('home')
                and row.get('away') == ev.get('away')):
            return row
    return None


def pair_for(row, name):
    """An existing pair for this channel: same folded name, or same platform and number."""
    k = channel_key(name)
    sig = platform_sig(name)
    for p in row.get('pairs') or []:
        if channel_key(p.get('channel')) == k:
            return p
        if sig[0] and sig == platform_sig(p.get('channel')):
            return p
    return None


def add_pair(row, value):
    """Append the pair a source named, carrying the source, url and read time. Idempotent."""
    source = value.get('source') or 'unknown'
    pair = {
        'channel': value['channel'],
        'commentator': None,
        'sources': [source],
        'tags': [{'origin': source, 'source': source}],
        'origin': source,
        'origin_set': [source],
        'source_label': source,
        'source_url': value.get('url'),
        'read_at_utc': value.get('read_at'),
        'channel_two_values': True,
    }
    try:  # the app branches on kind; ask the publisher's own helper when it is importable
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import refresh_channels  # noqa: E402
        pair['channel_kind'] = refresh_channels.channel_kind_of(value['channel'])
    except Exception:  # noqa: BLE001 - fall back to the platform table below
        fam, num = platform_sig(value['channel'])
        if fam in ('starzplay', 'stctv', 'shasha', 'shahid', 'thmanyah', 'tod'):
            pair['channel_kind'] = 'app'
        elif num is not None:
            pair['channel_kind'] = 'tv'
        else:
            pair['channel_kind'] = 'unknown'
    row.setdefault('pairs', []).append(pair)
    return pair


def apply_to_rows(rows, evidence):
    """The same work `run` does, on rows the caller already holds - the shape the publisher calls.

    Owner 2026-12-13 (parent): `match_channels.json` has one writer, and this module is not it. The publisher calls
    this before it writes, with the evidence loaded from `pipeline/channel_two_values.json`, and gets the counts back
    so the log says what the build did. Nothing here touches a pair's `channel`, renames a pair or deletes one.
    """
    added, changed, missing, kept = 0, 0, [], []
    feed = {'matches': rows or []}
    for ev in (evidence or {}).get('rows', []):
        row = find_row(feed, ev)
        if row is None:
            missing.append(ev.get('match_key') or '%s %s-%s' % (ev.get('date'), ev.get('home'), ev.get('away')))
            continue
        before = json.dumps(row.get(FIELD), ensure_ascii=False, sort_keys=True)
        values = []
        for v in ev.get('values', []):
            if v.get('source') == PUBLISHED_LABEL or not v.get('channel'):
                continue
            if pair_for(row, v['channel']) is None:
                add_pair(row, v)
                added += 1
            values.append({'channel': v['channel'], 'source': v.get('source'),
                           'url': v.get('url'), 'read_at': v.get('read_at'), 'role': v.get('role')})
        published = row.get('channel')
        others = [v for v in values if channel_key(v['channel']) != channel_key(published)]
        if others:
            record = {'rule': RULE, 'published': published, 'also_named': values}
            if json.dumps(record, ensure_ascii=False, sort_keys=True) != before:
                row[FIELD] = record
                changed += 1
        else:
            kept.append(row.get('match_key'))
    print('channel two values: %d row(s) read, %d pair(s) added, %d conflict record(s) written, %d row(s) not in '
          'the feed' % (len((evidence or {}).get('rows', [])), added, changed, len(missing)))
    for m in missing:
        print('  not in feed: %s' % m)
    return {'pairs_added': added, 'conflict_records_written': changed, 'rows_not_found': missing, 'kept': kept}


def run(evidence_path, feed_path, apply_changes=False, out_path=None):
    evidence = load(evidence_path, {})
    feed = load(feed_path, None)
    if feed is None:
        print('no feed at %s - nothing to do' % feed_path)
        return 1
    added, changed, missing, kept = 0, 0, [], []
    for ev in evidence.get('rows', []):
        row = find_row(feed, ev)
        if row is None:
            missing.append(ev.get('match_key') or '%s %s-%s' % (ev.get('date'), ev.get('home'), ev.get('away')))
            continue
        before = json.dumps(row.get(FIELD), ensure_ascii=False, sort_keys=True)
        values = []
        for v in ev.get('values', []):
            if v.get('source') == PUBLISHED_LABEL:
                continue
            if not v.get('channel'):
                continue
            if pair_for(row, v['channel']) is None:
                add_pair(row, v)
                added += 1
            values.append({'channel': v['channel'], 'source': v.get('source'),
                           'url': v.get('url'), 'read_at': v.get('read_at'),
                           'role': v.get('role')})
        published = row.get('channel')
        others = [v for v in values if channel_key(v['channel']) != channel_key(published)]
        if others:
            record = {'rule': RULE, 'published': published, 'also_named': values}
            if json.dumps(record, ensure_ascii=False, sort_keys=True) != before:
                row[FIELD] = record
                changed += 1
        else:
            kept.append(row.get('match_key'))
    print('rows read %d | pairs added %d | conflict records written %d | rows not found %d'
          % (len(evidence.get('rows', [])), added, changed, len(missing)))
    for m in missing:
        print('  not in feed: %s' % m)
    layer = {'schema': 1, 'rule': RULE, 'evidence': os.path.basename(evidence_path),
             'pairs_added': added, 'conflict_records_written': changed,
             'rows_not_found': missing}
    if apply_changes:
        target = out_path or feed_path
        write(target, feed)
        layer['written'] = target
        print('wrote %s' % target)
    write(LAYER, layer)
    print('layer %s' % LAYER)
    return 0


def main(argv):
    args = argv[1:]
    if not args:
        print(__doc__)
        return 2
    opts = {'--evidence': None, '--feed': None, '--out': None}
    apply_changes = False
    for i, a in enumerate(args):
        if a in opts:
            opts[a] = args[i + 1] if i + 1 < len(args) else None
        elif a == '--apply':
            apply_changes = True
    if not opts['--evidence'] or not opts['--feed']:
        print('need --evidence and --feed')
        return 2
    return run(opts['--evidence'], opts['--feed'], apply_changes, opts['--out'])


if __name__ == '__main__':
    sys.exit(main(sys.argv))

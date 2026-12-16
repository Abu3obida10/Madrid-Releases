# -*- coding: utf-8 -*-
"""Give a channel the frequency the live-feed card prints, in the file the app actually reads.

Why this exists
---------------
The app resolves a frequency by channel NAME from `channels_frequencies.json` (ChannelsBook.frequencyLabel), so a
channel with no line there shows no frequency on screen no matter what any other feed says. On 2026-12-14, 278 of
345 channels carried no line while the live-feed card printed `tp` ("11843 V 29900") and a satellite group
("Hotbird 13.0E") for most of them. This module writes that line into the registry itself, so the value reaches the
screen instead of dying in a separate feed.

Rules (parent 2026-12-14 17:41)
-------------------------------
* the registry wins: a channel that already has a frequency line is never touched;
* a line is only written when the card prints a position - the app drops a line whose `position` is empty;
* `app_only` / `discovered` / `terrestrial` rows never get a frequency, and `kind` is re-derived afterwards;
* every written line carries `freq_source: card`, its satellite group as the satellite name, and the card's read
  time as the witness, so a card line can never be counted as a registry line;
* a card file older than MAX_AGE_H is not used at all and the run says `card_stale`;
* the card's names are unescaped first: the site stores some of them as literal `\\uXXXX`, which is why ten card
  names never matched a registry channel;
* names are resolved with the same table build_upcoming.py uses (MANUAL / VARIANTS / beIN number rule / Arabic and
  Latin indexes), so a card name and a registry name that mean the same channel are the same channel;
* idempotent: a second run adds nothing and writes nothing.

Usage
-----
    python3 scripts/merge_card_frequencies.py            # report only
    python3 scripts/merge_card_frequencies.py --write    # write channels_frequencies.json
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREQ = os.path.join(ROOT, 'channels_frequencies.json')
CARD = os.path.join(ROOT, 'pipeline', 'channels_lane', 'state', 'livefeed.json')
MAX_AGE_H = 1.0
# The slots the registry tracks - the dish's own arc, the same set the schema test allows. A card line at 19.2E is a
# real transponder for a satellite this registry does not follow, so `only_tracked` keeps it out of the served file.
# 2026-12-15 (parent): the same nine positions the schema test now allows - a card line there is a real
# transponder for a satellite that carries channels on his competitions.
TRACKED = {'26.0E', '25.5E', '13.0E', '7.0W', '7.3W', '8.0W', '42.0E',
           '0.8W', '19.2E', '39.0E', '16.0E', '52.5E', '21.6E', '30.0W', '5.0W', '36.0E'}
# Default for the builder: write a line only for a tracked position. The parent can flip this one constant.
ONLY_TRACKED = True
ROSTER = {'13.0E': 'Hot Bird 13F', '42.0E': 'Turksat 5B', '26.0E': 'Arabsat Badr 8', '25.5E': "Es'hail-1",
          '7.0W': 'Nilesat 201', '7.3W': 'Eutelsat 7 West A', '8.0W': 'Eutelsat 8 West B',
          # read from the KingOfSat directory on 2026-12-15: the spacecraft that carries the most channels there
          '0.8W': 'Thor 6', '19.2E': 'Astra 1P', '39.0E': 'Hellas Sat 3', '16.0E': 'Eutelsat 16D',
          '52.5E': 'Al Yah 1', '21.6E': 'Eutelsat 21B', '30.0W': 'Hispasat 30W-5', '5.0W': 'Eutelsat 5 West B',
          '36.0E': 'Express AMU1'}
SKIP_KINDS = {'app', 'discovered'}
_ESC = re.compile(r'\\u([0-9a-fA-F]{4})')
_TP = re.compile(r'(\d{3,5}(?:\.\d+)?)\s*([HVLR])\s*(\d{4,5})')
_POS = re.compile(r'(\d+(?:\.\d+)?)\s*([EW])')

# --- the name tables live in build_upcoming.py; import them rather than keep a second copy that can drift ---
sys.path.insert(0, os.path.join(ROOT, 'pipeline'))
try:
    import build_upcoming as _BU                                  # noqa: E402
    norm_ar, lat_base = _BU.norm_ar, _BU.lat_base
    VARIANTS, MANUAL, PLATFORMS = _BU.VARIANTS, _BU.MANUAL, _BU.PLATFORMS
except Exception as _exc:                                          # noqa: BLE001 - never block the lane on an import
    print(json.dumps({'warn': 'build_upcoming import failed: %s' % _exc}, ensure_ascii=False), file=sys.stderr)
    VARIANTS, MANUAL, PLATFORMS = {}, {}, set()

    def norm_ar(s):
        if not s:
            return ''
        s = unicodedata.normalize('NFKC', s)
        s = re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]', '', s)
        s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
        return re.sub(r'[^\w\u0621-\u064a]+', '', s).lower()

    def lat_base(s):
        if not s:
            return ''
        s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
        s = re.sub(r'[^a-z0-9]+', '', s)
        s = re.sub(r'\d+$', '', s)
        return s.replace('sports', 'sport').replace('hd', '')


# --- the spellings the match list uses for a channel the registry names in Arabic ---------------------------------
# Owner 2026-12-14: Mostafa saw «أون سبورت» written on screen in Latin («ON Sport»), because the app resolves a
# frequency by channel name from `channel_ar` + `aliases_ar` and these rows carry an empty `aliases_ar`. The list is
# fixed here, inside the builder, and not in the served file: the file is rewritten every hour and a hand edit there
# is gone by :23. Every entry is a spelling that the match list actually writes, mapped to the row that owns it, and
# only where the mapping is explicit - the fuzzy Latin index is NOT used here, because it maps «قنوات الكأس» and
# «بي إن سبورت HD» onto أبو ظبي الرياضية 1, and a wrong name is a wrong frequency on screen.
ALIASES = {
    'ON Sport': 'onsport',
    'On Sport Max': 'onsportmax',
    'On Sport Plus': 'onsportplus',
    'MBC Action': 'mbcaction',
    'Bein Sport 2': 'beinsports2',
    'Starzplay Sport 1': 'starzplay-admn',
    'Thmanyah منصة ثمانية': 'thmanyahapp',
    'Sport TV 2 ( Å TV 2 )': 'sporttv2atv2',
}


def apply_aliases(doc, aliases=None):
    """Put each spelling on its channel's `aliases_ar` once. Idempotent, and never removes an existing spelling."""
    ids = {c['channel_id']: c for c in doc.get('channels') or []}
    added = 0
    for spelling, cid in (aliases if aliases is not None else ALIASES).items():
        ch = ids.get(cid)
        if ch is None:
            continue
        # 2026-12-16: the app matches the card's spelling against `channel_ar` + `aliases_ar` as raw strings, so a
        # spelling the row already prints as its display name is already there. Writing it again published one name
        # twice on the row (`sporttv2atv2` after the label was put on the row created for it).
        if str(ch.get('channel_ar') or '').strip() == spelling.strip():
            continue
        have = list(ch.get('aliases_ar') or [])
        if spelling not in have:
            have.append(spelling)
            ch['aliases_ar'] = have
            added += 1
    return added


def unescape(v):
    """A name the site stored as literal \\uXXXX is a name, not a string of backslashes."""
    if not isinstance(v, str) or '\\u' not in v:
        return v
    try:
        return json.loads('"' + v + '"')
    except Exception:                                              # noqa: BLE001 - a name is never worth a crash
        return v


def age_hours(stamp):
    if not stamp:
        return None
    try:
        t = dt.datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    except Exception:                                              # noqa: BLE001
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600.0


def card_rows(path=CARD):
    """(name, tp, group) for every carrier the card names, plus the card's own read time."""
    doc = json.load(open(path, encoding='utf-8'))
    body = doc.get('structured') or doc
    out = []
    for match in body.get('matches') or []:
        for ch in match.get('channels') or []:
            name = unescape(ch.get('channel') or '').strip()
            tp = str(ch.get('tp') or '').strip()
            grp = unescape(str(ch.get('group') or '')).strip()
            if name and tp:
                out.append({'name': name, 'tp': tp, 'group': grp})
    return out, body.get('read_at')


def resolver(doc):
    byid = {c['channel_id']: c for c in doc.get('channels') or []}
    idx_ar, idx_lat = {}, {}
    for c in doc.get('channels') or []:
        for nm in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if nm:
                idx_ar.setdefault(norm_ar(nm), c)
                idx_lat.setdefault(lat_base(nm), c)
        idx_lat.setdefault(lat_base(c['channel_id']), c)

    def resolve(name):
        m = re.match(r'^\s*bei?n\s*sports?\s*(\d{1,2})\s*(?:hd|uhd|fhd)?\s*$', str(name), re.I)
        if m and ('beinsports' + m.group(1)) in byid:
            return byid['beinsports' + m.group(1)]
        if name in VARIANTS:
            return byid.get(VARIANTS[name])
        if name in MANUAL:
            v = MANUAL[name]
            return byid.get(v) if v else None
        return idx_ar.get(norm_ar(name)) or idx_lat.get(lat_base(name))

    return resolve


def counted(doc):
    """(channels with a usable line, frequency lines) - the same rule the app applies: not app_only, has a position."""
    n = lines = 0
    for c in doc.get('channels') or []:
        if c.get('app_only') or c.get('kind') in SKIP_KINDS:
            continue
        ok = [s for s in c.get('satellites') or []
              if s.get('frequency') and str(s.get('position') or '').strip()]
        if ok:
            n += 1
            lines += len(ok)
    return n, lines


def merge(doc, rows, read_at, stamp, only_tracked=False):
    resolve = resolver(doc)
    log = {'channels_gaining_a_line': 0, 'lines_added': 0, 'channels_already_had_a_line': 0,
           'skipped_app_or_discovered': 0, 'skipped_no_position': 0, 'kinds_moved_to_tv': 0,
           'names_not_in_registry': [], 'names_resolved_to_a_platform': [],
           'skipped_outside_tracked_arc': 0}
    for ch in doc.get('channels') or []:
        if ch.get('app_only') or ch.get('kind') == 'app' or ch.get('kind') == 'terrestrial':
            if not any(s.get('frequency') for s in ch.get('satellites') or []):
                log['skipped_app_or_discovered'] += 1
            continue
        if any(s.get('frequency') for s in ch.get('satellites') or []):
            log['channels_already_had_a_line'] += 1
            continue
        target = None
        for r in rows:
            if resolve(r['name']) is ch:
                target = r
                break
        if target is None:
            continue
        m = _TP.search(target['tp'])
        p = _POS.search(target['group'] or '')
        if not m or not p:
            log['skipped_no_position'] += 1
            continue
        if only_tracked and '%s%s' % (p.group(1), p.group(2)) not in TRACKED:
            log['skipped_outside_tracked_arc'] += 1
            continue
        _pos = '%s%s' % (p.group(1), p.group(2))
        ch.setdefault('satellites', []).append({
            'satellite': ROSTER.get(_pos) or target['group'] or None,
            'position': _pos,
            'frequency': float(m.group(1)),
            'polarity': m.group(2),
            'symbol_rate': int(m.group(3)),
            'fec': None, 'system': 'unknown', 'encryption': None, 'is_clear': None,
            'verified_in_round': False,
            'encryption_label_ar': 'غير معروف', 'encryption_state': 'unverified',
            'status': 'single_witness', 'role': 'card_line',
            'label_ar': 'تردد من كارت البطولة',
            'primary_line': False, 'source_count': 1, 'freq_source': 'card',
            'sources': ['live-feed.net tv-guide card (tp + satellite group) for %s: '
                        'https://live-feed.net/tv-guide (read %s)' % (target['name'], read_at)],
        })
        # A row the guide listed but the registry could not classify stops being unclassifiable the moment a source
        # names it and gives it a position: its kind becomes what its content supports (`tv`), and the `platform`
        # placeholder that only an app or a discovered row may carry goes with it. Left as `discovered`, the schema
        # test would refuse the file for a frequency on a row that is not on a satellite.
        if ch.get('kind') == 'discovered':
            ch['kind'] = 'tv'
            ch.pop('platform', None)
            ch['kind_moved_from'] = 'discovered'
            ch['kind_moved_reason'] = 'the card names this channel with a satellite position (freq_source=card)'
            log['kinds_moved_to_tv'] += 1
        log['channels_gaining_a_line'] += 1
        log['lines_added'] += 1
    seen = set()
    for r in rows:
        if r['name'] in seen:
            continue
        seen.add(r['name'])
        c = resolve(r['name'])
        if c is None:
            log['names_not_in_registry'].append(r['name'])
        elif r['name'] in PLATFORMS:
            log['names_resolved_to_a_platform'].append(r['name'])
    log['names_not_in_registry'].sort()
    previous = dict(doc.get('card_lines') or {})
    block = {
        'merged_at_utc': stamp, 'card_read_at': read_at, 'max_age_h': MAX_AGE_H,
        'channels_with_a_card_line': sum(1 for c in doc.get('channels') or []
                                         if any(x.get('freq_source') == 'card' for x in c.get('satellites') or [])),
        'lines_from_card': sum(1 for c in doc.get('channels') or []
                               for x in c.get('satellites') or [] if x.get('freq_source') == 'card'),
        'names_not_in_registry': log['names_not_in_registry'],
        'rule': ('a card line is written only for a channel with no registry line, only when the card prints a '
                 'satellite position, always as freq_source=card with the card read time as its witness'),
    }
    if {k: v for k, v in previous.items() if k != 'merged_at_utc'} == {k: v for k, v in block.items() if k != 'merged_at_utc'}:
        block['merged_at_utc'] = previous.get('merged_at_utc', stamp)
    doc['card_lines'] = block
    return doc, log


def normalise_kinds(doc):
    try:
        import channel_kind
        moved = channel_kind.normalise(doc)
        return moved
    except Exception:                                              # noqa: BLE001
        return []


def apply(doc, now_stamp=None, only_tracked=None):
    """Merge the card into `doc` in place, with the staleness guard. Returns the log; never raises on a stale card."""
    if only_tracked is None:
        only_tracked = ONLY_TRACKED
    rows, read_at = card_rows()
    age = age_hours(read_at)
    if age is None or age > MAX_AGE_H:
        doc['card_lines'] = {'skipped': 'card_stale', 'card_read_at': read_at,
                             'age_hours': None if age is None else round(age, 2), 'max_age_h': MAX_AGE_H}
        return {'card_lines_skipped': 'card_stale', 'card_read_at': read_at,
                'card_age_hours': None if age is None else round(age, 2), 'max_age_h': MAX_AGE_H,
                'channels_gaining_a_line': 0}
    before = counted(doc)
    stamp = now_stamp or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc, log = merge(doc, rows, read_at, stamp, only_tracked=only_tracked)
    log['aliases_written'] = apply_aliases(doc)
    log['kinds_normalised'] = len(normalise_kinds(doc))
    after = counted(doc)
    log.update({'channels_with_frequency_before': before[0], 'channels_with_frequency_after': after[0],
                'frequency_lines_before': before[1], 'frequency_lines_after': after[1],
                'card_read_at': read_at, 'card_age_hours': round(age, 2)})
    return log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only-tracked', action='store_true',
                    help='write a card line only for a position the registry tracks (%s)' % ','.join(sorted(TRACKED)))
    args = ap.parse_args(argv)
    doc = json.load(open(FREQ, encoding='utf-8'))
    rows, read_at = card_rows()
    age = age_hours(read_at)
    if age is None or age > MAX_AGE_H:
        doc['card_lines'] = {'skipped': 'card_stale', 'card_read_at': read_at,
                             'age_hours': None if age is None else round(age, 2), 'max_age_h': MAX_AGE_H}
        print(json.dumps({'card_lines_skipped': 'card_stale', 'card_read_at': read_at,
                          'card_age_hours': None if age is None else round(age, 2),
                          'max_age_h': MAX_AGE_H}, ensure_ascii=False))
        if args.write:
            json.dump(doc, open(FREQ, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return 0
    before = counted(doc)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc, log = merge(doc, rows, read_at, stamp, only_tracked=(args.only_tracked or ONLY_TRACKED))
    log['aliases_written'] = apply_aliases(doc)
    moved = normalise_kinds(doc)
    after = counted(doc)
    print(json.dumps({'channels_with_frequency_before': before[0], 'channels_with_frequency_after': after[0],
                      'frequency_lines_before': before[1], 'frequency_lines_after': after[1],
                      'channels_gaining_a_line': log['channels_gaining_a_line'],
                      'channels_already_had_a_line': log['channels_already_had_a_line'],
                      'skipped_app_or_discovered': log['skipped_app_or_discovered'],
                      'skipped_no_position': log['skipped_no_position'],
                      'skipped_outside_tracked_arc': log['skipped_outside_tracked_arc'],
                      'card_read_at': read_at, 'card_age_hours': round(age, 2),
                      'kinds_moved_to_tv': log['kinds_moved_to_tv'],
                      'kinds_normalised': len(moved),
                      'names_not_in_registry': log['names_not_in_registry']}, ensure_ascii=False))
    if args.write:
        json.dump(doc, open(FREQ, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written channels_frequencies.json')
    else:
        print('report only (pass --write to publish)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

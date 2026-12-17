#!/usr/bin/env python3
"""A two-legged tie is two rows, and one key is one row.

Owner 2026-12-15 (parent): `match_channels.json` merged a two-legged tie into the first leg's row, so the return
leg existed only inside that row's `legacy_keys` and the centre could never publish it. Raja vs Al Ahly is the
case: the only row was `2026-12-20|16:00|ys:101745|ys:102049`, the source gives the return leg `2027-01-08 17:00`,
and `2027-01-08|17:00|ys:102049|ys:101745` sat in `legacy_keys` with no row of its own. `build_match_center.
split_legacy_keys` already refuses that key on the centre's copy - it moves it to `rejected_legacy_keys` - so the
fixture was being dropped on both files, one way or the other.

What this pass does, and only this:

  * a key that appears twice in the file is one row: the survivor keeps the union of the two `legacy_keys` lists
    (the 9-key copy's extras are not lost) and any field the survivor was missing;
  * a legacy key whose date is more than a day away and whose two ids are the row's own two ids IN THE OTHER
    ORDER is a RETURN LEG, not a legacy key: it becomes its own row, keyed by itself, with the sides swapped and
    its own empty channel/commentator state waiting to be read. When the row is keyed by ys ids, the ys form is
    the key (a slug form of the same leg rides along in `legacy_keys`);
  * every other key on that row with the leg's exact date and time belongs to the leg, not to the first leg, and
    moves with it - to the new row, or to the existing row when the return leg already has one;
  * a key whose date is more than a day away but whose ids are in the SAME order is a postponement, not a leg: it
    stays exactly where it is and is counted, because a postponement is one fixture and this pass does not
    decide fixtures. A key in an id space that proves nothing (two opaque `h...` ids) also stays and is counted.

A new row never claims a channel, a commentator or a read it did not get: it carries `no-source`, an empty
`broadcasts`, a null channel and a note that says where it came from. The lanes that read sources fill it.

Guard: refuses to write when it would create more than LIMIT rows or merge more than LIMIT duplicates, so a
systematic breakage is reported instead of published.

Usage: split_two_legged_ties.py [--check|--write] [--file PATH] [--json]
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FILE = os.path.join(ROOT, 'match_channels.json')
LIMIT = 6

# fields that name a side and have to move with it
SWAP_FIELDS = [
    ('home', 'away'),
    ('home_name_ar', 'away_name_ar'),
    ('home_slug', 'away_slug'),
    ('home_en', 'away_en'),
    ('home_wikidata', 'away_wikidata'),
    ('home_aliases', 'away_aliases'),
    ('home_crest', 'away_crest'),
    ('fotmob_home_id', 'fotmob_away_id'),
]

# the first leg's own read state does not describe the return leg
NOT_INHERITED = (
    'note', 'status_note_ar', 'canon_note', 'channel_note', 'channel_state_note_ar', 'commentator_note_ar',
    'home_name_ar_renamed_from', 'home_name_ar_qualified_from', 'away_name_ar_renamed_from',
    'away_name_ar_qualified_from', 'status_ar_previous', 'read_at_utc', 'read_attempted_at',
    'commentator_source_url', 'state_as_of', 'next_recheck_at', 'merged_duplicates',
)


def key_parts(key):
    """(date, time, home, away) from a match key, or None when the key is not shaped like one."""
    parts = str(key or '').split('|')
    if len(parts) != 4:
        return None
    try:
        datetime.date.fromisoformat(parts[0])
    except ValueError:
        return None
    return parts[0], parts[1], parts[2], parts[3]


def day(key):
    p = key_parts(key)
    return datetime.date.fromisoformat(p[0]) if p else None


def is_real_time(t):
    return bool(t) and t.upper() != 'NA' and len(t) == 5 and t[2] == ':'


def same_space_reversed(row_key, other_key):
    """The row's own two ids in the other order: the only shape that proves a return leg by itself."""
    a, b = key_parts(row_key), key_parts(other_key)
    if not (a and b):
        return False
    return a[2] != a[3] and (a[2], a[3]) == (b[3], b[2])


def nonempty(v):
    return v not in (None, '', [], {}, ())


def dedupe(rows):
    """One key, one row. The survivor keeps the union of the legacy keys and anything it was missing."""
    seen, out, merged = {}, [], []
    for r in rows:
        k = r.get('match_key')
        if not k or k not in seen:
            if k:
                seen[k] = len(out)
            out.append(r)
            continue
        keep = out[seen[k]]
        union = list(keep.get('legacy_keys') or [])
        for lk in (r.get('legacy_keys') or []):
            if lk not in union and lk != keep.get('match_key'):
                union.append(lk)
        for f, v in r.items():
            if f in ('match_key', 'legacy_keys', 'merged_duplicates'):
                continue
            if not nonempty(keep.get(f)) and nonempty(v):
                keep[f] = v
        if union:
            keep['legacy_keys'] = union
        keep.setdefault('merged_duplicates', []).append(
            {'match_key': k, 'legacy_keys_on_the_copy': len(r.get('legacy_keys') or []),
             'why': 'the same key was published twice; one key is one row, and the union of the two legacy lists is kept'})
        merged.append(k)
    return out, merged


def dedupe_fixtures(rows):
    """One fixture, one row: the same date, the same time and the same two ids in either order.

    Owner 2026-12-15 (parent): the Raja vs Al Ahly key was published twice, and a third row carried the same
    fixture with the sides the other way round (`2026-12-20|16:00|ys:102049|ys:101745`). Two rows for one
    fixture is one match on the screen twice, whatever order the ids are written in.
    """
    groups = {}
    order = []
    for r in rows:
        p = key_parts(r.get('match_key'))
        if not p:
            order.append(('one', r))
            continue
        g = (p[0], p[1], frozenset((p[2], p[3])))
        if g not in groups:
            groups[g] = len(order)
            order.append(('group', g))
            groups[g + ('rows',)] = [r]
        else:
            groups[g + ('rows',)].append(r)
    out, merged = [], []
    for kind, val in order:
        if kind == 'one':
            out.append(val)
            continue
        members = groups[val + ('rows',)]
        members.sort(key=lambda r: -sum(1 for v in r.values() if nonempty(v)))
        keep = members[0]
        for other in members[1:]:
            union = list(keep.get('legacy_keys') or [])
            for lk in [other.get('match_key')] + list(other.get('legacy_keys') or []):
                if lk and lk != keep.get('match_key') and lk not in union:
                    union.append(lk)
            for f, v in other.items():
                if f in ('match_key', 'legacy_keys', 'merged_duplicates'):
                    continue
                if not nonempty(keep.get(f)) and nonempty(v):
                    keep[f] = v
            if union:
                keep['legacy_keys'] = union
            keep.setdefault('merged_duplicates', []).append(
                {'match_key': other.get('match_key'),
                 'why': 'the same fixture, the same date and time, the same two ids in the other order: one row'})
            merged.append(other.get('match_key'))
        out.append(keep)
    return out, merged


def find_return_leg(row):
    """(leg_key, [keys that belong to the leg]) or (None, []).

    The leg is the far-dated key that reverses the row's own ids; a slug-space key is only accepted when no
    same-space key exists, because the row is keyed by ids and its own key is the one readers join on. Every key
    on the row with the leg's exact date and time belongs to the leg, whatever id space it is written in.
    """
    own_day = day(row.get('match_key'))
    if not own_day:
        return None, []
    candidates = []
    for lk in (row.get('legacy_keys') or []):
        d = day(lk)
        if not d or abs((d - own_day).days) <= 1:
            continue
        p = key_parts(lk)
        if not is_real_time(p[1]):
            continue
        candidates.append(lk)
    if not candidates:
        return None, []
    leg = next((k for k in candidates if same_space_reversed(row.get('match_key'), k)), None)
    if leg is None:
        hs, as_ = str(row.get('home_slug') or ''), str(row.get('away_slug') or '')
        for k in candidates:
            p = key_parts(k)
            if hs and as_ and (p[2], p[3]) == (as_, hs):
                leg = k
                break
    if leg is None:
        return None, []
    stamp = key_parts(leg)[:2]
    # a key with the leg's exact date and time is the leg's; so is a key with the leg's date, its sides reversed and
    # no time (`|NA|`), which is the same fixture before a kickoff was read
    moving = [k for k in candidates if key_parts(k)[:2] == stamp]
    for lk in (row.get('legacy_keys') or []):
        p = key_parts(lk)
        if lk in moving or not p or p[0] != stamp[0]:
            continue
        if same_space_reversed(row.get('match_key'), lk):
            moving.append(lk)
    return leg, moving


def build_return_row(row, leg_key, moving):
    date, time, home_id, away_id = key_parts(leg_key)
    new = {f: v for f, v in row.items()
           if f not in ('match_key', 'legacy_keys') and f not in NOT_INHERITED}
    for a, b in SWAP_FIELDS:
        new[a], new[b] = row.get(b), row.get(a)
    new['match_key'] = leg_key
    new['date'] = date
    new['kickoff_gmt'] = time
    new['kickoff_utc'] = '%sT%s:00Z' % (date, time)
    new['canon'] = '%sT%s:00Z|%s|%s' % (date, time, home_id, away_id)
    new['leg'] = 2
    new['split_from'] = row.get('match_key')
    new['status'] = 'no-source'
    new['status_ar'] = 'الوقت منشور والصف جديد'
    new['channels'] = None
    new['broadcasts'] = []
    new['commentator'] = None
    new['commentator_state'] = 'not_listed'
    new['channel_state'] = 'not_yet'
    new['ys_match_id'] = None
    # 2026-12-17: the new leg has no read of its own, so the 365 number is empty on it too - an empty ys id
    # beside an inherited 365 id would be two fields saying different things about the same row.
    new['s365_match_id'] = None
    new['split_note_ar'] = ('الصف ده مفتاح العودة اللي كان مدفون في legacy_keys بتاع مباراة الذهاب (%s)؛ '
                            'الجهات اتعكست والمصدر مالوش قراية لسه' % row.get('match_key'))
    others = [k for k in moving if k != leg_key]
    if others:
        new['legacy_keys'] = others
    return new


def apply(doc):
    rows = doc['matches'] if isinstance(doc, dict) and 'matches' in doc else doc
    before_rows = len(rows)
    dup_before = before_rows - len({r.get('match_key') for r in rows})

    def far_stats(rs):
        keys = {r.get('match_key') for r in rs}
        far = orphan = 0
        for r in rs:
            d0 = day(r.get('match_key'))
            for lk in (r.get('legacy_keys') or []):
                d = day(lk)
                if d0 and d and abs((d - d0).days) > 1:
                    far += 1
                    if lk not in keys:
                        orphan += 1
        return far, orphan

    far_before, orphan_before = far_stats(rows)
    rows, merged = dedupe(rows)
    rows, merged_fixtures = dedupe_fixtures(rows)
    merged = merged + merged_fixtures
    current = {r.get('match_key') for r in rows}
    by_key = {r.get('match_key'): r for r in rows}

    created, linked, moved, left = [], [], 0, []
    out = []
    for r in rows:
        leg, moving = find_return_leg(r)
        if leg is None:
            out.append(r)
            continue
        rest = [k for k in (r.get('legacy_keys') or []) if k not in moving]
        if leg in current:
            target = by_key[leg]
            union = list(target.get('legacy_keys') or [])
            for k in moving:
                if k != leg and k not in union:
                    union.append(k)
            if union:
                target['legacy_keys'] = union
            r['legacy_keys'] = rest
            r['return_leg_key'] = leg
            linked.append((r.get('match_key'), leg))
            out.append(r)
            continue
        new = build_return_row(r, leg, moving)
        r['legacy_keys'] = rest
        if not rest:
            r.pop('legacy_keys', None)
        r['leg'] = 1
        r['return_leg_key'] = leg
        moved += len(moving) - 1
        created.append((r.get('match_key'), leg))
        current.add(leg)
        by_key[leg] = new
        out.append(r)
        out.append(new)

    for r in out:
        d0 = day(r.get('match_key'))
        for lk in (r.get('legacy_keys') or []):
            d = day(lk)
            if d0 and d and abs((d - d0).days) > 1:
                left.append((r.get('match_key'), lk))

    far_after, orphan_after = far_stats(out)
    if isinstance(doc, dict) and 'matches' in doc:
        doc['matches'] = out
    return {
        'rows_before': before_rows,
        'rows_after': len(out),
        'duplicate_keys_before': dup_before,
        'duplicate_keys_after': len(out) - len({r.get('match_key') for r in out}),
        'duplicates_merged': merged,
        'far_legacy_keys_before': far_before,
        'far_legacy_keys_after': far_after,
        'orphan_legacy_keys_before': orphan_before,
        'orphan_legacy_keys_after': orphan_after,
        'return_legs_created': created,
        'return_legs_already_a_row': linked,
        'keys_moved_with_the_leg': moved,
        'far_keys_left_alone': left,
        'over_limit': (len(created) > LIMIT or len(merged) > LIMIT),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    doc = json.load(open(a.file, encoding='utf-8'))
    report = apply(doc)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('rows %d -> %d | duplicate keys %d -> %d | far legacy keys %d -> %d | orphan %d -> %d'
              % (report['rows_before'], report['rows_after'], report['duplicate_keys_before'],
                 report['duplicate_keys_after'], report['far_legacy_keys_before'], report['far_legacy_keys_after'],
                 report['orphan_legacy_keys_before'], report['orphan_legacy_keys_after']))
        for a_, b_ in report['return_legs_created']:
            print('  return leg row: %s  (first leg %s)' % (b_, a_))
        for a_, b_ in report['return_legs_already_a_row']:
            print('  return leg already a row: %s  (first leg %s)' % (b_, a_))
        for a_, b_ in report['far_keys_left_alone']:
            print('  far key left alone: %s  (row %s)' % (b_, a_))
    if report['over_limit']:
        print('STOP: over the limit, nothing written')
        return 2
    if a.write:
        json.dump(doc, open(a.file, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        print('wrote', a.file)
    return 0


if __name__ == '__main__':
    sys.exit(main())

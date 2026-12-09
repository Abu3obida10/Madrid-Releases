#!/usr/bin/env python3
"""A channels row gets its sides from the centre row for the same fixture, not from the listing.

Owner 2026-12-07: the centre is what the app draws, and a channel that disagrees with the row it decorates is
wrong by definition. The case that produced this: a listing published a return leg's side order against a first
leg's date, so 2026-11-29|16:00 carried بلاك بولز at home while the centre, ysscores and filgoal all put
الصفاقسي there. A swapped pair is not cosmetic - the channel picked for "home" then belongs to the other team.

The rule:
  1. resolve the row's two team ids in the centre's id space;
  2. find the centre row for that fixture (same pair, same date; a single row within DAYS_TOLERANCE when the
     kickoff was corrected);
  3. order the row's sides, its key and its canon to match the centre;
  4. when the centre has no row for the fixture, or two candidates disagree, keep the listing's order and mark
     the row, so the disagreement is visible instead of silent.

A row with no ys id pair is left completely untouched: there is nothing to match it on, and a name never
decides a side. That is deliberate - the one `fm:` row in the file is a test fixture for the key builder.

The second rule, same builder: a canon tag is derived from the id space, never carried from the field the number
arrived in. `fm:102049` was الرجاء's own ys id under a lying tag, and a tag that lies is how a resolver picks a
foreign namesake. `canon_tag` below rewrites a lying tag when the number is a known ys team id.

Writes nothing by itself. `--check` reports, `--write` applies; the lane that owns match_channels.json writes it.

Usage: channels_side_order.py [--check|--write] [--channels P] [--centre P] [--canon-table P] [--crests P]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity as M  # noqa: E402  the one key formula

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAYS_TOLERANCE = 3

# a side is a (field on the row, mirrored field on the other side)
SIDE_FIELDS = [
    ('home', 'away'),
    ('home_name_ar', 'away_name_ar'),
    ('home_slug', 'away_slug'),
    ('fotmob_home_id', 'fotmob_away_id'),
    ('home_crest', 'away_crest'),
    ('home_team_id', 'away_team_id'),
]


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def row_date(row):
    d = (row.get('date') or '').strip()
    if len(d) == 10 and d[4] == '-':
        return d
    head = (row.get('match_key') or '').split('|')[0]
    return head if len(head) == 10 and head[4] == '-' else None


def id_pair(row):
    """The row's two team ids in order, or None when either side is not a plain numeric id.

    canon is asked first because it is the field the builder derives from the id space; the key is the
    fallback for a row whose canon is absent or stale.
    """
    for field in ('canon', 'match_key'):
        raw = row.get(field) or ''
        parts = raw.split('|')
        if len(parts) < 3:
            continue
        ids = []
        for p in parts[-2:]:
            if p.isdigit():
                ids.append(p)
            elif p.startswith('ys:') and p[3:].isdigit():
                ids.append(p[3:])
            else:
                ids = []
                break
        if len(ids) == 2:
            return ids[0], ids[1]
    return None


def key_names_pair(key, pair):
    """True when a key's last two fields are this id pair, in the ys id space.

    The shape before them is not this function's business: `postponed|ys:H|ys:A` and `date|HH:MM|ys:H|ys:A` both
    end in the same two identities, which is what docs/key-space.md promises.
    """
    parts = str(key or '').split('|')
    if len(parts) < 3 or not pair:
        return False
    ids = []
    for p in parts[-2:]:
        if p.startswith('ys:') and p[3:].isdigit():
            ids.append(p[3:])
        else:
            return False
    return sorted(ids) == sorted(str(x) for x in pair)


def key_from_canon(row):
    """The match key this row's own canon derives, or None when the canon cannot name one.

    Owner 2026-12-09 (parent): the key was copied from the centre whenever the two sides already agreed, and a
    copy is not a derivation - five rows shipped `2027-01-08|NA|ys:102049|ys:101745` while their own canon said
    `2027-01-08T17:00:00`: the centre had no kickoff for those fixtures and the copy threw away the one the
    channels row knew. A key is what the row's canon says, formatted by match_identity, never a string taken
    from another file. The canon is `time|home|away`: a real time gives the dated key, no time gives the
    postponed shape, and anything else (no ids, a time that is not a time) derives nothing and is reported.
    """
    parts = str(row.get('canon') or '').split('|')
    if len(parts) != 3:
        return None
    stamp, home, away = parts
    if not all(p.startswith('ys:') and p[3:].isdigit() for p in (home, away)):
        return None
    if not stamp or stamp == 'NA':
        return M.postponed_key({'status': row.get('status'),
                                'home_team_id': home[3:], 'away_team_id': away[3:]})
    stamp = M.canon_time(stamp)
    if not stamp:
        return None
    return M.match_key(stamp[:10], stamp[11:16], home, away)


def swap_sides(row):
    for a, b in SIDE_FIELDS:
        if a in row or b in row:
            row[a], row[b] = row.get(b), row.get(a)


def swap_id_order(value):
    """Swap the last two `|`-separated segments of a key or a canon, keeping everything before them."""
    if not value:
        return value
    parts = value.split('|')
    if len(parts) < 3:
        return value
    parts[-2], parts[-1] = parts[-1], parts[-2]
    return '|'.join(parts)


def build_index(centre_rows):
    """(home_id, away_id) -> [centre rows], for both orientations of the pair."""
    idx = {}
    for m in centre_rows:
        h, a = m.get('home_team_id'), m.get('away_team_id')
        if not h or not a:
            continue
        idx.setdefault((str(h), str(a)), []).append(m)
        idx.setdefault((str(a), str(h)), []).append(m)
    return idx


def pick_centre(row, candidates):
    """The one centre row this fixture is, or (None, reason)."""
    if not candidates:
        return None, 'no_centre_row'
    d = row_date(row)
    same_day = [c for c in candidates if row_date(c) == d]
    if len(same_day) == 1:
        return same_day[0], 'date'
    if len(same_day) > 1:
        return None, 'ambiguous'
    near = []
    for c in candidates:
        cd = row_date(c)
        if not d or not cd:
            continue
        try:
            delta = abs((_daynum(cd) - _daynum(d)))
        except ValueError:
            continue
        if delta <= DAYS_TOLERANCE:
            near.append(c)
    if len(near) == 1:
        return near[0], 'near_date'
    return None, 'ambiguous' if near else 'no_centre_row'


def _daynum(iso):
    y, m, d = (int(x) for x in iso.split('-'))
    # days since epoch, without pulling datetime into the pure path
    return (y * 372) + (m * 31) + d


# The match's own state, as the sources already say it. Nothing outside this list is ever written to match_state.
MATCH_STATE_VALUES = ('finished', 'not_started', 'postponed', 'live', 'scheduled')

# The match's own state moves along one ladder and never backwards. scheduled sits below not_started because a
# scheduled fixture has not been confirmed to start. postponed sits between live and finished: it beats a match that
# has not finished, and it is beaten by finished - a match with a result is never turned back into "postponed", because
# that erases the result the user already saw, and a centre row saying so is a centre defect, not a fact.
MATCH_STATE_RANK = {'scheduled': -1, 'not_started': 0, 'live': 1, 'postponed': 1.5, 'finished': 2}
MATCH_STATE_FINAL = ('finished',)

MATCH_STATE_RULE = (
    'match_state is the match own state, and the cycle that owns this file fills it. A row that enters with no '
    'state takes the centre row status for the same fixture on the next pass, and match_state_source names the '
    'supplier (match_live, match_center.status, match_channels.status). A centre row that carries no status of its '
    'own leaves the field null and says so in match_state_note: a state is never inferred from the clock, and a row '
    'with no status anywhere stays null. A row that already carries a state advances along one ladder only - '
    'scheduled < not_started < live < postponed < finished - and never goes backwards, because a source that reports '
    'an older state after a newer one is wrong, not news: the older reading is refused and match_state_note says so. '
    'finished is final: nothing beats it, so a centre row reporting postponed on a match that already has a result is '
    'refused and the row keeps its result. postponed beats a match that has not finished (scheduled, not_started, '
    'live). The previous value is kept in match_state_previous. Added 2026-12-07 (owner, option a: fill inside the '
    'cycle, so the rule is part of the published contract and the count stops growing as fixtures are added); the '
    'ladder replaced "never overwritten" the same day, after 52 rows froze at not_started while the centre had moved '
    'the same fixtures to finished.')


def fill_match_state(row, centre, state_counts=None):
    """Advance a row's match_state along one ladder, never backwards.

    Owner 2026-12-07 (parent): the first version of this rule was "a row that already carries a state is never
    overwritten", which froze the first reading for the life of the file - 52 rows sat at not_started while the
    centre had moved the same fixture to finished, 49 of them on matches already played. The state now advances in
    one direction only, and a source reporting an older state is refused rather than believed. postponed sits between
    live and finished: it beats a match that has not finished, and it never beats a match with a result.
    """
    current = (row.get('match_state') or '').strip() or None
    status = (centre.get('status') or '').strip()
    key = centre.get('match_key') or ''
    if status not in MATCH_STATE_VALUES:
        if current is None:
            row['match_state_note'] = ('no state: the centre row for this fixture (%s) carries no status either' % key)
            act = 'no_centre_status'
        else:
            act = 'state_present'
    elif current is None:
        row['match_state'] = status
        row['match_state_source'] = 'match_center.status'
        row['match_state_note'] = ('filled from the centre row for this fixture (%s) on the pass after it entered null'
                                   % key)
        act = 'state_filled'
    elif current == status:
        act = 'state_present'
    elif MATCH_STATE_RANK.get(status, -1) > MATCH_STATE_RANK.get(current, -1):
        row['match_state_previous'] = current
        row['match_state'] = status
        row['match_state_source'] = 'match_center.status'
        row['match_state_note'] = ('advanced from %s to %s from the centre row for this fixture (%s)'
                                   % (current, status, key))
        act = 'state_advanced'
    elif current in MATCH_STATE_FINAL:
        # a match with a result is never turned back into "postponed": that erases what the user already saw
        row['match_state_note'] = ('kept %s: the centre row for this fixture (%s) reports %s, and finished is final'
                                   % (current, key, status))
        act = 'state_behind_refused'
    else:
        row['match_state_note'] = ('kept %s: the centre row for this fixture (%s) reports the older state %s'
                                   % (current, key, status))
        act = 'state_behind_refused'
    if state_counts is not None:
        state_counts[act] = state_counts.get(act, 0) + 1
    return act


def reconcile(row, idx, state_counts=None, by_key=None):
    """Order one channels row's sides from the centre, and advance its match_state. Returns (action, key)."""
    pair = id_pair(row)
    if not pair:
        # Owner 2026-12-07 (parent): a row with no id pair was left completely untouched, so the two blank-id sides
        # kept match_state null while the centre carried a state for the same fixture. The state is not a side: it is
        # filled from the centre row matched on the key, and the sides stay exactly as the listing gave them.
        centre = (by_key or {}).get(row.get('match_key'))
        if centre is not None:
            fill_match_state(row, centre, state_counts)
        return 'no_id_pair', None
    centre, why = pick_centre(row, idx.get(pair))
    if centre is None:
        if row.get('sides_unchecked') is not True:
            row['sides_unchecked'] = True
            row['sides_note'] = ('no centre row for this fixture (%s); sides kept in the listing order'
                                 % why)
            return 'marked_unchecked', None
        return 'marked_unchecked_again', None
    row.pop('sides_unchecked', None)
    row.pop('sides_note', None)
    fill_match_state(row, centre, state_counts)
    ch, ca = str(centre.get('home_team_id')), str(centre.get('away_team_id'))
    if (ch, ca) == pair:
        # already in the centre's order: nothing to swap, and a marker set by an earlier run is kept as the
        # provenance of the swap rather than cleared on the next cycle.
        #
        # Owner 2026-12-07 (parent): the sides agreeing is not the key agreeing. The centre keyed the postponed
        # Orlando Pirates fixture `postponed|ys:7866|ys:207873` while this file still served
        # `2026-12-08|NA|had607ef5|h7070a0d7` for the same canon, so the two files shared 492 ys keys instead of
        # 493 and any reader joining them on the key lost the row. There is one formula for a key and it lives in
        # match_identity; the centre is the file that applies it, and this file adopts what the centre wrote,
        # keeping the key it replaced so the transition costs nobody a lookup. A centre key that does not end in
        # this fixture's own two ids is not adopted: that would re-key a row on a canon we cannot check.
        centre_key = centre.get('match_key')
        current = row.get('match_key')
        if centre_key and centre_key != current and key_names_pair(centre_key, pair):
            derived = key_from_canon(row)
            if derived and derived == centre_key:
                # the row's own canon already says this key: it is the row's, not the centre's copy of it
                legacy = row.setdefault('legacy_keys', [])
                if current and current not in legacy:
                    legacy.append(current)
                row['match_key'] = derived
                row.pop('key_aligned_from_centre', None)
                return 'key_derived', centre_key
            if derived:
                # the centre's key contradicts the canon this row carries (a kickoff the centre does not have,
                # or a date it has not corrected). Keep the derived key and show the disagreement.
                row['key_conflict_from_centre'] = centre_key
                return 'key_conflict', centre_key
            row['key_unchecked_from_centre'] = centre_key
            return 'key_unchecked', centre_key
        return 'already_agrees', centre_key
    old_key = row.get('match_key')
    row['sides_from_key'] = old_key
    swap_sides(row)
    row['match_key'] = swap_id_order(row.get('match_key'))
    if row.get('canon'):
        row['canon'] = swap_id_order(row['canon'])
    if old_key and old_key != row.get('match_key'):
        legacy = row.setdefault('legacy_keys', [])
        if old_key not in legacy:
            legacy.append(old_key)
    row['sides_from_centre'] = centre.get('match_key')
    row['sides_note'] = 'sides ordered from the centre row for this fixture (%s)' % why
    return 'swapped', centre.get('match_key')


def ys_id_universe(team_canon, crests):
    """Every numeric id the feed knows as a ys team id."""
    ids = set()
    for t in (team_canon or {}).get('teams') or []:
        cid = str(t.get('cid') or '')
        if cid.startswith('ys:') and cid[3:].isdigit():
            ids.add(cid[3:])
    for t in (crests or {}).get('teams') or []:
        ys = t.get('ys_team_id')
        if ys not in (None, ''):
            ids.add(str(ys))
    return ids


def canon_tag(canon, ys_ids, pair=None):
    """Rewrite an fm tag that sits on one of this row's own ys ids.

    The number has to be a known ys team id AND one of the two ids this row is identified by. Without the second
    half, a number that belongs to a different club would be relabelled as if it were this row's club - the same
    foreign-namesake trap the tag was hiding in the first place. A row with no ys id pair keeps its canon as it is.
    """
    if not canon or not pair:
        return canon, False
    parts = canon.split('|')
    changed = False
    for i, p in enumerate(parts):
        if p.startswith('fm:') and p[3:].isdigit() and p[3:] in ys_ids and p[3:] in pair:
            parts[i] = 'ys:' + p[3:]
            changed = True
    return '|'.join(parts), changed


def run(channels, centre_rows, ys_ids, write=False):
    idx = build_index(centre_rows)
    by_key = {m.get('match_key'): m for m in centre_rows if m.get('match_key')}
    counts, swapped, tagged, state_counts = {}, [], [], {}
    for row in channels.get('matches') or []:
        new_canon, changed = canon_tag(row.get('canon'), ys_ids, id_pair(row))
        if changed:
            row['canon_previous'] = row.get('canon')
            row['canon'] = new_canon
            tagged.append({'match_key': row.get('match_key'), 'canon': new_canon})
            counts['canon_tag_fixed'] = counts.get('canon_tag_fixed', 0) + 1
        action, centre_key = reconcile(row, idx, state_counts, by_key)
        counts[action] = counts.get(action, 0) + 1
        if action == 'swapped':
            swapped.append({'from_key': row.get('sides_from_key'), 'match_key': row.get('match_key'),
                            'centre_key': centre_key,
                            'home': row.get('home'), 'away': row.get('away')})
    # The rule travels with the file it governs, beside channel_state_rule and broadcast_scope_rule. It is assigned,
    # not setdefault: the key is already in the file from the first version, so setdefault meant the published contract
    # could never change again - the ladder shipped in the code on 2026-12-07 while the served file kept telling every
    # reader "a row that already carries a state is never overwritten". A contract that cannot be updated is not one.
    if channels.get('match_state_rule') != MATCH_STATE_RULE:
        channels['match_state_rule'] = MATCH_STATE_RULE
    return {'counts': counts, 'state_counts': state_counts, 'swapped': swapped, 'canon_tagged': tagged}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--channels', default=os.path.join(ROOT, 'match_channels.json'))
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--canon-table', default=os.path.join(ROOT, 'team_canon.json'))
    ap.add_argument('--crests', default=os.path.join(ROOT, 'team_crests.json'))
    args = ap.parse_args(argv)
    channels = load(args.channels)
    centre_rows = load(args.centre).get('matches') or []
    ys_ids = ys_id_universe(load(args.canon_table) if os.path.exists(args.canon_table) else {},
                            load(args.crests) if os.path.exists(args.crests) else {})
    report = run(channels, centre_rows, ys_ids)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if args.write:
        tmp = args.channels + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(channels, f, ensure_ascii=False, indent=1)
        os.replace(tmp, args.channels)
    return 0


if __name__ == '__main__':
    sys.exit(main())

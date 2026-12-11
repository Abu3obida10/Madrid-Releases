#!/usr/bin/env python3
"""Make match_channels tell the same kickoff truth as match_center.

Owner 2026-12-08 (parent): match_channels published kickoff_utc 2027-01-08T17:00:00Z on five fixtures whose centre
row says not_announced with kickoff_time_unknown - the same fixture, two files, opposite claims. A screen reading
the channels file rendered 17:00 as a confirmed kickoff: not blank, confident and wrong.

The centre is the authority and already carries the whole contract - kickoff_state, kickoff_time_unknown,
kickoff_date_window, kickoff_reason_ar, kickoff_evidence, with kickoff_source_time kept as evidence and never
published as a time. This copies that contract onto the channel row, matched by team ids and never by name, and
where it withholds a time it says so on the row in kickoff_refused, the same shape as score_refused: a null with a
reason beside it is a fact, a null on its own is indistinguishable from a field nobody filled in.

kickoff_gmt goes with the time it was cut from, because it is the same claim in a second field.

Owner 2026-12-08 (parent), the other half of that rule: a time the centre corrects must reach the row's key, not
only its `kickoff_utc`. `match_key`, `date` and `canon` are generated from the corrected `kickoff_utc` - not from
the time the first source printed - in the same cycle that adopts the correction, and the row keeps the key it
replaced in `previous_match_key` (and in `legacy_keys`, which is the list readers already follow) so nothing is
orphaned. Two rows proved it: زد × السويس بتروجيت published 18:00Z under the key `15:00`, and كاظمة × النصر
الكويتي published 2026-12-13 under the key `2026-12-14`. A reader joining on the key got the centre's minute while
a screen reading the row got the old one, so the row contradicted itself.
"""
import argparse
import datetime as dt
import json
import os
import re

import match_identity

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ID = re.compile(r'ys:(\d+)')
CARRY = ('kickoff_state', 'kickoff_time_unknown', 'kickoff_date_unknown', 'kickoff_date_window',
         'kickoff_reason_ar', 'kickoff_evidence', 'kickoff_source_time', 'kickoff_policy',
         'kickoff_slot_unusual')


def ids_of(row):
    """(home id, away id) from canon or the key, then the explicit id fields. Never from a name."""
    for field in ('canon', 'match_key'):
        found = ID.findall(str(row.get(field) or ''))
        if len(found) >= 2:
            return (found[0], found[1])
    h = str(row.get('home_team_id') or '')
    a = str(row.get('away_team_id') or '')
    return (h, a) if h and a else (None, None)


def keys_of(row):
    """Every key the row answers to: its own, then the ones it used to have."""
    out = []
    for k in [row.get('match_key')] + list(row.get('legacy_keys') or []):
        if k and k not in out:
            out.append(k)
    return out


def adopt_centre_time(row, centre_row):
    """Take the centre's stated kickoff onto the channel row, and generate its key, date and canon from it.

    Owner 2026-12-08 (parent): the corrected kickoff reached the centre and stopped there. The rule written here is
the parent's: the key is generated from the corrected `kickoff_utc`, not from the time that came from the first
source, and it is regenerated in the same cycle. It runs whenever the centre states a time this row does not
carry - `kickoff_source_agreement` `corrected` is the case that was measured, and the same defect is possible
under any other agreement value, because what a row may never do is contradict its own key.

    The identities are the row's own: the two id fields of its key. Nothing here reads a name, and a row whose key
is not `date|HH:MM|home|away` is left alone rather than guessed at.

    Returns (changed, rekeyed).
    """
    ko = match_identity.canon_time(centre_row.get('kickoff_utc'))
    if not ko:
        return False, False
    parts = match_identity.key_parts(row.get('match_key'))
    if not parts:
        return False, False
    want_date = str(centre_row.get('date') or '')[:10] or ko[:10]
    # A row with no date field is not contradicting anything, so it is not given one here: this pass repairs a
    # disagreement, it does not fill fields.
    keep_date = row.get('date') if row.get('date') in (None, want_date) else want_date
    new_key = match_identity.match_key(ko[:10], ko[11:16], parts[2], parts[3])
    new_canon = match_identity.retime_canon(row.get('canon'), ko)
    new_gmt = ko[11:16]
    # 2026-12-11 (parent): the rule below stopped writing `kickoff_corrected_from: null` on 2026-12-10, and nothing
    # ever removed one that was already there - nine rows carried the null for a day, and a record field present with
    # no value reads as a recorded correction. The quartet goes together, and it goes here rather than after the
    # `same` check below: a row that already agrees with the centre returns early, and those nine rows all agree.
    dropped = False
    if 'kickoff_corrected_from' in row and not match_identity.canon_time(row.get('kickoff_corrected_from')):
        for _f in ('kickoff_corrected_from', 'kickoff_corrected_source', 'kickoff_corrected_agreement',
                   'kickoff_corrected_note', 'kickoff_corrected_gap_minutes'):
            if _f in row:
                row.pop(_f)
                dropped = True
    same = (row.get('match_key') == new_key and row.get('date') == keep_date
            and row.get('kickoff_utc') == ko and row.get('canon') == new_canon
            and row.get('kickoff_gmt', new_gmt) == new_gmt)
    if same:
        return dropped, False
    old_key = row.get('match_key')
    old_time = row.get('kickoff_utc')
    old_gmt = row.get('kickoff_gmt')
    rekeyed = new_key != old_key
    if rekeyed:
        row['previous_match_key'] = old_key
        legacy = row.setdefault('legacy_keys', [])
        if old_key and old_key not in legacy:
            legacy.append(old_key)
        row['match_key'] = new_key
    row['date'] = keep_date
    row['kickoff_utc'] = ko
    if 'kickoff_gmt' in row:
        row['kickoff_gmt'] = new_gmt
    row['canon'] = new_canon
    # Pipeline parent 2026-12-10 (0224): this wrote `kickoff_corrected_from: null` on a row that had no time to
    # correct from - a record field present with nothing in it, which reads as a recorded correction and is not
    # one. Nine rows carried it. A row with no old time has nothing to record here.
    if old_time and old_time != ko:
        row['kickoff_corrected_from'] = old_time
        row['kickoff_corrected_source'] = centre_row.get('kickoff_source')
        row['kickoff_corrected_agreement'] = centre_row.get('kickoff_source_agreement')
        row['kickoff_corrected_note'] = (
            'match_center states this kickoff (%s); the key, date and canon are generated from the corrected '
            'time, not from the time the first source printed'
            % (centre_row.get('kickoff_source') or 'no source named'))
    elif old_gmt and old_gmt != new_gmt:
        # the time did not move; the second copy of it on the row did. kickoff_gmt is the same claim in another
        # field, so a row that printed 13:20 beside 13:40 was contradicting itself with no key involved.
        row['kickoff_gmt_fixed_from'] = old_gmt
        row['kickoff_gmt_fixed_note'] = ('kickoff_gmt said %s while the row\'s own kickoff_utc said %s'
                                         % (old_gmt, ko))
    return True, rekeyed


def clear_withheld_time(row):
    """A row that now takes the centre's time must stop saying the time was withheld.

    Owner 2026-12-09 (repo owner via parent): 2026-12-10|NA|ys:101752|ys:101745 kept kickoff_state
    'not_announced', kickoff_policy 'impossible_slot' and a kickoff_refused entry claiming the centre publishes
    no time - after the same row had taken 18:00Z from the centre and been re-keyed to it. The live fields are
    cleared and the earlier decision moves to kickoff_refused_history, so the row stops contradicting itself
    while the reason it was withheld is still readable.
    """
    refused = row.get('kickoff_refused') or []
    # only the rows that were actually withheld: a kickoff_policy on a row that never lost its time is a different
    # statement (a slot the schedule rejected), and clearing it here would erase 646 rows that are not this defect.
    if not any('withheld' in str(x) or 'removed with the time' in str(x) for x in refused):
        return []
    moved = []
    for f in ('kickoff_state', 'kickoff_policy', 'kickoff_time_unknown', 'kickoff_date_unknown',
              'kickoff_date_window', 'kickoff_reason_ar'):
        if row.get(f) is not None:
            row.pop(f, None)
            moved.append(f)
    refused = row.pop('kickoff_refused', None)
    if refused:
        row.setdefault('kickoff_refused_history', []).append(refused)
        moved.append('kickoff_refused')
    return moved


def apply_contract(channels, centre):
    """Return (withheld, carried, matched, unmatched, retimed). Mutates the channels rows in place.

    A row is found by its key first and by team ids second. The key is id-shaped too - it carries ys: ids, and a
    placeholder only where the source had no id - so matching on it is id matching, never name matching. Ids alone
    miss the rows where one side has no ysscores id at all (canon `n:<name>|ys:<id>`), which is how two real
    fixtures were reported as having no centre row when the centre held them under the same key.
    """
    by_ids = {}
    by_key = {}
    for m in centre.get('matches') or []:
        pair = ids_of(m)
        if pair[0] and pair[1]:
            by_ids.setdefault(pair, m)
        for k in keys_of(m):
            by_key.setdefault(k, m)
    withheld = carried = matched = retimed = cleared = 0
    unmatched = []
    for r in channels.get('matches') or []:
        m = next((by_key[k] for k in keys_of(r) if k in by_key), None) or by_ids.get(ids_of(r))
        if not m:
            unmatched.append(r.get('match_key'))
            continue
        matched += 1
        if not (m.get('kickoff_time_unknown') or not m.get('kickoff_utc')):
            changed, _rekeyed = adopt_centre_time(r, m)
            if clear_withheld_time(r):
                cleared += 1
            if changed:
                retimed += 1
            continue
        if r.get('kickoff_utc'):
            r.setdefault('kickoff_refused', []).append(
                'kickoff_utc: %s withheld - match_center publishes no time for this fixture (%s)'
                % (r['kickoff_utc'], m.get('kickoff_state') or 'no time stated'))
            r['kickoff_utc'] = None
            withheld += 1
        gmt = r.pop('kickoff_gmt', None)
        if gmt:
            r.setdefault('kickoff_refused', []).append(
                'kickoff_gmt: %s removed with the time it was cut from' % gmt)
        for f in CARRY:
            if m.get(f) is None:
                continue
            if r.get(f) != m.get(f):
                r[f] = m.get(f)
                carried += 1
    # the fifth count is reported through the function, not the tuple: eight call sites unpack five values and a
    # signature change for one counter would touch every one of them.
    apply_contract.cleared = cleared
    return withheld, carried, matched, unmatched, retimed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--channels', default=os.path.join(ROOT, 'match_channels.json'))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    with open(a.centre, encoding='utf-8') as fh:
        centre = json.load(fh)
    with open(a.channels, encoding='utf-8') as fh:
        doc = json.load(fh)
    withheld, carried, matched, unmatched, retimed = apply_contract(doc, centre)
    print('kickoff contract: matched %d of %d channel rows by team ids | %d time(s) withheld | '
          '%d field(s) carried from the centre | %d row(s) with no centre row | '
          '%d row(s) took the centre\'s kickoff (key, date and canon regenerated from it) | '
          '%d row(s) had their withheld-time markers cleared'
          % (matched, len(doc.get('matches') or []), withheld, carried, len(unmatched), retimed,
             getattr(apply_contract, 'cleared', 0)))
    if unmatched:
        print('  no centre row for:', ', '.join(str(u) for u in unmatched[:10]))
    changed = bool(withheld or carried or retimed or getattr(apply_contract, 'cleared', 0))
    if a.check:
        return 1 if changed else 0
    if a.write and changed:
        doc['updated'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(a.channels, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        print('written', a.channels)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

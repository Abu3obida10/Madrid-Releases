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
"""
import argparse
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ID = re.compile(r'ys:(\d+)')
CARRY = ('kickoff_state', 'kickoff_time_unknown', 'kickoff_date_unknown', 'kickoff_date_window',
         'kickoff_reason_ar', 'kickoff_evidence', 'kickoff_source_time', 'kickoff_policy')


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


def apply_contract(channels, centre):
    """Return (withheld, carried, matched, unmatched). Mutates the channels rows in place.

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
    withheld = carried = matched = 0
    unmatched = []
    for r in channels.get('matches') or []:
        m = next((by_key[k] for k in keys_of(r) if k in by_key), None) or by_ids.get(ids_of(r))
        if not m:
            unmatched.append(r.get('match_key'))
            continue
        matched += 1
        if not (m.get('kickoff_time_unknown') or not m.get('kickoff_utc')):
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
    return withheld, carried, matched, unmatched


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
    withheld, carried, matched, unmatched = apply_contract(doc, centre)
    print('kickoff contract: matched %d of %d channel rows by team ids | %d time(s) withheld | '
          '%d field(s) carried from the centre | %d row(s) with no centre row'
          % (matched, len(doc.get('matches') or []), withheld, carried, len(unmatched)))
    if unmatched:
        print('  no centre row for:', ', '.join(str(u) for u in unmatched[:10]))
    changed = bool(withheld or carried)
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

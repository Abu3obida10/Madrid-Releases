#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""A postponed fixture is ONE row: the new key and the new date, with the old key kept in legacy_keys.

Owner 2026-12-06 04:19Z, from a QA finding the user could see: Olympiacos x AEK and Orlando Pirates x
Stellenbosch each showed twice, on two different days. A postponement that writes the rescheduled
fixture without retiring the old row leaves the user looking at the same match on two days.

Rule applied here:
  * a candidate group is rows that share the same Arabic side pair, where at least one row is
    `status: postponed` - the postponement is what makes two rows the same fixture;
  * the survivor is the row that carries a kickoff (exactly one such row), otherwise the row with the
    newest `date`;
  * two rows with DIFFERENT kickoffs are not merged - that is two fixtures or an unresolved
    contradiction, and it is reported instead;
  * the retired rows' match_keys are unioned into the survivor's legacy_keys, so a key-joined file
    still finds the row;
  * the survivor keeps `status: postponed`.

Guard: refuses to write when more than 6 rows would be retired, so a systematic breakage is reported
rather than published.
"""
import json
import sys

FILES = ['/downloads/match_channels.json', '/downloads/match_center.json']
LIMIT = 6


def norm(s):
    return ' '.join(str(s or '').split()).strip()


def key_of(r):
    return r.get('match_key')


def group_key(r):
    return (norm(r.get('home_ar') or r.get('home_name_ar')), norm(r.get('away_ar') or r.get('away_name_ar')))


def pair_of(r):
    k = r.get('match_key') or ''
    parts = k.split('|')
    return tuple(parts[-2:]) if len(parts) >= 4 else None


def main():
    total_retired = 0
    plan = []
    docs = {}
    # ids the published channel row uses for a fixture are the ones the app already joins on, so a
    # centre row carrying those same ids is the row to keep when two rows survive the same kickoff.
    channel_pairs = set()
    for path in FILES:
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except FileNotFoundError:
            continue
        rows = doc.get('matches') or []
        groups = {}
        for i, r in enumerate(rows):
            g = group_key(r)
            if not g[0] or not g[1]:
                continue
            groups.setdefault(g, []).append(i)
        retire = set()
        for g, idxs in groups.items():
            if len(idxs) < 2:
                continue
            members = [rows[i] for i in idxs]
            if not any((m.get('status') or '') == 'postponed' for m in members):
                continue
            kicks = {m.get('kickoff_utc') for m in members if m.get('kickoff_utc')}
            if len(kicks) > 1:
                plan.append(('SKIP-ambiguous-kickoff', path, g, [key_of(m) for m in members], sorted(kicks)))
                continue
            with_kick = [i for i in idxs if rows[i].get('kickoff_utc')]
            if len(with_kick) == 1:
                keep = with_kick[0]
            else:
                keep = max(idxs, key=lambda i: (pair_of(rows[i]) in channel_pairs,
                                                rows[i].get('kickoff_utc') or '',
                                                rows[i].get('date') or ''))
            for i in idxs:
                if i == keep:
                    continue
                retire.add(i)
                plan.append(('retire', path, g, key_of(rows[i]), key_of(rows[keep])))
            # survivor carries the retired keys and stays postponed
            lg = rows[keep].setdefault('legacy_keys', [])
            if not isinstance(lg, list):
                lg = rows[keep]['legacy_keys'] = []
            for i in idxs:
                if i == keep:
                    continue
                k = key_of(rows[i])
                if k and k not in lg:
                    lg.append(k)
                for old in rows[i].get('legacy_keys') or []:
                    if old not in lg:
                        lg.append(old)
            rows[keep]['status'] = 'postponed'
            # a postponed fixture with no kickoff can only be placed by its date: the survivor takes the
            # newest date in the group, which is the rescheduled day the source last reported.
            if rows[keep].get('kickoff_utc'):
                # the date must agree with the row's own kickoff, or the card lands on the wrong day
                kd = rows[keep]['kickoff_utc'][:10]
                if kd and kd != rows[keep].get('date'):
                    rows[keep]['date'] = kd
            if not rows[keep].get('kickoff_utc'):
                newest = max((rows[i].get('date') or '') for i in idxs)
                if newest and newest != rows[keep].get('date'):
                    rows[keep]['date'] = newest
        if 'match_channels' in path:
            for r in rows:
                pr = pair_of(r)
                if pr:
                    channel_pairs.add(pr)
        if retire:
            doc['matches'] = [r for i, r in enumerate(rows) if i not in retire]
            docs[path] = doc
            total_retired += len(retire)

    for p in plan:
        print('  %-22s %s' % (p[0], ' | '.join(str(x) for x in p[1:])))
    if total_retired > LIMIT:
        print('merge_postponed_duplicates: REFUSED, %d rows would be retired (limit %d)' % (total_retired, LIMIT))
        return 1
    for path, doc in docs.items():
        json.dump(doc, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('merge_postponed_duplicates: %d row(s) retired across %d file(s)' % (total_retired, len(docs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

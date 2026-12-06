#!/usr/bin/env python3
"""Make match_center a projection of match_channels, matched by TEAMS + DATE (never by match_key).

Where it runs (owner, 2026-12-06 01:39Z, correcting the note that used to stand here): the PUBLISHER
cycle calls this after the centre has been built and before the commit that carries match_center.json.
The worker does not build the centre - it downloads the committed file - so a projection written
anywhere else never reaches the app. Run it BEFORE the centre build and that build overwrites it.

Rules:
  * identity is (date, normalised home, normalised away). match_key is NOT identity: 13 fixtures live in
    both files under two different keys (centre `ca-osasuna|elche-cf`, channels `x01a1a1|xf792c0`).
  * a channel fixture missing from the centre is ADDED, using its own match_key.
  * a channel fixture already in the centre under another key is MERGED into the centre key (the centre key
    wins); missing channel fields are filled, live fields are never touched.
  * nothing is removed. A centre row that is not in the channels gets `source: filgoal_only`.
  * channel_ar / broadcast_scope / commentator_ar are filled from the channel row only when empty.
"""
import datetime as dt
import json
import re
import sys
import unicodedata

CH = 'match_channels.json'
CENTER = 'match_center.json'


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


def ident(date, home, away):
    d = (date or '')[:10]
    return (d, norm(home), norm(away)) if d and home and away else None


def channel_of(row):
    # 2026-12-07: the card reads the merged result, not one source's pair. broadcasts[] is the merge of
    # every source (channel_merge.py), so it wins; pairs[] stays the fallback for a row the merge skipped.
    for b in row.get('broadcasts') or []:
        if b.get('channel'):
            return b
    for p in row.get('pairs') or []:
        if p.get('channel'):
            return p
    return {}


def disputed_of(row):
    return any(b.get('state') == 'disputed' for b in row.get('broadcasts') or [])


def main(argv):
    write = '--write' in argv
    ch = json.load(open(CH))
    ct = json.load(open(CENTER))
    rows = ct.get('matches') or []
    by_ident = {}
    for r in rows:
        k = ident(r.get('date') or (r.get('kickoff_utc') or '')[:10], r.get('home_ar'), r.get('away_ar'))
        if k:
            by_ident.setdefault(k, r)
    by_key = {r.get('match_key'): r for r in rows}

    added = merged = tagged = 0
    for m in ch.get('matches') or []:
        date = m.get('date') or (m.get('kickoff_utc') or '')[:10]
        home = m.get('home_name_ar') or m.get('home')
        away = m.get('away_name_ar') or m.get('away')
        k = ident(date, home, away)
        if not k:
            continue
        p = channel_of(m)
        target = by_ident.get(k)
        if target is None:
            target = {
                'match_key': m.get('match_key'), 'date': date[:10], 'kickoff_utc': m.get('kickoff_utc'),
                'competition_ar': m.get('competition'), 'competition_full_ar': None, 'round_ar': None,
                'home_ar': home, 'away_ar': away, 'home_team_id': None, 'away_team_id': None,
                'home_fotmob_id': None, 'away_fotmob_id': None,
                'status': m.get('status'), 'state': m.get('state_default'), 'score': None,
                'channel_ar': p.get('channel'), 'channel_disputed': None,
                'broadcast_scope': p.get('broadcast_scope'), 'commentator_ar': p.get('commentator'),
                'source': 'match_channels_projection',
            }
            rows.append(target)
            by_ident[k] = target
            by_key[target['match_key']] = target
            added += 1
            continue
        changed = False
        for field, value in (('channel_ar', p.get('channel')), ('broadcast_scope', p.get('broadcast_scope')),
                             ('commentator_ar', p.get('commentator')), ('kickoff_utc', m.get('kickoff_utc')),
                             ('competition_ar', m.get('competition'))):
            if value and not target.get(field):
                target[field] = value
                changed = True
        # the centre key stays the identity the app already holds; the channel key is kept beside it so a
        # stored key (favourite, last opened match) never dangles. Owner 2026-12-06 01:33Z.
        ck = m.get('match_key')
        if ck and ck != target.get('match_key'):
            legacy = target.setdefault('legacy_keys', [])
            if ck not in legacy:
                legacy.append(ck)
                changed = True
        if changed:
            merged += 1

    ch_idents = set()
    for m in ch.get('matches') or []:
        k = ident(m.get('date') or (m.get('kickoff_utc') or '')[:10], m.get('home_name_ar') or m.get('home'),
                  m.get('away_name_ar') or m.get('away'))
        if k:
            ch_idents.add(k)
    for r in rows:
        k = ident(r.get('date') or (r.get('kickoff_utc') or '')[:10], r.get('home_ar'), r.get('away_ar'))
        if k and k not in ch_idents and not r.get('source'):
            r['source'] = 'filgoal_only'
            tagged += 1

    print('project_center: channels %d rows | centre %d -> %d rows | added %d | merged %d | tagged filgoal_only %d'
          % (len(ch.get('matches') or []), len(ct.get('matches') or []), len(rows), added, merged, tagged))
    if write:
        # the published-at header the worker serves comes from this stamp, so it is written in the same
        # operation as the content (owner 2026-12-06 01:43Z): a new file with an old stamp reads as stale
        # to the guard, to the worker and to anyone watching, which is worse than no stamp at all.
        ct['updated_at'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        ct['matches'] = rows
        with open(CENTER, 'w', encoding='utf-8') as f:
            json.dump(ct, f, ensure_ascii=False, indent=1)
        print('written', CENTER)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

#!/usr/bin/env python3
"""Add the fixtures match_center has and match_channels does not.

Owner 2026-12-06 04:03Z: the projection ran one way only (channels -> centre), so a fixture that came in from the
live lane and never reached the channels file stayed invisible to the app. This adds the missing ones, under rules:

  1. never touch an existing row - a match_channels row is left exactly as it is
  2. identity is the two clubs plus the date, never the match_key (a kickoff correction moves the key)
  3. every added row carries origin=centre_fill, so each cycle can say how many rows came from here
  4. a fixture with no channel is still added, with empty broadcasts: showing up beats being correct-but-absent
  5. after adding, identities must equal rows and must have grown by exactly the number added, or nothing is written

Identity has to survive two Arabic spellings of one club. The first run of this script compared normalized names
only, so شالكه x دورتموند looked missing while شالكه x بوروسيا دورتموند sat in the file, and the nine near-copies it
added were then collapsed by the key rebuild - a net gain of one row and nine rows relabelled. So a side matches
when EITHER the source team ids are equal (the centre and the canon both carry them) OR one normalized name
contains the other. A suspected variant is skipped and printed, never added.
"""
import json
import re
import sys
import unicodedata

CH = '/downloads/match_channels.json'
CT = '/downloads/match_center.json'
MAX_ADD = 200


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s).translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


def similar(a, b):
    """Two Arabic spellings of one club: one name carries the other (شالكه / شالكه, دورتموند / بوروسيا دورتموند)."""
    if not a or not b:
        return False
    return a == b or (len(min(a, b, key=len)) >= 3 and (a in b or b in a))


def cids(m):
    """The two source team ids a row carries, as a set, from canon (ys:) and from explicit id fields."""
    out = set()
    for part in (m.get('canon') or '').split('|')[1:]:
        if part.startswith('ys:'):
            out.add(part[3:])
    for k in ('home_team_id', 'away_team_id'):
        if m.get(k):
            out.add(str(m[k]))
    return out


def side_cid(name_ar, team_id):
    """The source team id when the centre has one, else a name placeholder. An id is never derived from a name."""
    if team_id:
        return 'ys:%s' % team_id
    return 'n:%s' % norm(name_ar)


def from_centre(r):
    kick = r.get('kickoff_utc') or ''
    date = kick[:10] or (r.get('date') or '')
    hc = side_cid(r.get('home_ar'), r.get('home_team_id'))
    ac = side_cid(r.get('away_ar'), r.get('away_team_id'))
    hhmm = kick[11:16] if len(kick) >= 16 else ''
    broadcasts = []
    if r.get('channel_ar'):
        broadcasts.append({'channel': r.get('channel_ar'), 'source': 'match_center'})
    return {
        'date': date,
        'kickoff_gmt': hhmm,
        'kickoff_utc': kick,
        'competition': r.get('competition_ar'),
        'home': r.get('home_ar'),
        'away': r.get('away_ar'),
        'home_name_ar': r.get('home_ar'),
        'away_name_ar': r.get('away_ar'),
        'home_aliases': [r.get('home_ar')] if r.get('home_ar') else [],
        'away_aliases': [r.get('away_ar')] if r.get('away_ar') else [],
        'pairs': [],
        'broadcasts': broadcasts,
        'channel_state': 'announced' if broadcasts else 'not_yet',
        'channel_note': 'from match_center' if broadcasts else 'match_center sees no channel yet',
        'kickoff_source': 'match_center',
        'kickoff_sources': {'match_center': kick} if kick else {},
        'status': 'single-source',
        'status_ar': None,
        'state_default': None,
        'match_state': None,
        'canon': '%s|%s|%s' % (kick, hc, ac),
        'match_key': '%s|%s|%s|%s' % (date, hhmm, hc, ac),
        'legacy_keys': [],
        'home_crest': None,
        'away_crest': None,
        'commentator_state': 'not_announced_yet',
        'commentator_note': None,
        'origin': 'centre_fill',
        'origin_source': 'match_center',
        'canon_unresolved': bool(hc.startswith('n:') or ac.startswith('n:')),
    }


def main():
    doc = json.load(open(CH, encoding='utf-8'))
    rows = doc.get('matches') or []
    centre = json.load(open(CT, encoding='utf-8')).get('matches') or []
    by_date = {}
    for m in rows:
        by_date.setdefault(m.get('date') or (m.get('kickoff_utc') or '')[:10], []).append(m)
    before_rows = len(rows)
    before_ids = len({(min(norm(m.get('home_name_ar')), norm(m.get('away_name_ar'))),
                       max(norm(m.get('home_name_ar')), norm(m.get('away_name_ar'))),
                       m.get('date') or (m.get('kickoff_utc') or '')[:10]) for m in rows})
    added, skipped = [], []
    for r in centre:
        # the kick-off is the canonical time; a centre row whose `date` field disagrees with it is a centre bug and
        # is skipped, not turned into a second fixture (Olympiacos x AEK arrived dated 12-05 with a 12-23 kick-off)
        date = (r.get('kickoff_utc') or '')[:10] or (r.get('date') or '')
        if (r.get('date') or '') and date and r.get('date') != date:
            skipped.append((r.get('home_ar'), r.get('away_ar'), r.get('date'), r.get('kickoff_utc')))
            continue
        h, a = norm(r.get('home_ar')), norm(r.get('away_ar'))
        if not h or not a:
            continue
        rid = {str(x) for x in (r.get('home_team_id'), r.get('away_team_id')) if x}
        found = False
        for m in by_date.get(date, []):
            mh, ma = norm(m.get('home_name_ar')), norm(m.get('away_name_ar'))
            if (rid and rid & cids(m)) or (similar(h, mh) and similar(a, ma)) or (similar(h, ma) and similar(a, mh)):
                found = True
                break
        if found:
            continue
        if (h, a) in [(norm(x.get('home_name_ar')), norm(x.get('away_name_ar'))) for x in added]:
            continue
        added.append(from_centre(r))
        if len(added) >= MAX_ADD:
            break
    for s in skipped:
        print('   ! skipped (centre date disagrees with its own kick-off): %s x %s date=%s kickoff=%s' % s)
    if not added:
        print('fill_channels_from_centre: nothing to add (%d rows, %d identities)' % (before_rows, before_ids))
        return 0
    rows.extend(added)
    after_ids = len({(min(norm(m.get('home_name_ar')), norm(m.get('away_name_ar'))),
                      max(norm(m.get('home_name_ar')), norm(m.get('away_name_ar'))),
                      m.get('date') or (m.get('kickoff_utc') or '')[:10]) for m in rows})
    if after_ids != before_ids + len(added) or after_ids != len(rows):
        print('REFUSED: identities %d -> %d with %d row(s) added (%d rows now). Nothing written.'
              % (before_ids, after_ids, len(added), len(rows)))
        return 1
    doc['matches'] = rows
    with open(CH, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('fill_channels_from_centre: %d row(s) added | identities %d -> %d | rows %d -> %d'
          % (len(added), before_ids, after_ids, before_rows, len(rows)))
    for x in added:
        print('   + %s x %s %s | channel %s' % (x['home_name_ar'], x['away_name_ar'], x['kickoff_utc'],
                                                (x['broadcasts'][0]['channel'] if x['broadcasts'] else '-')))
    return 0


if __name__ == '__main__':
    sys.exit(main())

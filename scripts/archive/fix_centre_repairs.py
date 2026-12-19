#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Two centre repairs the matcher proved: a stale key time, and a swapped id pair.

Owner 2026-12-06 04:11Z:
  - `2026-12-06|12:00|al-oruba|al-tai` carries kickoff_utc 12:20 and `2026-12-06|12:20|al-jeel|al-anwar` carries
    12:00: the kick-off is right (match_channels agrees with it on both), so the KEY is stale and is rebuilt from
    the kick-off, never the other way round.
  - `2027-01-07|20:00|manchester-united|newcastle-united` has the canon right and the two numeric ids swapped.
The canon is the reference for a side's identity, so the numbers follow the canon.
"""
import json
import re
import sys

CT = '/downloads/match_center.json'


def main():
    doc = json.load(open(CT, encoding='utf-8'))
    rows = doc.get('matches') or []
    key_fixed = id_fixed = 0
    for r in rows:
        mk = r.get('match_key') or ''
        k = r.get('kickoff_utc') or ''
        m = re.match(r'^(\d{4}-\d\d-\d\d)\|(\d\d:\d\d)\|(.+)$', mk)
        if m and len(k) >= 16 and m.group(2) != k[11:16]:
            new = '%s|%s|%s' % (m.group(1), k[11:16], m.group(3))
            r['match_key_previous'] = mk
            r['match_key'] = new
            key_fixed += 1
            print('  key rebuilt from the kick-off: %s -> %s' % (mk, new))
        c = (r.get('canon') or '').split('|')
        if len(c) == 3 and c[1].startswith('ys:') and c[2].startswith('ys:'):
            want = (int(c[1][3:]), int(c[2][3:]))
            have = (r.get('home_team_id'), r.get('away_team_id'))
            if have != want and sorted(x for x in have if x) == sorted(want):
                r['home_team_id'], r['away_team_id'] = want
                r['team_id_note'] = 'ids were swapped (%s, %s); the canon says %s' % (have[0], have[1], c[1:])
                id_fixed += 1
                print('  ids put back in canon order: %s %s -> %s' % (r.get('match_key'), have, want))
    if not (key_fixed or id_fixed):
        print('fix_centre_repairs: nothing to repair')
        return 0
    json.dump(doc, open(CT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('fix_centre_repairs: %d key(s) rebuilt, %d id pair(s) reordered' % (key_fixed, id_fixed))
    return 0


if __name__ == '__main__':
    sys.exit(main())

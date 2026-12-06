#!/usr/bin/env python3
"""Apply the alias patch: five clubs get their source id, and the crests that come with it.

Owner 2026-12-06 04:09Z. The patch names, for each club, the exact cid it replaces and how the id was verified
(competition + a published match row, or a unique latin name). This script does nothing else:

  - a canon side that normalizes to the patch's `from_cid` becomes `to_cid`, in match_channels and in match_center
  - match_center also gets `home_team_id` / `away_team_id` set to the id, because the app binds a crest to an id
  - a crest the patch carries is checked live (200 + image/*) and added to crests_by_id.json with its source
  - a club the patch leaves without an id is left on its `n:` cid and counted, never guessed
"""
import datetime
import json
import subprocess
import sys

sys.path.insert(0, '/downloads')
import team_identity as T

PATCH = '/downloads/team_alias_patch-b916f1b6.json'
CH = '/downloads/match_channels.json'
CT = '/downloads/match_center.json'
CRESTS = '/downloads/crests_by_id.json'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36'
NOW = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def cid_key(cid):
    """Compare a cid by its name part, normalized: the patch writes n:ايرزوروم سبور, a row may hold n:ايرزورومسبور."""
    return T.norm(cid.split(':', 1)[1]) if ':' in cid else T.norm(cid)


def apply_to_rows(rows, fix, centre):
    hit = 0
    want = cid_key(fix['from_cid'])
    to = fix['to_cid']
    for m in rows:
        c = (m.get('canon') or '').split('|')
        if len(c) != 3:
            continue
        side_idx = 1 if fix['side'] == 'home' else 2
        if cid_key(c[side_idx]) != want:
            continue
        c[side_idx] = to
        m['canon'] = '|'.join(c)
        m['alias_patch'] = 'canon %s -> %s (%s)' % (fix['from_cid'], to, fix.get('verified_by') or 'patch')
        if centre:
            m['home_team_id' if fix['side'] == 'home' else 'away_team_id'] = int(to.split(':')[1])
            m['home_team_id_source' if fix['side'] == 'home' else 'away_team_id_source'] = 'alias patch ' + to
        hit += 1
    return hit


def main():
    patch = json.load(open(PATCH, encoding='utf-8'))
    ch = json.load(open(CH, encoding='utf-8'))
    ct = json.load(open(CT, encoding='utf-8'))
    crests = json.load(open(CRESTS, encoding='utf-8'))
    total = 0
    for fix in patch['match_center_canon_fixes']:
        a = apply_to_rows(ch['matches'], fix, False)
        b = apply_to_rows(ct['matches'], fix, True)
        total += a + b
        print('  %-22s %-4s %-22s -> %-12s channels %d, centre %d'
              % (fix['match_key'][:22], fix['side'], fix['from_cid'], fix['to_cid'], a, b))
        url = fix.get('crest')
        if not url:
            continue
        code = subprocess.run(['curl', '-sS', '-o', '/dev/null', '-w', '%{http_code} %{content_type}',
                               '-A', UA, '--max-time', '20', url], capture_output=True, text=True).stdout.strip()
        if not (code.startswith('200') and 'image' in code):
            print('     crest not live: %s (%s)' % (url, code))
            continue
        tid = int(fix['to_cid'].split(':')[1])
        crests['teams'] = [t for t in crests['teams'] if int(t['ys_team_id']) != tid]
        crests['teams'].append({
            'ys_team_id': tid, 'name_ar': fix['from_cid'].split(':', 1)[1], 'crest': url,
            'crest_source': 'imgs.ysscores.com', 'crest_source_host': 'imgs.ysscores.com',
            'crest_source_page': 'alias patch %s' % patch['generated_at'],
            'read_at': NOW, 'why': 'carried by the alias patch, verified %s; checked live %s' % (fix.get('verified_by'), code),
        })
        print('     crest added for %s (%s)' % (fix['to_cid'], code))
    crests['count'] = len(crests['teams'])
    crests['checked_at'] = NOW
    json.dump(ch, open(CH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(ct, open(CT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(crests, open(CRESTS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('alias patch: %d side(s) rekeyed | %d club(s) left without an id (%d sides)'
          % (total, patch['summary']['clubs_without_id'], patch['summary']['sides_unresolved']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

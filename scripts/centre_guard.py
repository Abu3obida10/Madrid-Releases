#!/usr/bin/env python3
"""Guard: every fixture in match_channels must exist in match_center (identity = teams + date).

Owner 2026-12-06 01:37Z: the projection must live inside whatever builds match_center, not in a script
someone has to remember to call. That builder is not in this repo (the live lane writes the file), so until
it is fixed there, this guard makes the gap visible every cycle instead of silent: it prints the number of
channel fixtures the centre is missing and the source tags it found. It never writes anything.
"""
import json
import re
import sys
import unicodedata


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


def ident(date, home, away):
    d = (date or '')[:10]
    return (d, norm(home), norm(away)) if d and home and away else None


def main(argv):
    ch = json.load(open('match_channels.json'))
    ct = json.load(open('match_center.json'))
    centre = set()
    for m in ct.get('matches') or []:
        k = ident(m.get('date') or (m.get('kickoff_utc') or '')[:10], m.get('home_ar'), m.get('away_ar'))
        if k:
            centre.add(k)
    missing = []
    for m in ch.get('matches') or []:
        k = ident(m.get('date') or (m.get('kickoff_utc') or '')[:10],
                  m.get('home_name_ar') or m.get('home'), m.get('away_name_ar') or m.get('away'))
        if k and k not in centre:
            missing.append((m.get('home_name_ar'), m.get('away_name_ar'), m.get('kickoff_utc')))
    tagged = sum(1 for m in ct.get('matches') or [] if m.get('source') == 'filgoal_only')
    print('centre_guard: channels %d | centre %d | channel fixtures MISSING from the centre: %d | filgoal_only tags: %d'
          % (len(ch.get('matches') or []), len(ct.get('matches') or []), len(missing), tagged))
    for h, a, k in missing[:5]:
        print('   missing: %s - %s (%s)' % (h, a, k))
    return 0 if not missing else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

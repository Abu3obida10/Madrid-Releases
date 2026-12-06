#!/usr/bin/env python3
"""Guard: every fixture in match_channels must exist in match_center (identity = teams + date).

Where the gap closes (owner, 2026-12-06 01:39Z): the publisher cycle runs
`project_center_from_channels.py --write` after the centre is built and before the commit that carries
match_center.json, so this guard should read zero missing every cycle. It stays read-only and prints both
directions - channel fixtures the centre lacks, and centre fixtures no channel row backs - with the source
tags it found. It never writes anything.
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
    centre = {}
    for m in ct.get('matches') or []:
        k = ident(m.get('date') or (m.get('kickoff_utc') or '')[:10], m.get('home_ar'), m.get('away_ar'))
        if k:
            centre.setdefault(k, m)
    chan = {}
    for m in ch.get('matches') or []:
        k = ident(m.get('date') or (m.get('kickoff_utc') or '')[:10],
                  m.get('home_name_ar') or m.get('home'), m.get('away_name_ar') or m.get('away'))
        if k:
            chan.setdefault(k, m)
    missing = sorted(set(chan) - set(centre))
    only = sorted(set(centre) - set(chan))
    tagged = sum(1 for m in ct.get('matches') or [] if m.get('source') == 'filgoal_only')
    print('centre_guard: channels %d | centre %d | MISSING from the centre: %d | centre-only: %d | filgoal_only tags: %d'
          % (len(ch.get('matches') or []), len(ct.get('matches') or []), len(missing), len(only), tagged))
    for k in missing[:5]:
        m = chan[k]
        print('   missing: %s - %s (%s)' % (m.get('home_name_ar'), m.get('away_name_ar'), m.get('kickoff_utc')))
    for k in only[:5]:
        m = centre[k]
        print('   centre-only: %s - %s (%s)' % (m.get('home_ar'), m.get('away_ar'), m.get('kickoff_utc')))
    return 0 if not missing else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

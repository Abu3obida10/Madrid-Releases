#!/usr/bin/env python3
"""Guard: every fixture in match_channels must exist in match_center, under one identity and one name.

Where the gap closes (owner, 2026-12-06 01:39Z): the publisher cycle runs
`project_center_from_channels.py --write` after the centre is built and before the commit that carries
match_center.json, so this guard should read zero missing every cycle. It stays read-only and prints both
directions - channel fixtures the centre lacks, and centre fixtures no channel row backs - with the source
tags it found. It never writes anything.
"""
import collections
import json
import os
import re
import sys

import guard_baseline

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity  # noqa: E402
import unicodedata


# One identity for every lane: scripts/match_identity.py.
norm = match_identity.norm_team
ident = match_identity.fixture_key


def _kickoff_of(row):
    return row.get('kickoff_utc') or ''


def compare(ch, ct):
    """Every fixture on both sides, as three lists instead of one.

    Owner 2026-12-08 (parent): a pair that differs only in the name is not a missing fixture. One list held three
    different defects and made two of them look like the third - eleven fixtures that were present under one
    match_key read as absent, eleven others read as invented, and the two rows whose own kickoff contradicts the
    key they are filed under were invisible. Identity comes from match_identity.identity_of, which is the one rule
    both lanes compute.
    """
    centre, chan = {}, {}
    for m in ct.get('matches') or []:
        k = match_identity.identity_of(m)
        if k:
            centre.setdefault(k, m)
    for m in ch.get('matches') or []:
        k = match_identity.identity_of(m)
        if k:
            chan.setdefault(k, m)
    missing = sorted(set(chan) - set(centre))
    only = sorted(set(centre) - set(chan))
    name_diff, kick_diff = [], []
    for k in sorted(set(chan) & set(centre)):
        a, b = chan[k], centre[k]
        names_a = (norm(a.get('home_name_ar') or a.get('home')), norm(a.get('away_name_ar') or a.get('away')))
        names_b = (norm(b.get('home_ar')), norm(b.get('away_ar')))
        if names_a != names_b:
            name_diff.append((k, a, b))
        if k[0] == 'key' and k[2] != 'NA':
            for side, row in (('channels', a), ('centre', b)):
                ko = _kickoff_of(row)
                # A row with no kickoff is not disagreeing with its key; it is saying it does not know yet,
                # which the key already encodes as NA. Only a stated kickoff can contradict the key.
                if ko and (ko[:10], ko[11:16]) != (k[1], k[2]):
                    kick_diff.append((k, side, row))
    return chan, centre, missing, only, name_diff, kick_diff, team_names(ch, ct)


def key_time_row_silent(rows):
    """Rows whose own key states a kickoff time while the row says it does not know.

    Owner 2026-12-09 (parent): `kickoff_vs_key` asks the opposite question - a row that states a time its key
    does not - so the row that stays silent under a key carrying HH:MM was measured by nothing at all. It is the
    third case of the same fact: the key says 15:45, the row says `kickoff_utc: None`. Measured on the centre at
    2026-12-09T07:00Z: 9 rows, three of them Moroccan 2026-12-07|17:00 fixtures and one a postponed key.
    """
    out = []
    for m in rows or []:
        k = match_identity.identity_of(m)
        if not k or k[0] != 'key':
            continue
        if not re.match(r'^\d\d:\d\d$', str(k[2] or '')):
            continue
        if not str(m.get('kickoff_utc') or '').strip():
            out.append((k, m))
    return out


def team_names(ch, ct):
    """Team ids that print more than one Arabic name, whichever lane prints them.

    Owner 2026-12-08 (parent): the name is a property of the team, so one team id printing two names is the defect
    itself - and it is invisible to a per-fixture comparison, because each fixture only ever shows one of them.
    Measured when this was added: 61 ids carried more than one spelling across the two files and 51 of them were
    split inside the centre alone, so the fixture-level check could not see them at all.
    """
    seen = collections.defaultdict(collections.Counter)
    for m in ct.get('matches') or []:
        for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            tid, name = m.get(idf), m.get(nmf)
            if tid and name:
                seen[str(tid)][name] += 1
    for m in ch.get('matches') or []:
        parts = str(m.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        for tid, name in ((parts[2], m.get('home_name_ar')), (parts[3], m.get('away_name_ar'))):
            if tid.startswith('ys:') and name:
                seen[tid[3:]][name] += 1
    return sorted(((tid, c) for tid, c in seen.items() if len(c) > 1),
                  key=lambda x: (-sum(x[1].values()), x[0]))


def main(argv):
    ch = json.load(open('match_channels.json'))
    ct = json.load(open('match_center.json'))
    chan, centre, missing, only, name_diff, kick_diff, two_names = compare(ch, ct)
    tagged = sum(1 for m in ct.get('matches') or [] if m.get('source') == 'filgoal_only')
    print('centre_guard: channels %d | centre %d | MISSING: %d | centre-only: %d | same match two names: %d'
          ' | kickoff disagrees with its key: %d | one team id with two names: %d | filgoal_only tags: %d'
          % (len(ch.get('matches') or []), len(ct.get('matches') or []), len(missing), len(only),
             len(name_diff), len(kick_diff), len(two_names), tagged))
    for k in missing[:40]:
        m = chan[k]
        print('   missing: %s - %s (%s) key=%s' % (m.get('home_name_ar'), m.get('away_name_ar'),
                                                   _kickoff_of(m) or 'none', m.get('match_key')))
    for k in only[:40]:
        m = centre[k]
        print('   centre-only: %s - %s (%s) key=%s' % (m.get('home_ar'), m.get('away_ar'),
                                                       _kickoff_of(m) or 'none', m.get('match_key')))
    for k, a, b in name_diff[:40]:
        print('   two names: %s - %s (channels) vs %s - %s (centre) key=%s|%s'
              % (a.get('home_name_ar'), a.get('away_name_ar'), b.get('home_ar'), b.get('away_ar'), k[1], k[2]))
    for k, side, row in kick_diff[:40]:
        print('   kickoff vs key: %s says %s, its key says %s|%s (%s - %s)'
              % (side, _kickoff_of(row) or 'none', k[1], k[2],
                 row.get('home_ar') or row.get('home_name_ar'), row.get('away_ar') or row.get('away_name_ar')))
    silent = key_time_row_silent(ct.get('matches') or [])
    for k, m in silent[:40]:
        print('   key states a time, row is silent: key %s|%s (%s - %s) kickoff_utc=%r'
              % (k[1], k[2], m.get('home_ar'), m.get('away_ar'), m.get('kickoff_utc')))
    for tid, names in two_names[:40]:
        print('   two names for ys:%s: %s' % (tid, ' | '.join('%s x%d' % (n, k) for n, k in names.most_common())))
    for name, n in (('missing', len(missing)), ('centre-only', len(only)),
                    ('two names', len(name_diff)), ('kickoff vs key', len(kick_diff)),
                    ('one id two names', len(two_names))):
        if n > 40:
            print('   ... %d %s not printed' % (n - 40, name))
    # Owner 2026-12-09 (parent): the two standing numbers are recorded in scripts/centre_guard.baseline and the guard
    # falls when either grows. They are what made this lane red on every run - one fixture the channels file has and
    # the centre does not, and thirteen matches the two files name differently - so they are held at today's size
    # instead of being cleared before anything else can be seen.
    ok = guard_baseline.compare('centre_guard',
                                {'missing': len(missing), 'centre_only': len(only), 'two_names': len(name_diff),
                                 'kickoff_vs_key': len(kick_diff), 'one_id_two_names': len(two_names),
                                 # Owner 2026-12-09 (parent): a separate number from kickoff_vs_key, because
                                 # that one measures the opposite direction and merging them would hide both.
                                 'key_declares_time_row_silent': len(silent)},
                                guard_baseline.path_for(__file__))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

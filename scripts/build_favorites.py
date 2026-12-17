#!/usr/bin/env python3
"""Rebuild favorites_fixtures.json from the feeds we already own.

Parent 2026-12-06 00:23Z: do not build a new FotMob/FilGoal/BBC reader. Derive the favourites feed from
match_center + match_channels for the user's chosen teams: same teams, same kickoffs, and the channel.
Fill kickoff_sources where the channels lane has it, leave the rest null with kickoff_agreement="unknown",
and never invent a consensus. A frozen file that dies on 2026-12-18 is worse than a fresh file whose
uncertain fields are labelled.

Team identity: the three favourite teams are resolved to canon team ids (cid) by slug from the channels file
itself, so a name variant ("مان يونايتد" vs "مانشستر يونايتد", "أسكو كارا" vs "أسكو دو كارا") cannot lose a
fixture. Only a slug that maps to exactly one cid is used; a team with no unambiguous cid falls back to the
cid recorded at 2026-12-06T00:24Z and says so in the file.

Usage: build_favorites.py [--write]     (default: report only)
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_identity as M  # noqa: E402  one identity for every lane
import name_the_s365_id  # one place names the 365 match number, so the writers cannot disagree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _path(name, env):
    """Where the file lives: an explicit env override, then /downloads if it is there, then the repo.

    The two absolute /downloads paths made this builder sandbox-only, which is why no lane ever called it
    from CI - the file stopped being written when the sandbox that ran it went away. The repo is the
    default now, so a workflow can run the same builder the sandbox does.
    """
    return os.environ.get(env) or (os.path.join('/downloads', name)
                                   if os.path.exists(os.path.join('/downloads', name))
                                   else os.path.join(ROOT, name))


MC = _path('match_channels.json', 'FAVORITES_CHANNELS')
OUT = _path('favorites_fixtures.json', 'FAVORITES_OUT')

HORIZON_DAYS = 14
TEAMS = ['real_madrid', 'al_ahly', 'man_utd']
NAMES_AR = {'real_madrid': 'ريال مدريد', 'al_ahly': 'الأهلي', 'man_utd': 'مانشستر يونايتد'}
SLUGS = {'real_madrid': 'real-madrid', 'al_ahly': 'al-ahly-egypt', 'man_utd': 'manchester-united'}
# read from match_channels.canon at 2026-12-06T00:24Z; only used when the slug lookup finds nothing
CID_FALLBACK = {'real_madrid': 'ys:8633', 'al_ahly': 'ys:179097', 'man_utd': 'ys:10260'}


def cids_from_slugs(rows):
    """slug -> cid, only where the channels file itself maps that slug to exactly one cid."""
    seen = {}
    for r in rows:
        can = r.get('canon')
        if not can or can.count('|') != 2:
            continue
        _, hc, ac = can.split('|')
        for slug, cid in ((r.get('home_slug'), hc), (r.get('away_slug'), ac)):
            if not slug:
                continue
            seen.setdefault(slug, set()).add(cid)
    return {s: next(iter(v)) for s, v in seen.items() if len(v) == 1}


def broadcasts_of(row):
    if 'broadcasts' in row:
        return row['broadcasts']
    out, seen = [], set()
    for p in (row.get('pairs') or []):
        key = (p.get('platform'), p.get('channel'), p.get('commentator'))
        if key in seen or not (key[1] or key[2]):
            continue
        seen.add(key)
        out.append({'platform': p.get('platform'), 'channel': p.get('channel'),
                    'commentator_ar': p.get('commentator')})
    return out


CARRY_FIELDS = ('fotmob_match_id', 'filgoal_id', 'filgoal_url', 'fotmob_home_id', 'fotmob_away_id')


def previous_by_key():
    """Per-fixture identity fields already read from FilGoal/FotMob by the old builder, kept per match_key.
    These are stable identifiers for the same fixture, so dropping them would break deep links for no gain;
    they are carried with a marker instead of being silently lost or invented."""
    try:
        old = json.load(open(OUT))
    except Exception:
        return {}
    return {m.get('match_key'): m for m in old.get('matches') or [] if m.get('match_key')}


def agreement(src):
    """(agreement, evidence count) over either shape of kickoff_sources.

    2026-12-10: match_channels.json carries kickoff_sources as a list of evidence records
    ({kind, feed, value_utc, read_at_utc, ...}) on the rows the day listing has read, and as absent on the rest.
    This function read it as a {source: value} dict, so the first row that carried evidence raised AttributeError
    and the whole build died - which is why a file with a daily builder could not be rebuilt by hand either.
    The values compared are the same either way: one kickoff per source, and the count of sources.
    """
    if not src:
        return 'unknown', 0
    if isinstance(src, list):
        vals = {e.get('value_utc') for e in src if isinstance(e, dict) and e.get('value_utc')}
        n = sum(1 for e in src if isinstance(e, dict))
    else:
        vals = {v for v in src.values() if v}
        n = len(src)
    if len(vals) <= 1:
        return 'agree', n
    return 'disagree', n


def main():
    write = '--write' in sys.argv
    doc = json.load(open(MC))
    rows = doc['matches']
    slug2cid = cids_from_slugs(rows)
    team_cid, cid_note = {}, {}
    for t in TEAMS:
        cid = slug2cid.get(SLUGS[t])
        if cid:
            team_cid[t] = cid
            cid_note[t] = 'resolved by slug %s in match_channels.canon' % SLUGS[t]
        else:
            team_cid[t] = CID_FALLBACK[t]
            cid_note[t] = 'fallback cid recorded 2026-12-06T00:24Z (slug %s not unique/absent)' % SLUGS[t]

    today = datetime.datetime.utcnow().date()
    lo = today.isoformat()
    hi = (today + datetime.timedelta(days=HORIZON_DAYS - 1)).isoformat()

    prev_index = previous_by_key()
    try:
        carried_at = json.load(open(OUT)).get('generated_at')
    except Exception:
        carried_at = None
    matches, seen_keys = [], set()
    keyless = 0
    for r in rows:
        can = r.get('canon')
        if not can or can.count('|') != 2:
            continue
        _, hc, ac = can.split('|')
        team = next((t for t in TEAMS if team_cid[t] in (hc, ac)), None)
        if not team:
            continue
        date = r.get('date') or (r.get('kickoff_utc') or '')[:10]
        if not date or not (lo <= date <= hi):
            continue
        # A row with no match_key has no key the centre can resolve, and the canon is a
        # different shape (kickoff|home|away) - using it as a key publishes a string no reader can join. The row
        # is still published; it just does not index or dedupe by a key it does not have, and the count is said
        # out loud instead of hidden behind a fallback.
        key = r.get('match_key') or None
        if not key:
            keyless += 1
        if key and key in seen_keys:
            continue
        if key:
            seen_keys.add(key)
        oldrow = (prev_index.get(key) or {}) if key else {}
        carried = {}
        for f in CARRY_FIELDS:
            if r.get(f) in (None, '') and oldrow.get(f) not in (None, ''):
                carried[f] = oldrow[f]
        src = r.get('kickoff_sources') or None
        agr, cnt = agreement(src)
        bs = broadcasts_of(r)
        row_out = {
            'date': date,
            'kickoff_gmt': (r.get('kickoff_utc') or '')[11:16],
            'kickoff_utc': r.get('kickoff_utc'),
            'competition': r.get('competition'), 'competition_ar': r.get('competition'),
            'home': r.get('home_name_ar') or r.get('home'),
            'away': r.get('away_name_ar') or r.get('away'),
            'team': team,
            'status': r.get('status'),
            'pairs': [{'channel': b['channel'], 'commentator': b['commentator_ar'],
                       'platform': b['platform'], 'sources': src} for b in bs],
            'broadcasts': bs,
            'commentator_state': r.get('commentator_state'),
            'kickoff_sources': src,
            'kickoff_source_count': cnt,
            'kickoff_agreement': agr,
            'kickoff_note': ('per-source kickoff evidence carried from match_channels.json' if src else
                             'no per-source kickoff evidence in match_channels.json for this fixture: '
                             'kickoff_utc is the channels lane resolution, not a claimed two-source confirmation'),
            'fotmob_match_id': r.get('fotmob_match_id'),
            'filgoal_id': r.get('filgoal_id'),
            'filgoal_url': r.get('filgoal_url'),
            'fotmob_home_id': r.get('fotmob_home_id'),
            'fotmob_away_id': r.get('fotmob_away_id'),
            'ys_match_id': r.get('ys_match_id'),
            'match_key': r.get('match_key'),
            'canon': can,
            'home_slug': r.get('home_slug'),
            'away_slug': r.get('away_slug'),
            # the same key shape, carrying names instead of ids: the key an older app version computed from the
            # Arabic labels. Formatted by match_identity like every other key in the tree.
            'legacy_match_key_ar': M.match_key(date, (r.get('kickoff_utc') or '')[11:16],
                                               r.get('home_name_ar') or r.get('home'),
                                               r.get('away_name_ar') or r.get('away')),
            'slug_source': 'match_channels.json (home_slug/away_slug as published by the channels lane)',
        }
        for f, v in carried.items():
            row_out[f] = v
        if carried:
            row_out['carried_from'] = ('favorites_fixtures.json @ %s (same match_key): %s'
                                       % (carried_at, ', '.join(sorted(carried))))
        matches.append(row_out)
    matches.sort(key=lambda m: (m['kickoff_utc'] or '', m['match_key'] or ''))

    out = {
        'schema': 'favorites-fixtures/1',
        'generated_at': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
        'kickoff_tz': 'UTC',
        'horizon_days': HORIZON_DAYS,
        'covers': '%s to %s (rolling %d-day window, rebuilt from the feeds every cycle)' % (lo, hi, HORIZON_DAYS),
        'teams': TEAMS,
        'team_names_ar': NAMES_AR,
        'team_ids': team_cid,
        'team_id_note': cid_note,
        'policy': ('kickoff_utc is the channels lane resolution from match_channels.json. Per-source kickoff '
                   'evidence is carried in kickoff_sources where the lane has it (kickoff_agreement computed '
                   'from those values); where it does not, kickoff_agreement is "unknown" and no consensus is '
                   'claimed. Channels come from match_channels.broadcasts: every platform/channel/commentator '
                   'pair known for the fixture, deduped on the triple.'),
        'sources': {
            # legacy keys kept on purpose: a consumer that keys on them must not break, and the
            # regression guard reads a dropped key as a lost field. Each says what it now is.
            'filgoal': 'not read by this file since 2026-12-06T00:24Z - the derived file carries per-source '
                       'kickoff evidence only where match_channels has it (kickoff_sources)',
            'fotmob': 'not read by this file since 2026-12-06T00:24Z - fixture ids are carried per match_key '
                      'from the previous build, never re-read',
            'bbc_sport': 'not read by this file since 2026-12-06T00:24Z',
            'arbkoora': 'not read by this file since 2026-12-06T00:24Z',
            'kooora': 'not read by this file since 2026-12-06T00:24Z',
            'match_channels': 'channels lane file in this repo (channels + per-source kickoff evidence)',
            'match_center': 'fixture list and state (worker lane) - reaches this file through the channels lane',
            'note': 'derived file: no FotMob/FilGoal/BBC read of its own since 2026-12-06T00:24Z',
        },
        'matches': matches,
    }
    # 2026-12-17: this file copies `ys_match_id` from the row it derives from. The copy is stamped here so the
    # 365 number is named beside the value it copies, and no source is invented: a copy knows only what it copied.
    name_the_s365_id.stamp(matches)
    out.pop('channel_note', None)  # 2026-12-07: no note in a served file
    if write:
        json.dump({k: v for k, v in out.items() if k != 'channel_note'},
                  open(OUT, 'w'), ensure_ascii=False, indent=1)
        print('written', OUT)
    per = {t: sum(1 for m in matches if m['team'] == t) for t in TEAMS}
    print('window %s..%s matches=%d %s kickoff_sources=%d agreement=%s broadcasts=%d' % (
        lo, hi, len(matches), per,
        sum(1 for m in matches if m['kickoff_sources']),
        {a: sum(1 for m in matches if m['kickoff_agreement'] == a) for a in ('agree', 'disagree', 'unknown')},
        sum(len(m['broadcasts']) for m in matches)))
    print('team cids', team_cid)
    if keyless:
        print('rows published without a match_key (no key for a reader to join on): %d' % keyless)
    return 0


if __name__ == '__main__':
    sys.exit(main())

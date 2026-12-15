#!/usr/bin/env python3
"""Write a lineup shard under lineups/ from ESPN's Summary API, for fixtures no other source has written.

Why this exists (parent 2026-12-13 01:38): the lane that used to write most of these shards read fotmob.com, which
is a banned host in this repo, and that read is now refused. Measured the same night: 366 of the 806 published
fixtures carry a shard with eleven starters a side, and 350 of the 434 shards came from that lane. Closing it
without a replacement would take coverage down to the 84 shards expected_lineups writes. ESPN's Summary API answers
with both XIs once a match is under way - 301 of the 643 fixtures this repo binds to an ESPN event - so a permitted
source covers the same set the banned one did.

What it does, one row at a time, from data/espn_event_map.json and data/espn_match_source.json (both written by
scripts/fetch_espn_summary.py):
  * reads the centre for the fixture's own team ids, so the shard joins to the same ids the app already holds;
  * writes lineups/<name>.json in the schema the tree already uses (match-lineup/1), with lineup_source "espn", the
    ESPN summary URL as source_url, and the read time the summary was actually read at;
  * merges its own row into lineups_index.json through lineup_index_merge, so another lane's write during this run
    is not overwritten.

What it will not do:
  * write a shard from a partial sheet. Both sides must carry eleven starters; anything less is not written at all,
    because a half sheet reads as an announced XI that is missing five names;
  * overwrite a shard that already exists. A sheet from expected_lineups carries a coach, Arabic names and a source
    this one cannot match, and replacing it with eleven Latin names would be a downgrade. The disagreement is
    recorded in data/espn_lineup_conflicts.json instead, with both sides' formation and the source each came from;
  * invent an Arabic name, a photo or a pitch coordinate. ESPN carries none of them here: name_ar stays null with
    name_ar_source "missing", photo_missing is true, x and y are null - the same shape the tree already uses for a
    field a source does not have;
  * fill a referee. ESPN publishes no soccer officials (see data/espn_match_source.json -> officials).

Usage: write_espn_lineups.py [--write] [--centre PATH] [--lineups DIR] [--now ISO]
Exit 0 when the inputs were readable, 2 when they were not (nothing written).
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)
from lineup_index_merge import merge_entries  # noqa: E402  the one rule for writing the shared index

CENTRE = os.path.join(ROOT, 'match_center.json')
MAP = os.path.join(ROOT, 'data', 'espn_event_map.json')
SOURCE = os.path.join(ROOT, 'data', 'espn_match_source.json')
CONFLICTS = os.path.join(ROOT, 'data', 'espn_lineup_conflicts.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
LINEUP_DIR = os.path.join(ROOT, 'lineups')
UNCOVERED = os.path.join(ROOT, 'data', 'lineups_source_not_covering.json')
MIN_STARTERS = 11

# Hosts this repo does not take data from. A shard whose own source is one of these does not stay on screen: it is
# replaced when ESPN has both XIs, and withdrawn when it does not. The two are treated the same way because the
# reason is the same - a sheet from a host the repo refuses cannot be the sheet that is shown.
# Owner 2026-12-15 11:38 Cairo (parent): no host is banned; the list is kept empty so the check below stays a
# no-op rather than a second policy that disagrees with publish_guard.py.
BANNED_HOSTS = ()

# A sheet from one of these is kept. The owner's rule (2026-12-13 01:44): a permitted source that already wrote the
# sheet stays, and ESPN does not take its place; a disagreement on the formation is recorded instead of settled.
KEEP_SOURCES = ('365scores', 'optaSdapi', 'enetpulse', 'curated', 'expected_lineups')


def source_hosts(doc):
    """Every host this shard names as the place its data came from."""
    hosts = set()

    def add(value):
        if isinstance(value, str) and '://' in value:
            hosts.add(value.split('/')[2].lower())

    add(doc.get('source_url'))
    for side in ('home', 'away'):
        block = doc.get(side) or {}
        add((block.get('venue') or {}).get('source_url'))
        for group in ('starters', 'bench'):
            for player in block.get(group) or []:
                add(player.get('source_url'))
    value = doc.get('lineup_source')
    if isinstance(value, str):
        hosts.add(value.lower())
    return hosts


def banned_host(doc):
    """The banned host this shard's data came from, or None."""
    for host in source_hosts(doc):
        for banned in BANNED_HOSTS:
            if host == banned or host.endswith('.' + banned) or banned in host:
                return banned
    return None


def attributable(doc):
    """Whether this shard names a source the repo accepts. source_unknown is not a source, and neither is a
    banned host, so neither sheet keeps its place."""
    if banned_host(doc):
        return False
    source = doc.get('lineup_source')
    if not source or source == 'source_unknown':
        return False
    return True


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def shard_name(match_key, taken):
    """The name lineups/ already uses for this fixture, else the key with everything that is not a letter or a
    digit turned into an underscore. A name the tree already has wins: the same sheet under two names is two
    files the index can only point at one of."""
    if match_key in taken:
        return taken[match_key]
    return ''.join(ch if ch.isalnum() else '_' for ch in match_key).strip('_') + '.json'


def existing_shard_names():
    """match_key -> the file under lineups/ that already carries it, from the index first, then the documents."""
    taken = {}
    if os.path.exists(INDEX):
        for key, ent in (load(INDEX).get('matches') or {}).items():
            f = (ent or {}).get('file')
            if f:
                taken[key] = os.path.basename(f)
    if os.path.isdir(LINEUP_DIR):
        for name in sorted(os.listdir(LINEUP_DIR)):
            if not name.endswith('.json'):
                continue
            try:
                doc = load(os.path.join(LINEUP_DIR, name))
            except (OSError, ValueError):
                continue
            key = doc.get('match_key')
            if key:
                taken.setdefault(key, name)
    return taken


def shards_from_banned_hosts(taken):
    """match_key -> (file, host) for every shard on disk whose own data came from a banned host."""
    out = {}
    for key, name in taken.items():
        path = os.path.join(LINEUP_DIR, name)
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        if doc.get('withdrawn'):
            continue
        host = banned_host(doc)
        if host:
            out[key] = (path, host)
    return out


# ESPN names a position by where the player stands in his own formation - 'CD-L', 'AM-R', 'CF-L' - and the tree's
# vocabulary is the four groups every reader already understands. Owner 2026-12-13 (parent 11:20): the lane wrote
# ESPN's abbreviation straight into `position`, so every starter on an ESPN sheet had no group, the predicted-XI pool
# could not field a legal shape from a team whose recent sheets were ESPN's, and a rebuild of
# predicted_lineups_history.json on 2026-12-13 would have labelled 157 of 731 sides where the published file
# labelled 720 of 721. The abbreviation is kept on the row as `position_source_value`; `position` is the group.
POSITION_GROUP = {
    # a row that already carries a group is its own answer, so the map is idempotent
    'GK': 'GK', 'DF': 'DF', 'MF': 'MF', 'FW': 'FW',
    'G': 'GK',
    'CD': 'DF', 'CD-L': 'DF', 'CD-R': 'DF', 'SW': 'DF', 'LB': 'DF', 'RB': 'DF', 'LWB': 'DF', 'RWB': 'DF',
    'DM': 'MF', 'CM': 'MF', 'CM-L': 'MF', 'CM-R': 'MF', 'M': 'MF', 'AM': 'MF', 'AM-L': 'MF', 'AM-R': 'MF',
    'LM': 'MF', 'RM': 'MF',
    'F': 'FW', 'CF': 'FW', 'CF-L': 'FW', 'CF-R': 'FW', 'LF': 'FW', 'RF': 'FW', 'RCF': 'FW', 'LCF': 'FW',
}


def position_group(value):
    """The four-group position for an ESPN position string, or None when ESPN sent one this map does not know."""
    if not value:
        return None
    text = str(value).strip().upper()
    if text in POSITION_GROUP:
        return POSITION_GROUP[text]
    # a suffix this map does not carry is still the same place: 'CD-L' and 'CD-R' are both centre backs
    for sep in ('-', ' '):
        if sep in text:
            head = text.split(sep)[0]
            if head in POSITION_GROUP:
                return POSITION_GROUP[head]
    return None


def player_row(p):
    return {
        'player_id': p.get('athlete_id'),
        'shirt_number': p.get('jersey'),
        'position_id': None,
        'x': None,
        'y': None,
        'name_latin': p.get('name_latin'),
        'name_ar': None,
        'name_ar_source': 'missing',
        'name_ar_source_url': None,
        'source_url': None,
        'position': position_group(p.get('position')),
        'position_source_value': p.get('position'),
        'photo': None,
        'photo_missing': True,
        'photo_fallback': None,
    }


def side_block(side, team_id, espn_name):
    return {
        'team_id': team_id,
        'team_name_latin': espn_name,
        'formation': side.get('formation'),
        'coach': None,
        'starters': [player_row(p) for p in side.get('starters') or []],
        'bench': [player_row(p) for p in side.get('bench') or []],
        'source_team_id': None,
    }


def full_sheet(row):
    lu = row.get('lineups') or {}
    for side in ('home', 'away'):
        if len(((lu.get(side) or {}).get('starters')) or []) < MIN_STARTERS:
            return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--lineups', default=LINEUP_DIR)
    ap.add_argument('--now', default=None)
    args = ap.parse_args()
    now = args.now or dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        centre = load(args.centre)
        source = load(SOURCE)
        mapping = load(MAP)
    except (OSError, ValueError) as exc:
        print('inputs unreadable: %s; nothing written' % exc)
        return 2
    fixtures = {m['match_key']: m for m in centre.get('matches') or []}
    events = {r['match_key']: r for r in mapping.get('rows') or []}
    taken = existing_shard_names()
    banned_shards = shards_from_banned_hosts(taken)
    written = kept = skipped_partial = superseded = kept_banned = 0
    conflicts = []
    replaced = set()
    for row in source.get('rows') or []:
        key = row.get('match_key')
        fixture = fixtures.get(key)
        event = events.get(key)
        if not fixture or not event:
            continue
        if not full_sheet(row):
            skipped_partial += 1
            continue
        name = shard_name(key, taken)
        path = os.path.join(args.lineups, name)
        lu = row['lineups']
        ours = [lu['home'].get('formation'), lu['away'].get('formation')]
        if os.path.exists(path):
            try:
                current = load(path)
            except (OSError, ValueError):
                current = {}
            kept_source = current.get('lineup_source')
            host = banned_host(current)
            if kept_source == 'espn':
                # ours already: rewritten below with the newer read
                pass
            elif attributable(current):
                # Owner 2026-12-13 01:44: a permitted source that already wrote this sheet keeps its place. ESPN
                # does not take it over, and a disagreement on the formation is recorded instead of settled.
                theirs = [((current.get(s) or {}).get('formation')) for s in ('home', 'away')]
                if theirs != ours:
                    conflicts.append({
                        'match_key': key,
                        'competition_ar': fixture.get('competition_ar'),
                        'home_ar': fixture.get('home_ar'),
                        'away_ar': fixture.get('away_ar'),
                        'kept_source': kept_source,
                        'kept_formation': theirs,
                        'espn_formation': ours,
                        'kept_file': os.path.relpath(path, ROOT),
                        'espn_source_url': row.get('source_url'),
                        'espn_read_at_utc': row.get('read_at_utc'),
                        'state': 'kept: permitted source',
                        'reason': ('a permitted source wrote this sheet and it keeps its place; the two disagree on '
                                   'the formation and both are recorded'),
                    })
                kept += 1
                continue
            else:
                # No source we can name, or one this repo refuses: the sheet does not stay on screen just because it
                # was there first. The reason travels with the record, and the old sheet is kept, not deleted.
                reason = 'banned host' if host else 'old source could not be attributed (banned host pipeline)'
                if host:
                    kept_banned += 1
                theirs = [((current.get(s) or {}).get('formation')) for s in ('home', 'away')]
                if theirs != ours:
                    conflicts.append({
                        'match_key': key,
                        'competition_ar': fixture.get('competition_ar'),
                        'home_ar': fixture.get('home_ar'),
                        'away_ar': fixture.get('away_ar'),
                        'kept_source': kept_source,
                        'kept_banned_host': host,
                        'kept_formation': theirs,
                        'espn_formation': ours,
                        'kept_file': os.path.relpath(path, ROOT),
                        'espn_source_url': row.get('source_url'),
                        'espn_read_at_utc': row.get('read_at_utc'),
                        'state': 'resolved: espn',
                        'reason': reason,
                    })
                superseded += 1
                current['superseded_by'] = 'espn'
                current['superseded_at_utc'] = now
                current['superseded_by_source_url'] = row.get('source_url')
                current['superseded_reason'] = reason
                if args.write:
                    with open(path, 'w', encoding='utf-8') as f:
                        json.dump(current, f, ensure_ascii=False, indent=1)
                        f.write('\n')
                name = shard_name(key + '|espn', taken)
                path = os.path.join(args.lineups, name)
        else:
            kept += 0
        doc = {
            'schema': 'match-lineup/1',
            'match_key': key,
            'fotmob_match_id': None,
            'lineup_type': 'standard',
            'lineup_source': 'espn',
            'venue': ({'name': (row.get('venue') or {}).get('name_latin'),
                       'name_ar': None, 'name_ar_source': 'missing', 'source_url': row.get('source_url'),
                       'city': (row.get('venue') or {}).get('city_latin'),
                       'country': (row.get('venue') or {}).get('country_latin')}
                      if row.get('venue') else None),
            'referee': None,
            'h2h': None,
            'source_url': row.get('source_url'),
            'read_at_utc': row.get('read_at_utc') or now,
            'home': side_block(row['lineups']['home'], fixture.get('home_team_id'), event.get('espn_home')),
            'away': side_block(row['lineups']['away'], fixture.get('away_team_id'), event.get('espn_away')),
        }
        payload = json.dumps(doc, ensure_ascii=False, indent=1) + '\n'
        if args.write:
            os.makedirs(args.lineups, exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(payload)
        written += 1
        replaced.add(key)
        taken[key] = name

    # A shard whose own data came from a banned host, on a fixture ESPN cannot fill with both XIs: it leaves the
    # screen and the row says the source does not cover it. The document stays on disk, withdrawn, with the reason,
    # so the removal is auditable rather than a deleted file nobody can account for.
    withdrawn = []
    for key, (path, host) in sorted(banned_shards.items()):
        if key in replaced:
            continue
        try:
            doc = load(path)
        except (OSError, ValueError):
            continue
        doc['withdrawn'] = True
        doc['withdrawn_at_utc'] = now
        doc['withdrawn_reason'] = ('its data came from %s, a host this repo refuses, and no permitted source has both '
                                   'XIs for this fixture' % host)
        doc['withdrawn_banned_host'] = host
        if args.write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write('\n')
        withdrawn.append({
            'match_key': key,
            'competition_ar': (fixtures.get(key) or {}).get('competition_ar'),
            'home_ar': (fixtures.get(key) or {}).get('home_ar'),
            'away_ar': (fixtures.get(key) or {}).get('away_ar'),
            'state': 'source_not_covering',
            'withdrawn_file': os.path.relpath(path, ROOT),
            'banned_host': host,
            'why': ('the sheet came from a banned host and ESPN has no eleven a side for this fixture, so nothing '
                    'permitted can be shown for it'),
            'at_utc': now,
        })
    if args.write:
        index = load(INDEX) if os.path.exists(INDEX) else {'schema': 'lineups-index/1', 'matches': {}}
        updates = {}
        for key, name in taken.items():
            path = os.path.join(args.lineups, name)
            if not os.path.exists(path):
                continue
            try:
                doc = load(path)
            except (OSError, ValueError):
                continue
            if doc.get('lineup_source') != 'espn':
                continue
            updates[key] = {
                'file': os.path.relpath(path, ROOT),
                'lineup_type': doc.get('lineup_type') or 'standard',
                'home_team_id': (doc.get('home') or {}).get('team_id'),
                'away_team_id': (doc.get('away') or {}).get('team_id'),
                'bytes': os.path.getsize(path),
                'checked_at': doc.get('read_at_utc') or now,
            }
        if updates:
            index['matches'] = merge_entries(index.get('matches') or {}, updates)
        for entry in withdrawn:
            index.get('matches', {}).pop(entry['match_key'], None)
        if updates or withdrawn:
            index['updated_at'] = now
            with open(INDEX, 'w', encoding='utf-8') as f:
                json.dump(index, f, ensure_ascii=False, indent=1)
                f.write('\n')
        with open(UNCOVERED, 'w', encoding='utf-8') as f:
            json.dump({'schema': 'lineups-source-not-covering/1',
                       'note': ('Fixtures whose only sheet came from a host this repo refuses. The sheet is marked '
                                'withdrawn on disk and removed from lineups_index.json, so the match screen shows no '
                                'lineup rather than one from a refused source, and the row says why.'),
                       'built_at': now, 'counts': {'rows': len(withdrawn),
                                                   'kept_permitted_source': kept},
                       'rows': withdrawn},
                      f, ensure_ascii=False, indent=1)
            f.write('\n')
        with open(CONFLICTS, 'w', encoding='utf-8') as f:
            json.dump({'schema': 'espn-lineup-conflicts/1',
                       'note': ('Shards where ESPN and a sheet from another source disagree. The older sheet\'s '
                                'source can no longer be attributed (banned host pipeline), so the ESPN sheet is '
                                'written and stays on screen and the older one is recorded superseded_by: espn. '
                                'This file is the record of both.'),
                       'built_at': now, 'counts': {'conflicts': len(conflicts)}, 'rows': conflicts},
                      f, ensure_ascii=False, indent=1)
            f.write('\n')
    print('%s: espn shards %d, superseded a sheet with no usable source %d (of them banned host %d), '
          'kept a sheet a permitted source wrote %d, partial sheets skipped %d, conflicts %d, withdrawn %d'
          % ('wrote' if args.write else 'would write', written, superseded, kept_banned, kept, skipped_partial,
             len(conflicts), len(withdrawn)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

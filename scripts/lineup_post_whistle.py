#!/usr/bin/env python3
"""A finished fixture whose entry still says none/predicted/not_covered gets one more look at +6h and +24h.

Owner 2026-12-09 (parent): eight of 2026-12-08's fixtures ended the day with no confirmed XI in
lineups_index.json, and four of them had their elevens sitting in the source. The cause was neither the source nor
the parser: build_shards leaves any fixture outside the build window untouched, so the entry freezes at whatever
the last pre-whistle write said and nothing revisits it. A sheet that lands after the whistle is never seen, and a
predicted XI is never promoted to the announced one. The index is not wrong about what it read; it stopped reading.

This pass is the second look. For a fixture whose kickoff has passed within --lookback-hours and whose entry is
still open (none / predicted / not_covered / unavailable / no_starters) it reads the game page once at +6h and once
at +24h:

  both sides announced with eleven starters -> the sheet is written under lineups/ and the entry becomes standard
  the source carries the fixture, no XI      -> the entry stays none, and the entry says when it last looked
  the source does not carry the fixture      -> not_covered, the honest word for "this source has no game here"
  the read failed                            -> the entry is left exactly as it was, and the failure is recorded

A checkpoint is recorded on the entry as it is taken (`post_whistle_checks`), so a fixture is read twice after its
whistle and not on every cycle, and a re-run of a checkpoint already taken does not read it again. `checked_at` is
the time of the read that produced the state, never the time this script ran.

A fixture a source already covers with a real sheet is never overwritten here: only an entry in an open state is
looked at, and only a sheet that is not already on disk is written.

Usage: lineup_post_whistle.py [--write] [--index PATH] [--centre PATH] [--lineups DIR] [--now ISO] [--max N]
prints: post-whistle: due=N read=N standard=N predicted=N none=N not_covered=N failed=N written=N
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import backfill_scores as b365  # noqa: E402  the day listing, the game page and the fetch cache
import build_expected_lineups as bel  # noqa: E402  resolve() and side(): the one matcher and the one side builder
import lineup_order  # noqa: E402  display order and the photo fallback, shared with every other writer
import write_confirmed_lineups as wcl  # noqa: E402  sheet_for(): the one sheet shape under lineups/

INDEX = 'lineups_index.json'
CENTRE = 'match_center.json'
CROSS = 'ys_365_crosswalk.json'
LINEUPS = 'lineups'
# An entry in one of these states is a fixture whose question is still open. `standard` is answered, and a
# `read_error` is a mapping failure this pass cannot fix by reading again.
OPEN_STATES = ('none', 'predicted', 'not_covered', 'unavailable', 'no_starters')
CHECKPOINTS = (6, 24)  # hours after kickoff: one look after the final whistle, one after the sheets settle


def arg(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


def parse_now(argv):
    if '--now' in argv:
        return dt.datetime.fromisoformat(argv[argv.index('--now') + 1].replace('Z', '+00:00'))
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def kickoff(entry):
    raw = (entry or {}).get('kickoff_utc')
    if not raw:
        return None
    try:
        t = dt.datetime.fromisoformat(str(raw).replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def taken(entry):
    """The checkpoints this entry has already been read at."""
    out = set()
    for c in (entry or {}).get('post_whistle_checks') or []:
        if isinstance(c, dict) and isinstance(c.get('at_h'), int):
            out.add(c['at_h'])
    return out


def due_checkpoint(entry, now, lookback_h, centre_row=None):
    """The checkpoint this entry owes now, or None.

    Read once per checkpoint and never on every cycle: the whole point is a bounded second look, not a poll. An
    entry that has already taken both looks is done, whatever it says.

    The kickoff is read from the entry and, when the entry has none, from the centre row: the entries the index
    seeds for a fixture with no read carry a note and no kickoff at all, so a pass that only read the entry would
    skip exactly the five fixtures whose state was the whole complaint.
    """
    if (entry or {}).get('lineup_type') not in OPEN_STATES:
        return None
    ko = kickoff(entry) or kickoff(centre_row)
    if not ko:
        return None
    age_h = (now - ko).total_seconds() / 3600.0
    if age_h < 0 or age_h > lookback_h:
        return None
    seen = taken(entry)
    due = [cp for cp in CHECKPOINTS if age_h >= cp and cp not in seen]
    # the latest checkpoint that is owed, not the earliest: a fixture first seen at +30h has already missed the
    # +6h look, and giving it the +24h one is the look it actually needs
    return max(due) if due else None


_LISTINGS = {}  # one day's listing per run: a day of fixtures is one read, not one read a fixture


def listing_games(key, refresh=True):
    """The 365 day listing for the fixture's own Cairo day, or [] when the source will not answer."""
    day = (key or '')[:10]
    if day in _LISTINGS:
        return _LISTINGS[day]
    _LISTINGS[day] = _fetch_listing(key, refresh)
    return _LISTINGS[day]


def _fetch_listing(key, refresh):
    parts = (key or '')[:10].split('-')
    if len(parts) != 3:
        return []
    ds = '%s/%s/%s' % (parts[2], parts[1], parts[0])
    try:
        j = b365.get_json(b365.ALLSCORES % (ds, ds), 'day_%s.json' % (key or '')[:10], refresh)
    except b365.FetchFailed:
        return []
    return j.get('games') or []


def read_game(gid, cp):
    """The game page, read live for this checkpoint. Raises FetchFailed so the caller can leave the entry alone."""
    return b365.get_json(bel.GAME % gid, 'postwhistle_%s_%s.json' % (gid, cp), True)


def look(key, entry, centre_row, cross, cp):
    """One post-whistle look at one fixture. Returns what it found, and never writes anything."""
    gid = entry.get('game_365_id') or entry.get('source_game_id')
    if not gid:
        games = listing_games(key)
        g, why = (bel.resolve(centre_row, games, cross) if centre_row else (None, 'no centre row'))
        if not g:
            return {'outcome': 'not_covered', 'note': 'no source fixture for this match (%s)' % why, 'game_365_id': None}
        gid = g.get('id')
    try:
        j = read_game(gid, cp)
    except b365.FetchFailed as e:
        return {'outcome': 'failed', 'note': 'the read failed (HTTP %s)' % getattr(e, 'code', '?'), 'game_365_id': gid}
    game = j.get('game') or {}
    members = game.get('members') or []
    home, how_h = bel.side(game.get('homeCompetitor'), members, None)
    away, how_aw = bel.side(game.get('awayCompetitor'), members, None)
    if not (home or away):
        # Owner 2026-12-09 07:55 (parent): "the source carries this match and no XI" is not the same answer as
        # "the page called men starting and I read none of them". The second is our defect and gets its own
        # outcome, so a look that failed to parse can never be filed as a match with no team sheet yet.
        state, note = bel.xi_row_state(home, away, how_h, how_aw)
        if state == 'none':
            note = 'the source carries this match and no XI for it'
        elif state == bel.XI_READ_ZERO:
            note = 'the page calls men starting and no player was read from them: the parse, not the source'
        return {'outcome': state, 'note': note, 'game_365_id': gid}
    both = bool(home and away)
    full = both and len(home.get('starters') or []) >= 11 and len(away.get('starters') or []) >= 11
    announced = full and home.get('status') == 'confirmed' and away.get('status') == 'confirmed'
    return {'outcome': 'standard' if announced else 'predicted', 'note': None, 'game_365_id': gid,
            'home': home, 'away': away, 'full': full}


def apply_look(entry, found, key, lineups_dir, read_at, write):
    """Write the sheet when the look found one, and put the outcome on the entry. Returns the state written."""
    state = found['outcome']
    if state == 'standard' and write:
        doc = wcl.sheet_for({'match_key': key, 'checked_at': read_at, 'home': found['home'], 'away': found['away']})
        if doc is None:
            # sheet_for is the one rule for "this is a sheet": eleven starters a side, both announced. A look that
            # reached here with a side short of that is a prediction, whatever the status word said.
            state = 'predicted'
        else:
            # the team name the source printed, kept on the sheet: a 365-path shard is the only place the app can
            # read an Arabic club name from, and side_block() carries the latin one alone
            for s2 in ('home', 'away'):
                if not doc[s2].get('team_name_ar') and (found.get(s2) or {}).get('team_name_ar'):
                    doc[s2]['team_name_ar'] = found[s2]['team_name_ar']
            lineup_order.normalise(doc)
            rel = os.path.join(LINEUPS, wcl.slug(key) + '.json')
            path = os.path.join(lineups_dir, wcl.slug(key) + '.json')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(wcl.blob(doc))
            entry['file'] = rel
            entry['bytes'] = os.path.getsize(path)
    if state == 'standard':
        entry['lineup_type'] = 'standard'
        entry['source'] = '365scores'
        entry['error'] = None
        entry.pop('note', None)
        entry['source_by_side'] = {'home': '365scores', 'away': '365scores'}
        entry['status_by_side'] = {'home': 'confirmed', 'away': 'confirmed'}
    elif state == 'predicted':
        entry['lineup_type'] = 'predicted'
        entry['error'] = None
        entry['note'] = 'a predicted XI, read again after the whistle'
        entry['source_by_side'] = {'home': (found.get('home') or {}).get('source'),
                                   'away': (found.get('away') or {}).get('source')}
        entry['status_by_side'] = {'home': (found.get('home') or {}).get('status'),
                                   'away': (found.get('away') or {}).get('status')}
    elif state == 'none':
        entry['lineup_type'] = 'none'
        entry['file'] = None
        entry['error'] = None
        entry['note'] = found.get('note') or 'the source carries no XI for this match'
    elif state == 'not_covered':
        entry['lineup_type'] = 'not_covered'
        entry['file'] = None
        entry['error'] = None
        entry['note'] = found.get('note') or 'no source fixture for this match'
    # a failed read changes nothing: the state on the entry is still the last thing that was actually read
    return state


def main(argv):
    write = '--write' in argv
    now = parse_now(argv)
    lookback = float(arg(argv, '--lookback-hours', 26))
    limit = int(arg(argv, '--max', 12))
    index_path = arg(argv, '--index', os.path.join(ROOT, INDEX))
    centre_path = arg(argv, '--centre', os.path.join(ROOT, CENTRE))
    lineups_dir = arg(argv, '--lineups', os.path.join(ROOT, LINEUPS))
    cross_path = arg(argv, '--cross', os.path.join(ROOT, CROSS))

    with open(index_path, encoding='utf-8') as fh:
        index = json.load(fh)
    entries = index.get('matches') or {}
    centre = {}
    if os.path.exists(centre_path):
        with open(centre_path, encoding='utf-8') as fh:
            centre = {m.get('match_key'): m for m in (json.load(fh).get('matches') or [])}
    cross = {}
    if os.path.exists(cross_path):
        with open(cross_path, encoding='utf-8') as fh:
            cross = json.load(fh) or {}

    owed = [(k, e, due_checkpoint(e, now, lookback, centre.get(k))) for k, e in entries.items()]
    owed = [(k, e, cp) for k, e, cp in owed if cp is not None]
    # oldest whistle first, so a bounded run takes the fixtures that have waited longest
    owed.sort(key=lambda r: kickoff(r[1]) or kickoff(centre.get(r[0])) or now)
    owed = owed[:limit]

    counts = {'standard': 0, 'predicted': 0, 'none': 0, 'not_covered': 0, 'failed': 0}
    written = 0
    for key, entry, cp in owed:
        found = look(key, entry, centre.get(key), cross, cp)
        read_at = iso(now)
        state = found['outcome']
        counts[state] = counts.get(state, 0) + 1
        if state == 'failed':
            if write:
                entry.setdefault('post_whistle_checks', []).append(
                    {'at_h': cp, 'at': read_at, 'outcome': 'failed', 'note': found.get('note')})
                entry['post_whistle_last'] = read_at
            print('%s +%sh failed: %s' % (key, cp, found.get('note')))
            continue
        if write:
            os.makedirs(lineups_dir, exist_ok=True)
            state = apply_look(entry, found, key, lineups_dir, read_at, True)
            if found.get('game_365_id'):
                entry['game_365_id'] = found['game_365_id']
            entry['checked_at'] = read_at
            entry['post_whistle_checks'] = (entry.get('post_whistle_checks') or []) + [
                {'at_h': cp, 'at': read_at, 'outcome': state}]
            entry['post_whistle_last'] = read_at
            if state == 'standard':
                written += 1
        print('%s +%sh -> %s%s' % (key, cp, state, (' (%s)' % found['note']) if found.get('note') else ''))

    if write:
        index['matches'] = entries
        with open(index_path, 'w', encoding='utf-8') as fh:
            json.dump(index, fh, ensure_ascii=False, indent=1)
    print('post-whistle: due=%d read=%d standard=%d predicted=%d none=%d not_covered=%d failed=%d written=%d'
          % (len(owed), len(owed), counts.get('standard', 0), counts.get('predicted', 0), counts.get('none', 0),
             counts.get('not_covered', 0), counts.get('failed', 0), written))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

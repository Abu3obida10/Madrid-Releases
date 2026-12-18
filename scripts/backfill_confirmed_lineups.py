#!/usr/bin/env python3
"""Serve the confirmed XI a fixture that already kicked off is holding in its lineup shard.

21 of the 22 fixtures that kicked off in the 24 hours before 2026-12-09T23:39Z
had no row in `expected_lineups.json`, and the app reads that file and only that (`docs/reader-freshness.md`:
`LineupsSection.kt:120`). The sheets were never missing - every one of the 21 carries 11+11 confirmed starters in
`lineups/<key>.json`, read 44-49 minutes before its kickoff. The rows were missing because the builder's window
dropped a fixture two hours after kickoff, so a fixture that was never inside a build inside those two hours never
got a row at all. `build_expected_lineups.py` now carries a published row past kickoff (`window_action`); this
writer is what puts back the rows that were lost before that rule existed.

It is safe to run every cycle: it adds a row only for a fixture the centre still carries, that has already kicked
off, that has no XI in the file, and whose shard holds a `standard` sheet with starters on both sides. Nothing is
overwritten and nothing is dropped.

Names: `build_match_details.py` generates Arabic from Latin (`name_ar_source: generated`), and the owner's naming
rule bans it - a Latin name with no Arabic is shown in Latin, never transliterated. A player whose shard name is
`generated` is therefore written with `name_ar` = the Latin original and `name_ar_source: latin`, and the side's
`name_script` says which script its names are in. The player is never dropped for it.

Usage:
    backfill_confirmed_lineups.py                       # report what it would add
    backfill_confirmed_lineups.py --write               # write the rows into --out
"""
import argparse
import datetime as dt
import json

import pitch_coords
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as bx  # noqa: E402  POSITION labels and the shared counts, so the two writers agree
import name_script  # noqa: E402  which script a published name is written in
import lineup_order  # noqa: E402  display order: goalkeeper first, never the order the source listed
import publish_guard  # noqa: E402  a page this repo may not cite cannot be the page a sheet is published on
import player_names_rule as names_guard  # noqa: E402  the recorded spelling and its source, one loader

POSITION = bx.POSITION
ARABIC_ANY = re.compile(r'[\u0600-\u06FF]')


def has_arabic(value):
    return bool(isinstance(value, str) and ARABIC_ANY.search(value))
SOURCE = 'lineups-shard'
SCHEMA = 'expected-lineups/1'


def shard_path(lineups_dir, key):
    """`2026-12-09|20:00|ys:9825|ys:8633` -> `lineups/2026_12_09_20_00_ys_9825_ys_8633.json`."""
    return os.path.join(lineups_dir, key.replace('|', '_').replace(':', '_').replace('-', '_') + '.json')


def position_of(player):
    """GK / DF / MF / FW from the source's own position id, or None when it carries neither an id nor a place.

    The FotMob ids this repo stores are tens-banded: 11 is the keeper, 3x-5x the defence, 6x-7x the midfield,
    8x-11x the attack. Measured on 120 shards of `lineups/`: every 11 sits at x 0.1, every 3x-5x at 0.29-0.37,
    every 6x-7x at 0.48-0.62 and every 8x-11x at 0.68-0.87, so the band and the pitch agree on all of them.
    A source that already speaks the 365 codes (1-4) keeps its own meaning.
    """
    pid = player.get('position_id')
    if isinstance(pid, bool) or not isinstance(pid, int):
        return None
    if pid < 10:
        return {1: 'GK', 2: 'DF', 3: 'MF', 4: 'FW'}.get(pid)
    tens = pid // 10
    if tens == 1:
        return 'GK'
    if tens in (3, 4, 5):
        return 'DF'
    if tens in (6, 7):
        return 'MF'
    return 'FW'


def pitch_xy(player):
    """(x, y) in the card's contract, or (None, None) when the pair cannot be placed on it.

    Pipeline parent 2026-12-11: this carried its own copy of the unit-square test, and the copy was narrower than
    the shared one - it returned (None, None) for a pair already on 0..100, so a 365-style position was dropped
    here while `pitch_coords.normalise` would have kept it. One function, one place: the conversion lives in
    `pitch_coords`, and this asks it.
    """
    return pitch_coords.normalise((player or {}).get('x'), (player or {}).get('y'))


def player_row(p):
    """One starter in the shape the app reads, with a name it may show and a label that says where it came from."""
    latin = str(p.get('name_latin') or '').strip() or None
    ar = str(p.get('name_ar') or '').strip() or None
    src = p.get('name_ar_source')
    if ar and name_script.script_of(ar) != 'ar':
        # owner rule 2026-12-11: a field named `_ar` never carries a Latin spelling. Until this date the Latin
        # original was written into `name_ar` with `name_ar_source: latin`, which is a name in the wrong field -
        # the screen prints `name_ar` and got Latin on an Arabic card. The name moves to `name_latin`, and the row
        # says what it is missing instead of claiming an Arabic name it does not have.
        latin = latin or ar
        ar = None
    if ar and (not src or src == 'missing'):
        # Owner 2026-12-13 (parent 11:24): a sheet from a source that carries no Arabic (ESPN writes
        # `name_ar_source: missing`) can still reach this file with an Arabic name printed beside it, because the name
        # was filled from the map by id after the sheet was written. The row then said "missing" while the screen
        # printed Arabic - 436 rows on the runner, and the published-file test refused every one of them because it
        # cannot tell where the name came from. The map is the path, so the row names it, and only when the map's own
        # spelling is the one on the row: a name that is not in the map keeps "missing" and is counted, never relabelled
        # on a guess.
        rec, how = (names_guard.load().resolve(latin) if latin else (None, None))
        if rec and has_arabic(rec.get('ar')) and str(rec['ar']).strip() == ar:
            src = rec.get('source') or 'curated'
    if ar and src and src != 'generated':
        name_ar, name_ar_source = ar, src
    else:
        # a generated Arabic name is a transliteration of the Latin one, so there is no Arabic name to publish
        name_ar, name_ar_source = None, 'missing'
    pos = position_of(p)
    x, y = pitch_xy(p)
    shirt = p.get('shirt_number')
    if isinstance(shirt, str) and shirt.strip().isdigit():
        shirt = int(shirt.strip())
    elif not isinstance(shirt, int) or isinstance(shirt, bool):
        shirt = None
    photo = p.get('photo') or None
    return {
        'player_id': p.get('player_id'),
        'player_id_source': None,
        'name_ar': name_ar,
        'name_ar_source': name_ar_source,
        'name_needs_arabic': bool(latin) and not name_ar,
        'name_latin': latin,
        'name_ar_full': None,
        'name_ar_shortened': None,
        'shirt_number': shirt,
        'position': pos,
        'position_ar': (POSITION.get({'GK': 1, 'DF': 2, 'MF': 3, 'FW': 4}[pos]) or (None, None))[1] if pos else None,
        'row_position': pos,
        'row_label_ar': (POSITION.get({'GK': 1, 'DF': 2, 'MF': 3, 'FW': 4}[pos]) or (None, None))[1] if pos else None,
        'photo': photo,
        'photo_missing': not photo,
        'photo_fallback': 'shirt_number' if shirt is not None else 'initials',
        'x': x,
        'y': y,
    }


def side_script(starters):
    """'ar' when every name on the side is Arabic, 'latin' when none is, 'mixed' when it has both.

    Read off the names actually written, never off the source's label: after the naming rule turns a generated Arabic
    name back into its Latin original, the side can be half and half, and `name_script` is the field that says so.
    """
    arabic = re.compile('[\u0600-\u06FF]')
    have = {bool(arabic.search(str(p.get('name_ar') or ''))) for p in starters}
    if have == {True}:
        return 'ar'
    if have == {False}:
        return 'latin'
    return 'mixed'


def side_from_shard(side, team_name_ar, read_at, page=None):
    """One side of a shard, in the shape `expected_lineups.json` publishes, with its display order fixed.

    2026-12-13 (audit): the page is resolved by `row_from_shard` and handed in. It used to be read off the side, and a
    shard states it once at the top, so 21 published sides carried an XI and no source_url at all.
    """
    if not isinstance(side, dict):
        return None
    starters = [player_row(p) for p in side.get('starters') or [] if isinstance(p, dict)]
    if len(starters) != 11:
        return None
    bench = [player_row(p) for p in side.get('bench') or [] if isinstance(p, dict)]
    # display order: goalkeeper, defence, midfield, attack - the same rule the predicted lane applies, because a
    # screen draws the array in the order it receives it and the source's own order puts the keeper anywhere.
    starters.sort(key=lambda p: (lineup_order.ORDER.get(str(p.get('position') or '').upper(), 9),
                                 p.get('x') if isinstance(p.get('x'), (int, float)) else 999))
    script = side_script(starters)
    return {
        'team_name_ar': team_name_ar,
        'team_id': side.get('team_id'),
        'formation': side.get('formation'),
        'status': 'confirmed',
        'status_label_ar': 'مؤكدة',
        'source': SOURCE,
        'source_url': side.get('source_url') or page,
        # 2026-12-11: `normalise` returns a rounded float, so an int-only test would call a converted side
        # undrawable. A number is a position; the conversion has already refused anything else.
        'has_field_positions': all(isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool)
                                    for p in starters),
        'name_script': script,
        'first_seen_utc': read_at,
        'rows': None,       # written by the builder's own rule below, never computed a second way here
        'starters': starters,
        'bench': bench,
    }


def row_from_shard(centre_row, shard, read_at):
    """The published row for one fixture, or (None, why)."""
    if str(shard.get('lineup_type') or '') != 'standard':
        return None, 'shard is %s, not an announced sheet' % shard.get('lineup_type')
    # 2026-12-13 (audit): a sheet publishes with the page it was read from, or it does not publish. The page is the
    # side's own first and the shard's second; a sheet whose only page is one this repo may not cite (FotMob) leaves
    # the fixture with a written reason instead of eleven names nobody can point at.
    page = shard.get('source_url')
    pages = {}
    for side in ('home', 'away'):
        url = (shard.get(side) or {}).get('source_url') or page
        if not url:
            return None, 'no page: the shard names no source_url for %s' % side
        if publish_guard.is_banned_source(url):
            return None, 'not_permitted_source: %s is the only page this sheet was read from' % url
        pages[side] = url
    home = side_from_shard(shard.get('home'), centre_row.get('home_ar'), read_at, pages['home'])
    away = side_from_shard(shard.get('away'), centre_row.get('away_ar'), read_at, pages['away'])
    if not (home and away):
        return None, 'shard does not hold eleven starters on both sides'
    scripts = {s['name_script'] for s in (home, away)}
    return {
        'match_key': centre_row.get('match_key'),
        'kickoff_utc': centre_row.get('kickoff_utc'),
        'competition_ar': centre_row.get('competition_ar'),
        'home_name_ar': centre_row.get('home_ar'),
        'away_name_ar': centre_row.get('away_ar'),
        'state': 'confirmed',
        'checked_at': read_at,
        'source': SOURCE,
        # which source produced this sheet, on the row itself. a sheet read from a
        # shard is a FotMob/enetpulse sheet, and its names and photos differ from the 365scores rows in the same
        # file. A screen that mixes the two without knowing why is the defect; a sheet with its source written on it
        # is not. `source` says where WE read it (the shard), `lineup_source` says who produced it.
        'lineup_source': 'fotmob',
        'source_by_side': {'home': SOURCE, 'away': SOURCE},
        'status_by_side': {'home': 'confirmed', 'away': 'confirmed'},
        'name_script': {'home': home['name_script'], 'away': away['name_script']},
        'read_mode': 'shard',
        'reason_ar': None,
        'resolved_by': None,
        'game_365_id': None,
        'home': home,
        'away': away,
    }, None


def has_xi(row):
    return any((row.get(s) or {}).get('starters') for s in ('home', 'away'))


def backfill(centre, doc, lineups_dir, now, past_hours=24, limit=None):
    """Add a row for every started fixture the file has no XI for and a shard can prove. Returns (rows, skipped)."""
    rows, skipped = [], []
    have = {f.get('match_key'): f for f in doc.get('fixtures') or [] if f.get('match_key')}
    for m in centre.get('matches') or []:
        key = m.get('match_key')
        kickoff = bx.b365.parse_iso(m.get('kickoff_utc'))
        if not key or not kickoff:
            continue
        if not (now - dt.timedelta(hours=past_hours) <= kickoff <= now):
            continue
        if has_xi(have.get(key) or {}):
            continue
        path = shard_path(lineups_dir, key)
        if not os.path.exists(path):
            skipped.append((key, 'no shard'))
            continue
        try:
            with open(path, encoding='utf-8') as fh:
                shard = json.load(fh)
        except (OSError, ValueError) as e:
            skipped.append((key, 'unreadable shard: %s' % e))
            continue
        row, why = row_from_shard(m, shard, shard.get('read_at_utc'))
        if not row:
            skipped.append((key, why))
            continue
        rows.append(row)
        if limit and len(rows) >= limit:
            break
    return rows, skipped


def recompute_counts(doc):
    """Refresh the counts these added rows change, so the file does not carry a total that contradicts its rows."""
    fixtures = doc.get('fixtures') or []
    sides = [s for f in fixtures for s in (f.get('home'), f.get('away')) if s]
    counts = doc.setdefault('counts', {})
    counts['fixtures'] = len(fixtures)
    counts['both_sides'] = sum(1 for f in fixtures if f.get('state') == 'both')
    counts['one_side'] = sum(1 for f in fixtures if f.get('state') == 'one_side')
    counts['none'] = sum(1 for f in fixtures if f.get('state') == 'none')
    counts['sides_confirmed'] = sum(1 for s in sides if s.get('status') == 'confirmed')
    counts['sides_predicted'] = sum(1 for s in sides if s.get('status') == 'predicted')
    # the file's `by_source` is the builder's own shape - sides, starters and sides with a line per source - so this
    # asks the builder instead of adding one to a dict. Measured 2026-12-18: the old line did `+ 1` on that dict and
    # every `--write` run died with "TypeError: unsupported operand type(s) for +: 'dict' and 'int'", which is why the
    # 700 sides still carrying a unit-square pitch were never rewritten.
    counts['by_source'] = bx.by_source_counts(sides)
    counts['competitions'] = bx.competition_counts(fixtures, doc.get('unmapped') or [])
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'expected_lineups.json'))
    ap.add_argument('--lineups', default=os.path.join(ROOT, 'lineups'))
    ap.add_argument('--past-hours', type=int, default=24,
                    help='how far back a started fixture is repaired; matches --keep-hours in the builder')
    ap.add_argument('--now', default=None, help='ISO stamp; defaults to the clock')
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    now = bx.b365.parse_iso(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    with open(a.centre, encoding='utf-8') as fh:
        centre = json.load(fh)
    with open(a.out, encoding='utf-8') as fh:
        doc = json.load(fh)
    rows, skipped = backfill(centre, doc, a.lineups, now, a.past_hours, a.limit)
    # `line`, `line_source` and `rows` come from the builder's own functions, so a row this writer adds cannot
    # disagree with a row the build writes: `has_field_positions` is true only where the line really derives from the
    # coordinates, which is the one shape `tests/test_expected_lineups_lines.py` accepts from the published file.
    bx.attach_lines(rows)
    for row in rows:
        for side_key in ('home', 'away'):
            side = row.get(side_key) or {}
            starters = side.get('starters') or []
            side['has_field_positions'] = bool(starters) and all(
                isinstance(p.get('line'), int) and not isinstance(p.get('line'), bool) for p in starters)
    bx.attach_rows(rows)
    print(json.dumps({'would_add': len(rows),
                      'keys': [r['match_key'] for r in rows],
                      'skipped': skipped}, ensure_ascii=False, indent=1))
    if not rows:
        return 0
    if not a.write:
        print('dry run: nothing written (pass --write)')
        return 0
    doc['fixtures'] = (doc.get('fixtures') or []) + rows
    recompute_counts(doc)
    doc['backfill'] = {'writer': 'scripts/backfill_confirmed_lineups.py', 'wrote_at': now.isoformat(),
                       'rows_added': len(rows), 'source': 'lineups/ shards, lineup_type standard',
                       'note': ('counts were recomputed for the fields these rows change; the next build of '
                                'expected_lineups.json recomputes every count from the sources')}
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print('wrote %d rows into %s' % (len(rows), a.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())

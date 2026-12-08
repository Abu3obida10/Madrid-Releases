#!/usr/bin/env python3
"""lineups_live.json: the XIs the app can actually reach, in one root file.

Owner 2026-12-07: lineups_index.json serves, but the lineups/ directory is not in the worker's servable list, so every
path the index points at answers unknown_file. Registering a directory is not a commit and the worker source is not in any
repo we can read, so the lineups the app needs are published into one root-level file that already serves, the way
channels_frequencies.json does.

What it carries: only fixtures near kickoff that have an XI - roughly today plus two days, plus anything kicking off
within a few hours regardless. Each fixture carries both sides with the formation, whether the coordinates are real field
positions in the card's contract (x is the width, y the depth from the side's own goal line, both 0..100),
and per starter the shirt number, Arabic name, line label, x and y, and the photo URL; the bench is a separate
list with labels and no coordinates. Every fixture carries when its XI was read, because a predicted XI is a snapshot and
one changed six players in two hours on the same game id.

What it refuses: a fixture with no XI is left out entirely rather than emitted with empty sides, so the app can tell
absence from breakage; and a fixture whose coordinates do not match its formation digits stops the build instead of
publishing a team standing in the wrong shape.

Usage: build_lineups_live.py [--write] [--now 2026-12-07T09:00:00Z]
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402
import pitch_coords  # noqa: E402  (the one pitch: x is the width, y the depth, both 0..100)

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'lineups_live.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
CENTER = os.path.join(ROOT, 'match_center.json')

HORIZON_DAYS = 2          # the launcher's own horizon: today plus two days
SOON_HOURS = 6            # anything kicking off within a few hours, whatever the day
KEEP_AFTER_HOURS = 6      # a finished XI stays useful for a little while after kickoff

LINES = (('GK', ('GK',)), ('DEF', ('CB', 'LB', 'RB', 'DEF', 'WB', 'LWB', 'RWB')),
         ('MID', ('CM', 'DM', 'CDM', 'CAM', 'LM', 'RM', 'MID')),
         ('FWD', ('ST', 'CF', 'LW', 'RW', 'FW', 'SS')))


def line_label(position):
    """The line a starter stands on, from the position code the source prints."""
    first = (position or '').split(',')[0].strip().upper()
    for label, codes in LINES:
        if first in codes:
            return label
    return 'MID' if first else None


def parse_now(argv):
    for i, a in enumerate(argv):
        if a == '--now' and i + 1 < len(argv):
            return dt.datetime.strptime(argv[i + 1], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    return dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc)


def kickoff_of(key, centre):
    row = centre.get(key) or {}
    raw = row.get('kickoff_utc')
    if raw:
        return dt.datetime.strptime(raw, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    try:
        return dt.datetime.strptime(key.split('|')[0] + '|' + key.split('|')[1], '%Y-%m-%d|%H:%M').replace(
            tzinfo=dt.timezone.utc)
    except (ValueError, IndexError):
        return None


def formation_digits(formation):
    try:
        return [int(x) for x in str(formation or '').split('-') if x.strip()]
    except ValueError:
        return []


def side_out(side, name_ar, key, where):
    starters = side.get('starters') or []
    if not starters:
        return None
    # The card reads x as the width and y as the depth from the side's own goal line, both on 0..100. A unit-square
    # source (enetpulse, optaSdapi) is transposed and scaled once, here, instead of being the only lane this build
    # treats as field positions while the 365scores pitch - already in the card's contract - is nulled.
    coords = [pitch_coords.normalise(s.get('x'), s.get('y')) for s in starters]
    has_field = all(x is not None for x, _ in coords)
    digits = formation_digits(side.get('formation'))
    if has_field and digits and sum(digits) + 1 != len(starters):
        raise SystemExit('%s %s: formation %s needs %d starters and the XI has %d'
                         % (key, where, side.get('formation'), sum(digits) + 1, len(starters)))
    out = {
        'team_id': side.get('team_id'),
        'team_name_ar': name_ar,
        'team_name_latin': side.get('team_name_latin'),
        'formation': side.get('formation'),
        'has_field_positions': bool(has_field),
        'starters': [{
            'shirt_number': s.get('shirt_number'),
            'name_ar': s.get('name_ar'),
            'name_latin': s.get('name_latin'),
            'line': line_label(s.get('position')),
            'position': s.get('position'),
            'x': x,
            'y': y,
            'photo': s.get('photo'),
        } for s, (x, y) in zip(starters, coords)],
        'bench': [{
            'shirt_number': s.get('shirt_number'),
            'name_ar': s.get('name_ar'),
            'name_latin': s.get('name_latin'),
            'position': s.get('position'),
            'photo': s.get('photo'),
        } for s in (side.get('bench') or [])],
    }
    return out


def main(argv):
    write = '--write' in argv
    now = parse_now(argv)
    index = json.load(open(INDEX, encoding='utf-8'))
    centre = {m['match_key']: m for m in (json.load(open(CENTER, encoding='utf-8')).get('matches') or [])
              if m.get('match_key')}
    near, skipped_no_xi, outside = [], 0, 0
    for key, meta in (index.get('matches') or {}).items():
        ko = kickoff_of(key, centre)
        if not ko:
            continue
        soon = dt.timedelta(hours=SOON_HOURS)
        if not (ko - soon <= now <= ko + dt.timedelta(hours=KEEP_AFTER_HOURS)
                or now - dt.timedelta(hours=KEEP_AFTER_HOURS) <= ko <= now + dt.timedelta(days=HORIZON_DAYS)):
            outside += 1
            continue
        rel = meta.get('file')
        if not rel:
            skipped_no_xi += 1
            continue
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            skipped_no_xi += 1
            continue
        shard = json.load(open(path, encoding='utf-8'))
        row = centre.get(key) or {}
        home = side_out(shard.get('home') or {}, row.get('home_ar'), key, 'home')
        away = side_out(shard.get('away') or {}, row.get('away_ar'), key, 'away')
        if not home or not away:
            skipped_no_xi += 1
            continue
        near.append({
            'match_key': key,
            'kickoff_utc': ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'competition_ar': row.get('competition_ar'),
            'lineup_type': shard.get('lineup_type'),
            'lineup_source': shard.get('lineup_source'),
            'xi_read_at_utc': shard.get('read_at_utc'),
            'source_url': shard.get('source_url'),
            'home': home,
            'away': away,
        })
    near.sort(key=lambda f: f['kickoff_utc'])
    doc = {
        'schema': 'lineups-live/1',
        'note': ('the XIs the app can reach without the lineups/ directory: one root file, only fixtures near kickoff '
                 'that have an XI, never a fixture with empty sides. xi_read_at_utc is when that XI was read - a '
                 'predicted XI is a snapshot and changes.'),
        'window': {'horizon_days': HORIZON_DAYS, 'soon_hours': SOON_HOURS, 'keep_after_hours': KEEP_AFTER_HOURS},
        'counts': {'fixtures': len(near), 'skipped_no_xi': skipped_no_xi, 'outside_window': outside},
        'fixtures': near,
    }
    if write:
        changed, stamp = feed_stamp.save_feed(OUT, doc)
        print('lineups_live.json written: %d fixtures, version marker %s (%s)'
              % (len(near), stamp, 'moved' if changed else 'unchanged'))
    else:
        print('lineups_live: %d fixtures in the window, %d skipped without an XI, %d outside the window'
              % (len(near), skipped_no_xi, outside))
    for f in near:
        print('  %-42s %s  %s / %s  %s' % (f['match_key'], f['kickoff_utc'],
                                           f['home']['formation'], f['away']['formation'],
                                           'field positions' if f['home']['has_field_positions'] else 'no positions'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

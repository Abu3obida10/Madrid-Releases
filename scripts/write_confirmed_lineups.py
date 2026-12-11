#!/usr/bin/env python3
"""A confirmed sheet in expected_lineups.json becomes the lineup file under lineups/.

Owner 2026-12-08 (parent): the lane wrote no lineup file for 2026-12-08 while expected_lineups.json carried
fixtures with both sides confirmed, eleven starters each. The announced sheet reached that file and stopped
there. Both writers that do write lineups/ needed something that was not there today: build_match_details.py
reads a FotMob match page and one of today's thirty-six fixtures has a FotMob id, and merge_lineups_export.py
writes what the hand-committed export carries as a lineup_doc, which was generated before the sheets were
announced. A confirmed side is the same fact wherever it was read, so the lane that already rebuilds
expected_lineups.json every fifteen minutes writes it here too, from the file it just built.

What counts as a sheet: both sides confirmed with at least eleven starters each - the same rule
index_lineups_window.tree_files uses to decide that a file is a sheet, so anything written here is a file the
index will point at. A predicted side is not a sheet and is never written.

A file another source already wrote is not overwritten: a FotMob sheet carries venue, referee and head-to-head
that this document does not, and losing them to a copy of the same eleven names would be a downgrade.

Usage: write_confirmed_lineups.py [--write] [--predicted PATH] [--lineups DIR]
prints: confirmed sheets=N new=N rewritten=N current=N kept_from_another_source=N
"""
import json
import os

import pitch_coords
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_match_details import existing_names, slug  # noqa: E402  the one naming rule under lineups/
import lineup_order  # noqa: E402  display order and the photo fallback, shared with build_expected_lineups

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREDICTED = 'expected_lineups.json'
LINEUP_DIR = 'lineups'
MIN_STARTERS = 11

# The fields a lineup file carries per player. A field the source does not have stays present and null, so the
# app reads one shape and never has to tell "absent" from "empty".
PLAYER_FIELDS = ('player_id', 'shirt_number', 'position_id', 'x', 'y', 'name_latin', 'name_ar',
                 'name_ar_source', 'source_url', 'position', 'country', 'photo',
                 # the row a player stands in travels with him: the dataset computes row_index and
                 # row_label_ar and this whitelist was the only place they stopped, so the published
                 # sheet served the eleven with no row and a reader had to infer it from x/y.
                 'row_index', 'row_label_ar')


def arg(argv, name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


def now_utc():
    import time
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def player(p):
    """One player in the shape the app reads, with x/y in the card's contract.

    Pipeline parent 2026-12-11: this copied `x`/`y` verbatim, so whatever convention the shard used reached the
    published file untouched. Measured on the served `lineups/`: enetpulse 340 of 340 sides and optaSdapi 282 of
    282 carried a unit square with the depth in x, while the card reads x as the width and y as depth from the
    side's own goal line on 0..100. `pitch_coords.normalise` is the one function that converts, and this writer
    never asked it. A pair that cannot be placed comes back (None, None) and the row says so rather than guessing.
    """
    row = {k: (p or {}).get(k) for k in PLAYER_FIELDS}
    row['x'], row['y'] = pitch_coords.normalise((p or {}).get('x'), (p or {}).get('y'))
    return row


def side_block(side):
    return {
        'team_id': side.get('team_id'),
        'team_name_latin': side.get('team_name_latin'),
        'formation': side.get('formation'),
        'coach': side.get('coach'),
        'starters': [player(p) for p in side.get('starters') or []],
        'bench': [player(p) for p in side.get('bench') or []],
        'source_team_id': side.get('source_team_id') or side.get('team_id'),
    }


def confirmed(side):
    """An announced side with a full eleven. Anything less is a prediction or a partial read."""
    return (str((side or {}).get('status') or '').strip().lower() == 'confirmed'
            and len((side or {}).get('starters') or []) >= MIN_STARTERS)


def sheet_for(fixture):
    """The lineup document for a fixture with both sides confirmed, or None when it is not a sheet yet."""
    home, away = fixture.get('home') or {}, fixture.get('away') or {}
    if not (confirmed(home) and confirmed(away)):
        return None
    return {
        'schema': 'match-lineup/1',
        'match_key': fixture.get('match_key'),
        'fotmob_match_id': fixture.get('fotmob_match_id'),
        'lineup_type': 'standard',
        'lineup_source': home.get('source') or away.get('source') or '365scores',
        'venue': fixture.get('venue'),
        'referee': fixture.get('referee'),
        'source_url': home.get('source_url') or away.get('source_url'),
        # The time of the read that saw these eleven, not the time this file was written: a sheet that says
        # when it was written is a sheet that lies about its age on the next cycle.
        'read_at_utc': fixture.get('checked_at') or now_utc(),
        'home': side_block(home),
        'away': side_block(away),
    }


def both_sides_start(doc):
    return bool(len(((doc or {}).get('home') or {}).get('starters') or [])
                and len(((doc or {}).get('away') or {}).get('starters') or []))


def blob(doc):
    return json.dumps(doc, ensure_ascii=False, indent=1) + '\n'


def plan(data, lineups_dir, named):
    """What this run would write: one entry per fixture that is a sheet, with its target path and what is there now."""
    out = []
    for fixture in data.get('fixtures') or []:
        doc = sheet_for(fixture)
        if doc is None:
            continue
        # this document is served (lineups/ is a route the worker answers), so the
        # eleven go out in display order and a player without a photo carries the fallback to draw. Normalised
        # before the comparison below, so "current" is judged on what would actually be written.
        lineup_order.normalise(doc)
        key = fixture.get('match_key')
        path = os.path.join(lineups_dir, (named.get(key) or slug(key)) + '.json')
        current = None
        if os.path.exists(path):
            try:
                with open(path, encoding='utf-8') as fh:
                    current = json.load(fh)
            except (OSError, ValueError):
                current = None
        if both_sides_start(current) and (current or {}).get('lineup_source') != doc['lineup_source']:
            # another source's announced sheet is already here and carries more than this document does
            out.append({'key': key, 'path': path, 'state': 'kept_from_another_source', 'doc': doc})
        elif current == doc:
            out.append({'key': key, 'path': path, 'state': 'current', 'doc': doc})
        elif current is None:
            out.append({'key': key, 'path': path, 'state': 'new', 'doc': doc})
        else:
            out.append({'key': key, 'path': path, 'state': 'rewritten', 'doc': doc})
    return out


def main(argv):
    write = '--write' in argv
    predicted = arg(argv, '--predicted', os.path.join(ROOT, PREDICTED))
    lineups_dir = arg(argv, '--lineups', os.path.join(ROOT, LINEUP_DIR))
    with open(predicted, encoding='utf-8') as fh:
        data = json.load(fh)
    rows = plan(data, lineups_dir, existing_names(ROOT))
    counts = {'new': 0, 'rewritten': 0, 'current': 0, 'kept_from_another_source': 0}
    for row in rows:
        counts[row['state']] += 1
        if row['state'] in ('new', 'rewritten'):
            print('  %-9s %s' % (row['state'], os.path.basename(row['path'])))
            if write:
                os.makedirs(lineups_dir, exist_ok=True)
                with open(row['path'], 'w', encoding='utf-8') as fh:
                    fh.write(blob(row['doc']))
    print('confirmed sheets=%d new=%d rewritten=%d current=%d kept_from_another_source=%d'
          % (len(rows), counts['new'], counts['rewritten'], counts['current'],
             counts['kept_from_another_source']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

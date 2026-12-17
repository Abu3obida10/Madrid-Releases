#!/usr/bin/env python3
"""Put the XI a team's own confirmed sheets predict into the file the screen reads.

`predicted_lineups_history.json` is built beside this lane: for every fixture it asks
what the team's last confirmed lineups say the XI will be. The screen reads
`expected_lineups.json` and nothing else, so a prediction that stays in the history file
is a prediction nobody sees.

What this merge will not do, and each one is a condition the owner set:

  * no plan without a formation - a side whose history could not settle a shape is left
    empty and says why, because eleven names with no shape is a picture that lies;
  * it never writes `first_seen_utc`, `first_seen_ever_utc` or `sheet_last_changed_utc` -
    those say when a real sheet was first seen, and a prediction has no such moment;
  * a confirmed XI always wins - a prediction is written only into a side that carries
    nothing, never over a sheet the source stated;
  * the row keeps saying it is predicted, in every field that speaks about it.

Run after `build_predicted_lineups_history.py` in the same cycle: the history file is
generated, not committed.
"""
import argparse
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY = os.path.join(ROOT, 'predicted_lineups_history.json')
EXPECTED = os.path.join(ROOT, 'expected_lineups.json')

# the three fields that belong to a sheet a source stated, never to a prediction
NEVER_FROM_A_PREDICTION = ('first_seen_utc', 'first_seen_ever_utc', 'sheet_last_changed_utc')


def load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def side_is_empty(block):
    """A side carries nothing when it has no players, or no block at all."""
    if not isinstance(block, dict):
        return True
    for k in ('starters', 'rows'):
        if block.get(k):
            return False
    return True


def _positions_n(players):
    """How many of these players carry a real x and y. A boolean is not a coordinate."""
    def ok(p):
        return (isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool) and 0 <= p.get('x') <= 100
                and isinstance(p.get('y'), (int, float)) and not isinstance(p.get('y'), bool) and 0 <= p.get('y') <= 100)
    return sum(1 for p in (players or []) if ok(p))


def predicted_side(src, side):
    """One side block in the shape `expected_lineups.json` carries, from the history row.

    Returns None when the history could not state a shape: a formation of null means the
    team's last five sheets did not settle on one, and eleven names under no shape is not
    a prediction worth drawing.
    """
    if not isinstance(src, dict) or not src.get('predicted_from_history'):
        return None
    formation = src.get('formation')
    if not formation:
        return None
    players = src.get('starters') or []
    if not players:
        return None
    out = {
        'team_name_ar': src.get('team_name_ar'),
        'team_id': src.get('team_id'),
        'status': 'predicted',
        'status_label_ar': 'متوقعة',
        'status_source_ar': 'من آخر %d تشكيل مؤكد' % len(src.get('lineups_used') or []),
        'status_downgraded': None,
        'formation': formation,
        # Owner 2026-12-16 (parent 20:52 Cairo): the flag is the number of players that carry x and y, not a word
        # copied from the row this side came from. The 18:00Z run refused on two sides that said `true` with 9 of
        # 11 coordinates - a side a screen cannot draw as a pitch, and `true` told it to try.
        'field_positions_n': _positions_n(players),
        'has_field_positions': _positions_n(players) == 11,
        'source': 'predicted_lineups_history',
        'source_url': None,
        'source_page_url': None,
        'sources_seen': list(src.get('sources_seen') or []),
        'single_source': src.get('single_source'),
        'predicted_from_history': True,
        'lineups_used': list(src.get('lineups_used') or []),
        'starters': players,
        'rows': players,
        'bench': [],
    }
    for k in NEVER_FROM_A_PREDICTION:
        out.pop(k, None)
    return out


def merge(expected, history, write=False):
    """Fill empty sides with the history's prediction. Returns the counts, never guesses."""
    by_key = {}
    for row in (history.get('matches') or []):
        if row.get('match_key'):
            by_key[row['match_key']] = row
    counts = {'fixtures_seen': 0, 'sides_added': 0, 'fixtures_with_both_sides_after': 0,
              'skipped_no_formation': 0, 'skipped_side_not_empty': 0, 'skipped_no_history_row': 0,
              'history_rows': len(by_key)}
    for fx in (expected.get('fixtures') or []):
        counts['fixtures_seen'] += 1
        filled = False
        row = by_key.get(fx.get('match_key'))
        if row is None:
            counts['skipped_no_history_row'] += 1
            continue
        for side in ('home', 'away'):
            src = row.get(side) or {}
            if not src.get('predicted_from_history'):
                continue
            if not side_is_empty(fx.get(side)):
                counts['skipped_side_not_empty'] += 1
                continue
            block = predicted_side(src, side)
            if block is None:
                counts['skipped_no_formation'] += 1
                continue
            fx[side] = block
            counts['sides_added'] += 1
            filled = True
        if (not side_is_empty(fx.get('home'))) and (not side_is_empty(fx.get('away'))):
            counts['fixtures_with_both_sides_after'] += 1
        # 2026-12-16 (parent 15:24 Cairo): a side this merge fills is an XI the screen can draw, and the row's own
        # `state` and `reason_ar` were left saying it had none. Measured on the served file of 2026-12-16T09:28Z:
        # nine fixtures carried both sides at eleven starters with `state: none` and «التشكيلة لسه ما نزلتش» - the
        # screen would tell the owner a sheet is not out while holding it. The row is restated from what it now
        # carries, and the sentence that says there is no XI goes with the absence it described.
        if filled:
            have_home, have_away = (not side_is_empty(fx.get('home'))), (not side_is_empty(fx.get('away')))
            fx['state'] = 'both' if (have_home and have_away) else 'one_side'
            fx['reason_ar'] = None
            counts['rows_restated'] = counts.get('rows_restated', 0) + 1
    if write:
        with open(EXPECTED, 'w', encoding='utf-8') as fh:
            json.dump(expected, fh, ensure_ascii=False, indent=1)
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--history', default=HISTORY)
    ap.add_argument('--expected', default=EXPECTED)
    args = ap.parse_args(argv)
    if not os.path.exists(args.history):
        print('no predicted_lineups_history.json: nothing to merge (run build_predicted_lineups_history.py first)')
        return 0
    counts = merge(load(args.expected), load(args.history), write=args.write)
    print('predicted merge: ' + ' | '.join('%s=%s' % (k, counts[k]) for k in counts))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Rewrite a shard whose coordinates are a unit square into the card's pitch.

Owner 2026-12-18 (parent 18:37 Cairo): "708 من 1008 جهة بترسم ملعب غلط - الإحداثيات 0..1 والمحورين مقلوبين. ده مش
تفصيلة بيانات، ده ملعب بايظ على شاشة الماتش."

The conversion itself has lived in `pitch_coords.normalise` since 2026-12-08, and every writer calls it, so a shard
written since then is already on 0..100 with the depth in y. The 700 sides this script repairs are shards written
before that, which no writer will ever touch again: a shard is written once and read for ever.

Which conversion, per side, is decided by the side's own structure, never by a rule applied to a whole lane: the
guard's test (`lineup_coords_guard.py`) asks which axis carries the formation's rows. If y already carries them, the
side only needs x100. If x carries them, the axes are swapped and the pair is transposed as well. A side where neither
axis carries the rows is left exactly as it is - that is a `coords_rows` defect, and converting it would be a guess.

Usage: normalise_shard_coordinates.py [--lineups lineups] [--write] [--limit N]
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pitch_coords  # noqa: E402

ROOT = os.path.dirname(HERE)
BAND = 1.5
UNIT = 1.5


def rows_of(formation):
    parts = str(formation or '').replace(':', '-').split('-')
    if len(parts) < 2 or not all(p.strip().isdigit() for p in parts):
        return None
    return len(parts) + 1


def bands(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > BAND:
            out.append(v)
    return len(out)


def placed(side):
    return [p for p in (side.get('starters') or [])
            if isinstance(p.get('x'), (int, float)) and isinstance(p.get('y'), (int, float))
            and not isinstance(p.get('x'), bool) and not isinstance(p.get('y'), bool)]


def decide(side):
    """'scale', 'swap' or None - how this side's own structure says it must be converted."""
    starters = placed(side)
    if not starters:
        return None
    xs = [float(p['x']) for p in starters]
    ys = [float(p['y']) for p in starters]
    if max(max(xs), max(ys)) > UNIT:
        return None            # already on 0..100 (or a scale this file cannot prove)
    rows = rows_of(side.get('formation'))
    if rows is None:
        return None
    if bands([v * 100.0 for v in ys]) == rows:
        return 'scale'
    if bands([v * 100.0 for v in xs]) == rows:
        return 'swap'
    return None


def convert(side, how):
    changed = 0
    for p in side.get('starters') or []:
        x, y = p.get('x'), p.get('y')
        if not (isinstance(x, (int, float)) and isinstance(y, (int, float))):
            continue
        if how == 'swap':
            p['x'], p['y'] = round(float(y) * 100.0, 2), round(float(x) * 100.0, 2)
        else:
            p['x'], p['y'] = round(float(x) * 100.0, 2), round(float(y) * 100.0, 2)
        changed += 1
    side['coords_normalised'] = how
    return changed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--lineups', default=os.path.join(ROOT, 'lineups'))
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)

    st = {'shards': 0, 'sides': 0, 'scaled': 0, 'swapped': 0, 'unproven': 0, 'players': 0, 'files_written': 0}
    for path in sorted(glob.glob(os.path.join(a.lineups, '*.json'))):
        if a.limit and st['shards'] >= a.limit:
            break
        st['shards'] += 1
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        touched = False
        for name in ('home', 'away'):
            side = doc.get(name)
            if not isinstance(side, dict):
                continue
            st['sides'] += 1
            how = decide(side)
            if how is None:
                if placed(side) and max(max(float(p['x']) for p in placed(side)),
                                        max(float(p['y']) for p in placed(side))) <= UNIT:
                    st['unproven'] += 1
                continue
            st['players'] += convert(side, how)
            st['scaled' if how == 'scale' else 'swapped'] += 1
            touched = True
        if touched:
            st['files_written'] += 1
            if a.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')
    print('shards %d | sides %d | converted %d (scaled %d, swapped %d) | players %d | unproven %d | files written %d'
          % (st['shards'], st['sides'], st['scaled'] + st['swapped'], st['scaled'], st['swapped'],
             st['players'], st['unproven'], st['files_written']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

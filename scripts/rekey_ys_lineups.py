"""Rekey ys_lineups.json onto the centre's key space, with a dry run by default.

2026-12-12 (parent): the file this migrates was deleted from the repo by 64ec09c98 ("remove a file nothing reads")
and no lane writes it any more, so the default target is a path in no tree. The script is kept - a migration is
history, and if the file comes back the rules still apply - but it says that out loud instead of dying on
FileNotFoundError, and it names what a reader should check. `--target` still takes any other copy.

Owner 2026-12-08. `ys_lineups.json` is the one file in this group whose builder is not in this repo - nothing here
writes it, it is published by the lane that produces it. So the rekey cannot be wired into a builder; it is a
migration that can be run once, and again whenever the file comes back with name keys.

Measured 2026-12-08: all 67 of its rows were keyed `date|HH:MM|home-slug|away-slug`, and all 67 are recorded as a
`legacy_keys` entry on a `match_center.json` row, so the centre already knows every one of them. Nothing here
compares names.

    python3 scripts/rekey_ys_lineups.py                 # dry run, prints the counters
    python3 scripts/rekey_ys_lineups.py --write         # rewrites the file

A row that no rule can resolve keeps its own key and is counted in `rekey.unkeyed_name_key`; it is never dropped.
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import centre_legacy_map as clm  # noqa: E402

TARGET = os.path.join(ROOT, 'ys_lineups.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
FOTMOB = os.path.join(ROOT, 'data', 'fotmob_match_ids.json')


def fotmob_map(path=FOTMOB):
    """{fotmob match id: centre key} from the verified id file.

    69 of this file's rows carry no match_key at all; they are identified by `id`, which is a FotMob match id
    (all 69 are in this map). Without it those rows stay keyless and only a person can find them.
    """
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for mk, v in (doc.get('ids') or {}).items():
        fid = (v or {}).get('fotmob_id')
        if fid and clm.is_canonical(mk):
            out.setdefault(str(fid), mk)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', default=TARGET)
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)

    if not os.path.exists(a.target):
        raise SystemExit(
            'no file at %s: ys_lineups.json left the repo in 64ec09c98 and no lane writes it, so there is nothing '
            'to rekey. Pass --target with the copy you mean, or check `git log --diff-filter=D -- ys_lineups.json` '
            'before assuming it should exist.' % a.target)
    with open(a.target, encoding='utf-8') as f:
        doc = json.load(f)
    centre_rows = clm.load_centre_rows(a.centre)
    if not centre_rows:
        raise SystemExit('refusing to rekey: %s carries no rows, so no key can be resolved' % a.centre)

    rows = doc.get('rows') or []
    fmap = fotmob_map()
    rows_out, counts, key_map = clm.rekey_rows(
        rows, clm.legacy_map(centre_rows),
        id_maps={'id': fmap, 'game_365_id': clm.id_map(rows, 'game_365_id'),
                 'ys_match_id': clm.id_map(rows, 'ys_match_id')},
        id_fields=('id', 'game_365_id', 'ys_match_id'))
    counts['centre_legacy_keys'] = len(clm.legacy_map(centre_rows))
    counts['fotmob_ids_known'] = len(fmap)
    doc['rows'] = rows_out
    doc['rekey'] = dict(counts, at=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        note=('Keyed on the centre\'s key space. A row that no rule could resolve keeps its own '
                              'name key and is counted under unkeyed_name_key, never dropped.'))
    if key_map:
        doc['key_map'] = key_map

    print(json.dumps({'target': a.target, 'rekey': counts, 'key_map': len(key_map), 'write': a.write},
                     ensure_ascii=False, indent=1))
    if a.write:
        tmp = a.target + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, a.target)
        print('written', a.target)
    return 0


if __name__ == '__main__':
    sys.exit(main())

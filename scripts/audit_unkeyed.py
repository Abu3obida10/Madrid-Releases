"""How much of a served file the centre's key space cannot reach - a counter, no rekey.

Owner 2026-12-08. Two files are keyed by team name and carry no id of their own in the row:
`match_satellite.json` (128 rows) and `team_stats.json` (98). Neither is rekeyed: with no id in the row there is
nothing to join on except the centre's own record of the keys it replaced, and the owner's decision is to count the
size of the problem before touching either file.

The counter separates three different things, because "unkeyed" on its own hides the one that matters:

  * `centre_records_it` - the row's key is recorded on a `match_center.json` row as a key it replaced. The row is
    joinable today through that record; it is only the file's own key that is old.
  * `no_record` - nothing maps this key. This is the real unjoinable set.
  * `no_key` - the row carries no key at all.

Measured 2026-12-08 against a 495-row centre with 570 recorded legacy keys: match_satellite 119 recorded / 9 not,
team_stats 97 recorded / 1 not. So the two files are not in an end state - they are almost entirely joinable, and
what is missing is the key on the row, not the fixture.

    python3 scripts/audit_unkeyed.py                          # the two files, JSON out
    python3 scripts/audit_unkeyed.py --write                  # also stamp `unkeyed` into each document
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import centre_legacy_map as clm  # noqa: E402

DEFAULT_FILES = ('match_satellite.json', 'team_stats.json')


def audit(path, centre_rows, write=False):
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    counts = clm.unkeyed_counts(clm.rows_of_doc(doc), centre_rows)
    if write:
        doc['unkeyed'] = counts
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('files', nargs='*', default=list(DEFAULT_FILES))
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)

    centre_rows = clm.load_centre_rows(a.centre)
    if not centre_rows:
        raise SystemExit('refusing to audit: %s carries no rows, so nothing can be resolved against it' % a.centre)
    out = {}
    for name in a.files:
        path = name if os.path.isabs(name) else os.path.join(ROOT, name)
        if not os.path.exists(path):
            out[name] = {'error': 'not in this checkout'}
            continue
        out[name] = audit(path, centre_rows, write=a.write)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""A team name with no record of where it came from is refused, by row.

Owner 2026-12-15 (parent 19:56 Cairo): "a guard that fails when the name is there and the source is not - like any
other guard, and measured from the published file."

Why it exists: `competition_ar_provenance` answers "which page said this" on 860 of 860 rows of the published centre
and `team_name_provenance` answered it on none. A club that appears under two spellings cannot be explained, and the
same club showing two different numbers on two screens is the symptom the owner keeps seeing.

Measured on `match_center.json` at `updated_at 2026-12-15T17:51:51Z` before the field existed: 860 rows, 860 with a
team name, 0 with a provenance. After `mark_team_name_provenance`: 860 of 860 carry the field, and it says 394 came
from `data/team_names.json` and 466 were carried because the table has no decided row for that id - which is the
number that matters, because a carried name is a name nobody decided.

    python3 scripts/check_team_name_provenance.py            # reads match_center.json, exits 1 on a gap
"""

from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')


def gaps(doc):
    """[(match_key, why)] for every row that publishes a team name and no provenance for it."""
    out = []
    for rec in (doc.get('matches') or []):
        if not isinstance(rec, dict):
            continue
        named = bool(rec.get('home_ar') or rec.get('away_ar'))
        prov = rec.get('team_name_provenance')
        if named and not isinstance(prov, dict):
            out.append((rec.get('match_key'), 'the row publishes a team name and carries no team_name_provenance'))
        elif named and not prov.get('source'):
            out.append((rec.get('match_key'), 'team_name_provenance carries no source'))
        elif not named and isinstance(prov, dict) and prov.get('source'):
            out.append((rec.get('match_key'), 'the row has no team name and claims a source for one'))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default=CENTRE)
    ap.add_argument('--max-named', type=int, default=12)
    a = ap.parse_args(argv)
    with open(a.path, encoding='utf-8') as fh:
        doc = json.load(fh)
    rows = doc.get('matches') or []
    found = gaps(doc)
    if not found:
        print('team_name_provenance: every one of the %d rows that publishes a team name says where it came from'
              % len(rows))
        return 0
    print('team_name_provenance: %d row(s) publish a team name without a source:' % len(found))
    for key, why in found[:a.max_named]:
        print('  %s: %s' % (key, why))
    if len(found) > a.max_named:
        print('  ... and %d more' % (len(found) - a.max_named))
    print('::error::TEAM NAME PROVENANCE: %d row(s) publish a name and no source for it' % len(found))
    return 1


if __name__ == '__main__':
    sys.exit(main())

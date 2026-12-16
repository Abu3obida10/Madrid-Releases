"""A team name with no record of where it came from is refused, by row and by side.

Owner 2026-12-15 (parent 19:56 Cairo): "a guard that fails when the name is there and the source is not - like any
other guard, and measured from the published file."
Owner 2026-12-16 (parent 09:52 Cairo): "a row with no name has to show in the count, not pass."

Why it exists: `competition_ar_provenance` answers "which page said this" on every row of the published centre and
`team_name_provenance` answered it on none. A club that appears under two spellings cannot be explained, and the
same club showing two different numbers on two screens is the symptom the owner keeps seeing.

The first version of this file measured one thing - a row that publishes a name and carries no provenance - and it
passed the served file while that file published NO team name at all: 872 rows, 0 named, 0 gaps. A guard whose clean
verdict is also what a file with nothing on it looks like is not measuring the file. It measures three things now:

  * a side that publishes a name and cites no file                     -> fails, by row and side
  * a side that publishes no name                                      -> fails, and is counted
  * `team_names_unnamed` on the document disagreeing with the rows     -> fails (a count that lies)

    python3 scripts/check_team_name_provenance.py                     # reads match_center.json
    python3 scripts/check_team_name_provenance.py --url https://...   # reads the served route
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')
SIDES = ('home', 'away')


def measure(doc):
    """(named, unnamed, unsourced, by_source) over the sides of every row in the document."""
    named = unnamed = 0
    unsourced = []
    by_source = {}
    for rec in (doc.get('matches') or []):
        if not isinstance(rec, dict):
            continue
        prov = rec.get('team_name_provenance')
        sides = (prov or {}).get('sides') if isinstance(prov, dict) else None
        for side in SIDES:
            name = (rec.get(side + '_ar') or '').strip()
            if not name:
                unnamed += 1
                unsourced.append((rec.get('match_key'), side,
                                  'publishes no team name (team_names_unnamed must say why)'))
                continue
            named += 1
            src = ((sides or {}).get(side) or {}).get('source') if isinstance(sides, dict) else None
            if not src:
                unsourced.append((rec.get('match_key'), side,
                                  'publishes %r and no file is cited for it' % (name,)))
                continue
            by_source[src] = by_source.get(src, 0) + 1
    return named, unnamed, unsourced, by_source


def declared_unnamed(doc):
    """The rows the document itself says lost a name: {match_key, side} pairs."""
    return {(u.get('match_key'), u.get('side')) for u in (doc.get('team_names_unnamed') or [])
            if isinstance(u, dict)}


def gaps(doc):
    """[(match_key, side, why)] for every side of every row that cannot answer where its name came from."""
    named, unnamed, unsourced, _ = measure(doc)
    declared = declared_unnamed(doc)
    found = list(unsourced)
    # a document that carries unnamed rows must carry them by name; a count with no rows behind it is the same
    # silence in a different shape.
    for key, side in declared:
        if not any(r.get('match_key') == key and (r.get(side + '_ar') or '').strip()
                   for r in (doc.get('matches') or []) if isinstance(r, dict)):
            continue
        found.append((key, side, 'team_names_unnamed names this row and the row publishes a name'))
    return found


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--path', default=CENTRE)
    ap.add_argument('--url', help='read the served route instead of a file on disk')
    ap.add_argument('--max-named', type=int, default=12)
    a = ap.parse_args(argv)
    if a.url:
        with urllib.request.urlopen(a.url, timeout=45) as fh:
            doc = json.loads(fh.read().decode('utf-8'))
        where = a.url
    else:
        with open(a.path, encoding='utf-8') as fh:
            doc = json.load(fh)
        where = a.path
    rows = doc.get('matches') or []
    named, unnamed, unsourced, by_source = measure(doc)
    found = gaps(doc)
    print('team_name_provenance on %s: %d row(s), %d side(s) named, %d side(s) unnamed'
          % (where, len(rows), named, unnamed))
    for src, n in sorted(by_source.items(), key=lambda kv: -kv[1]):
        print('  %-20s %d side(s)' % (src, n))
    if not found:
        print('team_name_provenance: every named side of all %d rows says which file states the name' % len(rows))
        return 0
    print('team_name_provenance: %d side(s) cannot say where their name came from:' % len(found))
    for key, side, why in found[:a.max_named]:
        print('  %s [%s]: %s' % (key, side, why))
    if len(found) > a.max_named:
        print('  ... and %d more' % (len(found) - a.max_named))
    print('::error::TEAM NAME PROVENANCE: %d side(s) publish a name with no source, or no name at all' % len(found))
    return 1


if __name__ == '__main__':
    sys.exit(main())

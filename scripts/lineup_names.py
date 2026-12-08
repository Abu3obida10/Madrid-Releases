#!/usr/bin/env python3
"""Arabic names for a lineup side, borrowed only from witnesses: same club, same Latin name, two documents.

Owner 2026-12-08 (parent). One per-match document can carry an Arabic name for a player whose side in another
document does not, and the served shard is built from those documents. Filling the gap at build time keeps a name
that already exists in the corpus from disappearing with the next rebuild of a single document.

Two rules, both the owner's:
  - a name is written only when at least two documents of the same club carry it for the same exact Latin name;
  - it is written with `name_ar_verified: false`, because the witness is a name and not a source id.

This is a stopgap, not the fix: the lane that writes the per-match documents is where the name belongs. Nothing here
makes a name true. It stops a true one from being lost.
"""

WITNESSES = 2
SOURCE = 'exact-latin-name:2-witnesses'


def club_of(side):
    """The club a side belongs to, by id when it has one: a name is not an identity."""
    side = side or {}
    if side.get('team_id') not in (None, ''):
        return ('id', str(side.get('team_id')))
    name = (side.get('team_name_ar') or side.get('team_name_latin') or '').strip()
    return ('name', name)


def index(docs):
    """(club, Latin name) -> {Arabic name: number of documents that carry it}."""
    seen = {}
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        found = set()
        for which in ('home', 'away'):
            side = doc.get(which) or {}
            club = club_of(side)
            for p in side.get('starters') or []:
                latin = (p.get('name_latin') or '').strip()
                arabic = (p.get('name_ar') or '').strip()
                if latin and arabic:
                    found.add((club, latin, arabic))
        for key in found:
            seen[key] = seen.get(key, 0) + 1
    out = {}
    for (club, latin, arabic), count in seen.items():
        out.setdefault((club, latin), {})[arabic] = count
    return out


def fill(side, names):
    """Write the Arabic name on the starters of one side when the corpus carries it twice. Returns how many."""
    if not names:
        return 0
    club = club_of(side)
    filled = 0
    for p in side.get('starters') or []:
        if (p.get('name_ar') or '').strip():
            continue
        latin = (p.get('name_latin') or '').strip()
        if not latin:
            continue
        votes = {k: v for k, v in (names.get((club, latin)) or {}).items() if v >= WITNESSES}
        if len(votes) != 1:
            # nothing carries it twice, or two names stand equally: that is not a fact, so the side keeps the
            # Latin name rather than wearing a guess (owner 2026-12-08)
            continue
        p['name_ar'] = next(iter(votes))
        p['name_ar_source'] = SOURCE
        p['name_ar_verified'] = False
        filled += 1
    return filled


def index_of(root, docs_dir='lineups'):
    """The witness index over every per-match document the tree carries."""
    import glob
    import json
    import os
    docs = []
    for path in sorted(glob.glob(os.path.join(root, docs_dir, '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                docs.append(json.load(fh))
        except (OSError, ValueError):
            continue
    return index(docs)

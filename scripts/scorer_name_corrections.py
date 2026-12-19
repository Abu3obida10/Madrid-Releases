#!/usr/bin/env python3
"""The Arabic scorer name a row should print, keyed by the 365 athlete id.

Owner 2026-12-19 (parent 13:58 EET). `data/name_corrections.json` is keyed by (field, the Arabic text it replaces),
which describes one defect class: a wrong spelling. The fourteen cases measured on 2026-12-19 are a different class -
the Arabic name is a correct name, of a different player (`ساول جارسيا` on a row whose Latin is `Mario Garcia`). A
table keyed by the Arabic text cannot see that defect, which is why 208 entries caught none of the fourteen.

Keyed by id. The five rows that carry no id are matched on the folded Latin full name AND the competition, and the
match must return exactly one row:
    applied              - one row, the name is written
    unmatched:no_row     - nothing matched
    unmatched:ambiguous  - more than one matched; a name on the wrong player is worse than a missing name
All three are counted, so `unmatched` cannot become the bin that swallows everything.
"""
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATH = os.path.join(ROOT, 'data', 'scorer_name_corrections.json')

COUNTS = {'applied': 0, 'unmatched:no_row': 0, 'unmatched:ambiguous': 0}


def fold(text):
    s = unicodedata.normalize('NFKD', str(text or '')).lower()
    return re.sub(r'[^a-z0-9]+', '', s)


def load(path=None):
    try:
        with open(path or PATH, encoding='utf-8') as handle:
            doc = json.load(handle)
    except (OSError, ValueError):
        return []
    return doc.get('corrections') or []


def find(correction, candidates):
    """The one candidate this correction names, or None with a reason. `candidates` are dicts with player_id,
    player_latin and competition."""
    pid = str(correction.get('player_id') or '').strip()
    if pid:
        hits = [c for c in candidates if str(c.get('player_id') or '').strip() == pid]
    else:
        want = fold(correction.get('player_latin'))
        comp = str(correction.get('competition') or '').strip()
        hits = [c for c in candidates
                if fold(c.get('player_latin')) == want
                and str(c.get('competition') or '').strip() == comp]
    if not hits:
        return None, 'unmatched:no_row'
    if len(hits) > 1:
        return None, 'unmatched:ambiguous'
    return hits[0], 'applied'


def apply(corrections, candidates, write):
    """Call write(candidate, correction) for each correction that names exactly one candidate."""
    report = {'applied': 0, 'unmatched:no_row': 0, 'unmatched:ambiguous': 0, 'rows': []}
    for correction in corrections:
        hit, verdict = find(correction, candidates)
        report[verdict] += 1
        report['rows'].append({'player_id': correction.get('player_id'),
                               'player_latin': correction.get('player_latin'),
                               'competition': correction.get('competition'), 'verdict': verdict})
        if verdict == 'applied':
            write(hit, correction)
    COUNTS.update({k: report[k] for k in COUNTS})
    return report


def suppress_the_arabic_name(row, correction):
    """Write the decision on the row: no Arabic name, the Latin one, and why - never a name this table does not have.

    Owner 2026-12-19 (parent 17:46 EET): the table says the Arabic name on the row is WRONG, not what the right one
    is, and the wrong one came from 365 - so re-reading 365 returns the same wrong name. A row that matches a
    correction publishes `player_ar: null`, `name_ar_suppressed: true`, the reason, and keeps the Latin name the row
    already carries, so the screen shows the Latin name for that row and for no other.
    """
    if not isinstance(row, dict):
        return False
    row['name_ar_suppressed'] = True
    row['suppressed_reason'] = correction.get('suppressed_reason') or correction.get('problem')
    row['name_ar_suppressed_from'] = row.get('player_ar') or row.get('name_ar')
    row['player_ar'] = None
    if correction.get('latin'):
        row['name_latin'] = correction['latin']
    row['name_ar_suppressed_by'] = 'data/scorer_name_corrections.json'
    return True


def apply_to_rows(corrections, rows, competition_of=None, write=suppress_the_arabic_name):
    """Run the corrections over a list of rows, with the competition each row belongs to."""
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        candidates.append({'player_id': row.get('player_id') or row.get('player_365_id'),
                           'player_latin': row.get('player_en') or row.get('player_latin') or row.get('player'),
                           'competition': (competition_of(row) if competition_of else row.get('competition')),
                           '_row': row})
    return apply(corrections, candidates, lambda cand, corr: write(cand['_row'], corr))

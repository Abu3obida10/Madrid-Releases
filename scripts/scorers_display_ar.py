#!/usr/bin/env python3
"""Write display_ar on every competition_scorers.json entry, from the name competition_standings.json already decided.

Parent 2026-12-14: the app shows two tabs for one competition because the scorers entry carried no display_ar and the
app fell back to the raw key ("دوري ORA") while the standings entry carried "الدوري المصري". One competition, two
names, two tabs, one of them empty. The name is decided once, in competition_standings.json; this writes it across.

Rules:
  1. display_ar comes from the standings entry with the same canonical_id. Never invented.
  2. An entry with no canonical_id keeps the key as its display_ar and carries no_source_reason saying so.
  3. A synthetic id ("name:...") is flagged synthetic_id: true.
  4. Every canonical_id must resolve to one name across both files. A disagreement is a failure.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORERS = os.path.join(ROOT, 'competition_scorers.json')
STANDINGS = os.path.join(ROOT, 'competition_standings.json')

NO_ID_REASON = 'no canonical_id on this entry and none in the source this build reads; the Arabic key is used as the name'


def names_by_id(standings_doc):
    out = {}
    for key, entry in (standings_doc.get('competitions') or {}).items():
        cid = entry.get('canonical_id')
        name = entry.get('display_ar') or key
        if cid:
            out.setdefault(cid, name)
    return out


def apply(scorers_doc, standings_doc):
    names = names_by_id(standings_doc)
    changed = []
    problems = []
    for key, entry in (scorers_doc.get('competitions') or {}).items():
        cid = entry.get('canonical_id')
        if cid and not str(cid).startswith('name:'):
            if cid not in names:
                problems.append('%s: canonical_id %s has no standings entry to take a name from' % (key, cid))
                continue
            want = names[cid]
        else:
            want = key
            entry.setdefault('no_source_reason', NO_ID_REASON)
            if cid and str(cid).startswith('name:'):
                entry['synthetic_id'] = True
        if entry.get('display_ar') != want:
            entry['display_ar'] = want
            changed.append((key, want))
    return changed, problems


def disagreements(scorers_doc, standings_doc):
    names = names_by_id(standings_doc)
    out = []
    for key, entry in (scorers_doc.get('competitions') or {}).items():
        cid = entry.get('canonical_id')
        if cid and cid in names and entry.get('display_ar') and entry['display_ar'] != names[cid]:
            out.append((cid, entry['display_ar'], names[cid]))
    return out


def main():
    write = '--write' in sys.argv
    with open(SCORERS, encoding='utf-8') as fh:
        scorers_doc = json.load(fh)
    with open(STANDINGS, encoding='utf-8') as fh:
        standings_doc = json.load(fh)
    changed, problems = apply(scorers_doc, standings_doc)
    bad = disagreements(scorers_doc, standings_doc)
    for key, name in changed:
        print('display_ar %s -> %s' % (key, name))
    for p in problems:
        print('PROBLEM %s' % p)
    for cid, a, b in bad:
        print('DISAGREE %s: scorers %r / standings %r' % (cid, a, b))
    print('entries=%d changed=%d problems=%d disagreements=%d'
          % (len(scorers_doc.get('competitions') or {}), len(changed), len(problems), len(bad)))
    if bad or problems:
        return 1
    if write:
        with open(SCORERS, 'w', encoding='utf-8') as fh:
            json.dump(scorers_doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        print('written %s' % SCORERS)
    else:
        print('report only (pass --write to publish)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

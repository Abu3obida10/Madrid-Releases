#!/usr/bin/env python3
"""Guard: the canon table and the alias table must not contradict each other.

Owner 2026-12-07. Two tables decide what a team is called and which id it carries, and they were built
separately: team_canon.json (cid -> names, the identity behind the canon key) and data/club_name_aliases.json
(the spelling table the cards print). A guard rather than a merge, because the two answer different questions
and folding them together would make one of them the source of identity by accident.

What it refuses, and why each one is a defect somebody would see:
  one_club_two_ids   an alias pair (canonical + alias) sits on two different cids. Two ids for one club splits
                     its fixtures in two, and the card then shows the same club twice under two spellings.
  two_clubs_one_id   a forbidden pair, or an age-group name and its senior club, share one cid. One badge on two
                     clubs is the error nobody notices until a user does.
  arabic_name_lost   a team whose Arabic name was dropped by a merge it records in merged_from. The club is then
                     printable only in Latin, on an Arabic card, and the merge that did it is named in the row.

Read-only. It never writes team_canon.json; the writer is build_canon.py, and this is what says whether what it
wrote holds together.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import club_aliases  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANON = os.path.join(ROOT, 'team_canon.json')
ALIASES = os.path.join(ROOT, 'data', 'club_name_aliases.json')


def pairs_from_aliases(doc):
    """(canonical, alias) pairs the table says are one club, plus the pairs it says are never one club."""
    same, different = [], []
    for entry in doc.get('clubs') or []:
        can = entry.get('canonical')
        if not can:
            continue
        for a in entry.get('aliases') or []:
            if a:
                same.append((can, a))
    for item in doc.get('do_not_alias') or []:
        if isinstance(item, dict) and item.get('a') and item.get('b'):
            different.append((item['a'], item['b']))
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            different.append((item[0], item[1]))
    for a, b in club_aliases._FORBIDDEN:  # the table's own hard rule, whether or not the file repeats it
        different.append((a, b))
    seen, deduped = set(), []
    for a, b in different:
        k = (club_aliases.norm(a), club_aliases.norm(b))
        if k not in seen:
            seen.add(k)
            deduped.append((a, b))
    return same, deduped


def check(teams, alias_doc):
    """Return a list of (check, detail) problems. Empty means the two tables agree."""
    problems = []
    by_name = {}
    for t in teams or []:
        cid = t.get('cid')
        names = [n for n in (t.get('names_ar') or []) if n]
        merged_ar = [m for m in (t.get('merged_from') or [])
                     if isinstance(m, str) and m.startswith('n:') and m[2:].strip()]
        if not names and merged_ar:
            problems.append(('arabic_name_lost', {'cid': cid, 'merged_from': sorted(set(merged_ar))[:3],
                                                  'latin': (t.get('names_latin') or [])[:1]}))
        for n in names:
            by_name.setdefault(club_aliases.norm(n), set()).add(cid)

    def ids_for(name):
        return by_name.get(club_aliases.norm(name)) or set()

    same, different = pairs_from_aliases(alias_doc)
    for can, alias in same:
        a, b = ids_for(can), ids_for(alias)
        if a and b and not (a & b):
            problems.append(('one_club_two_ids', {'canonical': can, 'alias': alias,
                                                 'canonical_ids': sorted(a), 'alias_ids': sorted(b)}))
    for x, y in different:
        shared = ids_for(x) & ids_for(y)
        if shared:
            problems.append(('two_clubs_one_id', {'a': x, 'b': y, 'shared_ids': sorted(shared)}))
    # An age-group side and a senior side never share an id: one badge would land on the other team's fixture.
    for t in teams or []:
        ar = [n for n in (t.get('names_ar') or []) if n]
        age = [n for n in ar if club_aliases.is_age_group(n)]
        senior = [n for n in ar if not club_aliases.is_age_group(n)]
        if age and senior:
            problems.append(('two_clubs_one_id', {'a': senior[0], 'b': age[0],
                                                 'shared_ids': [t.get('cid')]}))
    return problems


def main():
    canon = json.load(open(CANON, encoding='utf-8'))
    aliases = json.load(open(ALIASES, encoding='utf-8'))
    teams = canon.get('teams') or []
    problems = check(teams, aliases)
    by_check = {}
    for name, detail in problems:
        by_check.setdefault(name, []).append(detail)
    print(f'canon writer guard: {len(teams)} teams | {len(problems)} problems')
    for name in sorted(by_check):
        print(f'  {name}: {len(by_check[name])}')
        for d in by_check[name][:5]:
            print('    ', json.dumps(d, ensure_ascii=False))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())

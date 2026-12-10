#!/usr/bin/env python3
"""Write the entries ss_alias_grow.py settled into data/ss_aliases.json.

This is the one step that changes the map, and it is deliberately outside the lane: a lane script writes nothing
inside the checkout (tests/test_lineups_lane_writes_nothing_published.py, owner 2026-12-09: "مفيش سكريبت في اللين
بيكتب على ملف بنشره"), and data/ss_aliases.json is a tracked source file. Keeping the write here means the change
is a plain `git diff` on one reviewed file, not a side effect of a cycle.

What it will and will not do:

  add      a name the map does not carry yet, with the id the witness settled
  keep     a name the map already carries, with the same id - reported as already there, nothing written
  refuse   a name the map already carries with a different id, and any entry with no id or no name. A conflict is
           a fact about the map, so it is printed and the file is left alone rather than overwritten.

Every entry in the proposal is checked against the guard's level/sport rule again before it is written: the pass
already did this, and this is the second place a wrong entry could enter the file.

usage: apply_ss_aliases.py [--proposal PATH] [--aliases PATH] [--check]
       --check exits 1 when the map would change, so a cycle can report a map that is behind without writing it.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'lineups_lane'))
import ss_name_guard as guard  # noqa: E402

PROPOSAL = '/tmp/ss_alias_grow.json'
ALIASES = os.path.join(ROOT, 'data', 'ss_aliases.json')


def _entity(entry):
    c = entry.get('candidates') or []
    picked = next((cand for cand in c if cand.get('id') == entry.get('id')), {})
    e = {'id': picked.get('id'), 'name': picked.get('name')}
    if picked.get('ar'):
        e['fieldTranslations'] = {'nameTranslation': {'ar': picked['ar']}}
    if picked.get('sport'):
        e['sport'] = {'name': picked['sport']}
    if picked.get('gender'):
        e['gender'] = picked['gender']
    return e


def apply_proposal(aliases, proposal):
    """(added, already, refused) for one proposal against one map. Nothing is mutated here."""
    added, already, refused = [], [], []
    for entry in (proposal or {}).get('applied') or []:
        name, new_id = entry.get('name_ar'), entry.get('id')
        if not name or not new_id:
            refused.append((entry, 'no name or no id in the entry'))
            continue
        have = aliases.get(name)
        if have:
            if list(have) == [new_id]:
                already.append(entry)
            else:
                refused.append((entry, 'the map already has %s -> %s' % (name, have)))
            continue
        level, why = guard.level_verdict(name, _entity(entry))
        if level:
            refused.append((entry, why))
            continue
        added.append(entry)
    return added, already, refused


def main(argv):
    def opt(flag, default):
        return argv[argv.index(flag) + 1] if flag in argv else default

    proposal_path = opt('--proposal', PROPOSAL)
    alias_path = opt('--aliases', ALIASES)
    check = '--check' in argv
    if not os.path.exists(proposal_path):
        print('no proposal at %s: run scripts/lineups_lane/ss_alias_grow.py first' % proposal_path)
        return 2
    proposal = json.load(open(proposal_path, encoding='utf-8'))
    aliases = json.load(open(alias_path, encoding='utf-8'))
    added, already, refused = apply_proposal(aliases, proposal)

    for entry in added:
        print('add  %-20s -> %s  (%s)' % (entry['name_ar'], entry['id'],
                                          (entry.get('witness') or {}).get('page_club')))
    for entry in already:
        print('have %-20s -> %s' % (entry['name_ar'], entry['id']))
    for entry, why in refused:
        print('REFUSE %-18s %s' % (entry.get('name_ar'), why))

    if check:
        print('\n%d to add, %d already there, %d refused%s'
              % (len(added), len(already), len(refused), ' - the map is behind' if added else ''))
        return 1 if added else 0
    if added:
        for entry in added:
            aliases[entry['name_ar']] = [entry['id']]
        with open(alias_path, 'w', encoding='utf-8') as fh:
            json.dump(dict(sorted(aliases.items())), fh, ensure_ascii=False, indent=1)
            fh.write('\n')
    print('\n%d added, %d already there, %d refused; map now has %d entries'
          % (len(added), len(already), len(refused), len(aliases)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

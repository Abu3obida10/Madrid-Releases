#!/usr/bin/env python3
"""The names in team_blocks/ that the map does not hold: the worklist the map is measured against.

Measured 2026-12-11 over the 410 blocks (16,004 names carrying a Latin and an Arabic form): 5,605 came from the
map, 10,399 were stamped `generated`, and the folded map held a record for 18 of those. A stratified sample of the
remaining 10,381 (n=150, seed 20261211) says the population is two different things:

  * players from an Arab country - 34 of the sample, of which 15 were wrong as Arabic (44%) and 9 readable (26%).
    `عبد الرحمن` written `أبديل راهمان`, `محمد عز` written `محمد إيز`. The generator writes the Latin spelling
    letter by letter, so these are not unrecorded names, they are wrong ones.
  * everyone else - 116 of the sample, 90 readable and 2 wrong. `تاكاشي أوسامي`, `تشاناثيب سونغكراسين`. Those are
    unrecorded, and a transliteration is the honest answer for them.

This file is the first group only: 1,618 name nodes, 1,313 distinct Latin names, whose player country is an Arab
country. The other 8,763 are not a worklist worth building - a list that size buries the 1,618 that matter.

Nothing here writes a name. It lists what the map would have to learn, with the club each name was seen at, because
the map's own rule accepts a search only when it can be tied to the club the row names.

Usage: build_player_names_worklist.py [--write]
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'data', 'player_names_worklist.json')

# Countries whose player names are Arabic names, so a Latin spelling of one is a spelling of an Arabic word and the
# generator has to guess at letters Arabic distinguishes. The list is the 22 members of the Arab League plus the
# spellings the feed uses for them; a player from anywhere else keeps a transliteration that reads as his name.
ARAB_COUNTRIES = {
    'Egypt', 'Saudi Arabia', 'Algeria', 'Morocco', 'Tunisia', 'Libya', 'Sudan', 'Jordan', 'Iraq', 'Syria',
    'Lebanon', 'Palestine', 'Kuwait', 'Qatar', 'Bahrain', 'Oman', 'Yemen', 'United Arab Emirates', 'Mauritania',
    'Somalia', 'Djibouti', 'Comoros',
    'EGY', 'KSA', 'ALG', 'MAR', 'TUN', 'LBA', 'SUD', 'JOR', 'IRQ', 'SYR', 'LBN', 'PLE', 'KUW', 'QAT', 'BHR',
    'OMA', 'YEM', 'UAE', 'MTN', 'SOM', 'DJI', 'COM',
}


def nodes(doc):
    out = []

    def walk(node, path):
        if isinstance(node, dict):
            if 'name_latin' in node and ('name_ar' in node or 'name_ar_source' in node):
                out.append((path, node))
            for k, v in node.items():
                walk(v, path + '/' + k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, '%s[%d]' % (path, i))

    walk(doc, '')
    return out


def club_ar_by_team_id(centre):
    """team id -> the Arabic name the centre prints for it. The tie a name search has to pass."""
    out = {}
    for m in (centre or {}).get('matches') or []:
        for side in ('home', 'away'):
            tid, ar = m.get(side + '_team_id'), m.get(side + '_ar')
            if tid is not None and ar:
                out.setdefault(str(tid), ar)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    sys.path.insert(0, HERE)
    import player_name_guard as G

    names = G.load(os.path.join(root, 'player_names_ar.json'))
    try:
        with open(os.path.join(root, 'match_center.json'), encoding='utf-8') as fh:
            clubs = club_ar_by_team_id(json.load(fh))
    except (OSError, ValueError):
        clubs = {}

    rows = {}
    total = 0
    for path in sorted(glob.glob(os.path.join(root, 'team_blocks', '*.json'))):
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        tid = str(doc.get('team_id') or os.path.basename(path)[:-5])
        for where, node in nodes(doc):
            latin = (node.get('name_latin') or '').strip()
            if not latin:
                continue
            total += 1
            if node.get('name_ar_source') != 'generated':
                continue
            ok, how = names.owns(latin)
            if ok:
                continue  # the map holds it: a rebuild moves it, this list does not
            country = node.get('country') or doc.get('country')
            if country not in ARAB_COUNTRIES:
                continue
            r = rows.setdefault(latin, {'name_latin': latin, 'arabic_generated': node.get('name_ar'),
                                        'country': country, 'teams': [], 'team_ids': [], 'club_ar': [],
                                        'files': [], 'nodes': 0})
            r['nodes'] += 1
            if doc.get('name_latin') not in r['teams']:
                r['teams'].append(doc.get('name_latin'))
            if tid not in r['team_ids']:
                r['team_ids'].append(tid)
            if clubs.get(tid) and clubs[tid] not in r['club_ar']:
                r['club_ar'].append(clubs[tid])
            f = os.path.basename(path)
            if f not in r['files']:
                r['files'].append(f)

    out = {
        'schema': 'player-names-worklist/1',
        'block': 'player_names_worklist',
        'built_from': 'team_blocks/*.json + player_names_ar.json',
        'rule': ('Names in team_blocks/ stamped `generated` that the map does not hold, whose player country is an '
                 'Arab country. Those are the ones the generated Arabic gets wrong (44% of the sampled Arab names '
                 'were wrong as Arabic against 2% of the others), and the ones a 365scores lookup can resolve. '
                 'Nothing in this list is a name: it is the map worklist, and a name with no decision in the map is '
                 'never invented in a block.'),
        'counts': {'blocks_scanned': len(glob.glob(os.path.join(root, 'team_blocks', '*.json'))),
                   'name_nodes_in_blocks': total,
                   'names_here': len(rows),
                   'nodes_here': sum(r['nodes'] for r in rows.values()),
                   'with_a_club_arabic_name': sum(1 for r in rows.values() if r['club_ar'])},
        'rows': [rows[k] for k in sorted(rows)],
    }
    print('blocks %(blocks_scanned)d | name nodes %(name_nodes_in_blocks)d | names here %(names_here)d '
          '(%(nodes_here)d nodes) | with a club Arabic name %(with_a_club_arabic_name)d' % out['counts'])
    if not a.write:
        print('report only (pass --write to write %s)' % os.path.relpath(OUT, ROOT))
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('written', os.path.relpath(OUT, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main())

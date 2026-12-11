#!/usr/bin/env python3
"""What the blocks hold per player name: how often it appears, whether the map has Arabic, whether it has a photo.

Measured 2026-12-12 over the 410 team blocks (16,004 name nodes). The population that matters is the one the map
does not hold: a name the map holds is a name a rebuild moves into the block, and a name it does not hold is either
`generated` Arabic or none at all. That population is what this file counts, and the two lists it writes are the
names that appear on the most rows, because those are the ones a reader sees every day.

Nothing here writes a name. `data/player_names_coverage.json` is a report: counts, the top 100 names with no Arabic,
and the top 100 with no photo, each with its row count, its countries and the clubs it was seen at.

Usage: report_player_names_coverage.py [--write] [--top 100]
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'data', 'player_names_coverage.json')


AR = re.compile(r'[\u0600-\u06FF]')


def nodes(doc):
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if 'name_latin' in node and ('name_ar' in node or 'name_ar_source' in node):
                yield node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--top', type=int, default=100)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    sys.path.insert(0, HERE)
    import player_names_rule as G

    names = G.load(os.path.join(root, 'player_names_ar.json'))
    per = {}
    nodes_total = 0
    for path in sorted(glob.glob(os.path.join(root, 'team_blocks', '*.json'))):
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        club = doc.get('name_latin')
        for node in nodes(doc):
            latin = (node.get('name_latin') or '').strip()
            if not latin:
                continue
            nodes_total += 1
            r = per.setdefault(latin, {'name_latin': latin, 'rows': 0, 'blocks': set(), 'clubs': set(),
                                       'countries': set(), 'photo': 0, 'generated': 0,
                                       'arabic_in_block': 0, 'player_ids': set()})
            r['rows'] += 1
            if club:
                r['blocks'].add(club)
                r['clubs'].add(club)
            if node.get('country'):
                r['countries'].add(node['country'])
            if node.get('photo'):
                r['photo'] += 1
            if node.get('player_id'):
                r['player_ids'].add(str(node['player_id']))
            if node.get('name_ar_source') == 'generated':
                r['generated'] += 1
            if AR.search(node.get('name_ar') or ''):
                r['arabic_in_block'] += 1

    # the two decisions the map makes about a name: it holds an Arabic spelling, or it does not
    in_map, not_in_map = {}, {}
    for latin, r in per.items():
        ok, how = names.owns(latin)
        r['in_map'] = bool(ok)
        r['map_how'] = how
        (in_map if ok else not_in_map)[latin] = r

    # the population the parent asked about: names the blocks stamp `generated` that the map does not hold
    generated = {k: v for k, v in per.items() if v['generated'] and not v['in_map']}
    generated_rows = sum(v['rows'] for v in generated.values())
    with_photo = {k: v for k, v in generated.items() if v['photo']}
    no_arabic = {k: v for k, v in not_in_map.items()}
    no_photo = {k: v for k, v in per.items() if not v['photo']}

    def row(v, extra=None):
        d = {'name_latin': v['name_latin'], 'rows': v['rows'], 'blocks': len(v['blocks']),
             'countries': sorted(v['countries']), 'clubs': sorted(v['clubs'])[:6],
             'player_ids': sorted(v['player_ids'])[:3], 'in_map': v['in_map'],
             'arabic_in_block': v['arabic_in_block'], 'photo': v['photo']}
        if extra:
            d.update(extra)
        return d

    def rank(d):
        return sorted(d.values(), key=lambda v: (-v['rows'], v['name_latin']))

    top_no_arabic = [row(v) for v in rank(no_arabic)[:a.top]]
    top_no_photo = [row(v) for v in rank(no_photo)[:a.top]]

    out = {
        'schema': 'player-names-coverage/1',
        'block': 'player_names_coverage',
        'built_from': 'team_blocks/*.json + player_names_ar.json',
        'at': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()),
        'counts': {
            'blocks': len(glob.glob(os.path.join(root, 'team_blocks', '*.json'))),
            'name_nodes': nodes_total,
            'distinct_names': len(per),
            'names_the_map_holds': len(in_map),
            'names_the_map_does_not_hold': len(not_in_map),
            'generated_names_not_in_the_map': len(generated),
            'generated_rows_not_in_the_map': generated_rows,
            'of_those_with_a_photo': len(with_photo),
            'of_those_without_a_photo': len(generated) - len(with_photo),
            'all_names_without_a_photo': len(no_photo),
            'all_rows_without_a_photo': sum(v['rows'] for v in no_photo.values()),
            'names_whose_block_prints_arabic_but_the_map_does_not_hold': len(
                [1 for v in not_in_map.values() if v['arabic_in_block']]),
        },
        'note': ('Key is the Latin player name as the block prints it. `in_map` says whether player_names_ar.json '
                 'holds a decision for it (an exact name, a folded name, or a same-given-name record); a name the map '
                 'does not hold is never given an Arabic spelling by this report, it is only counted and listed. '
                 '`rows` is how many player rows in team_blocks carry the name.'),
        'top_without_arabic': top_no_arabic,
        'top_without_photo': top_no_photo,
    }
    c = out['counts']
    print('blocks %(blocks)d | name nodes %(name_nodes)d | distinct %(distinct_names)d' % c)
    print('map holds %(names_the_map_holds)d | does not hold %(names_the_map_does_not_hold)d' % c)
    print('generated & not in map: %(generated_names_not_in_the_map)d names / %(generated_rows_not_in_the_map)d rows '
          '| with a photo %(of_those_with_a_photo)d' % c)
    print('names with no photo at all: %(all_names_without_a_photo)d names / %(all_rows_without_a_photo)d rows' % c)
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

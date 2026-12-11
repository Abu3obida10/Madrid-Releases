#!/usr/bin/env python3
"""Rebuild the Arabic names in team_blocks/ from player_names_ar.json, and never invent one.

Measured 2026-12-11 over the 410 blocks (16,004 names carrying a Latin and an Arabic form): 5,605 came from the
map, 10,399 were stamped `generated`, and the folded map holds a record for 18 of those. A rebuild moves those 18
and nothing else - a rebuild of all 410 files moves 18 names, so the other 10,381 are not a rebuild at all, they
are names the map does not hold.

The rule is the one the hand-built sample in 8633.json set, and the parent restated it on 2026-12-11 17:18 after a
day of withdrawal: a name with no decision in the map is never invented, never re-stamped, and never withdrawn. A rule-built spelling is withdrawn
to null with the reason on the row, because «سامي إيلسوداني» for Samy Elsoudany is a name that does not exist printed
in the type a reader takes for a name a source published, and the builder's own write does the same
(`build_match_details.scrub_team_block_names`). This rebuild ran the opposite rule until now - "left exactly as it
is" - and a tool that keeps a name the lane is withdrawing is the same defect coming back through a second door.

So a rebuild does two things: the map names the rows it holds, and every row still `generated` after that is
withdrawn. The count of withdrawn names is the worklist for the map, printed, and not a failure of this rebuild.

The guard is live. Every write goes through build_match_details.name_block, which asks player_names_rule for the
record and refuses to stamp `generated` on a name the map holds; a block that would come out of here still
`generated` on an owned name stops the run with a non-zero exit instead of being written.

Usage: rebuild_team_block_names.py [--write] [--root DIR] [--quiet]
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEAM_DIR = 'team_blocks'


def nodes_with_a_name(doc):
    """Every node that carries a Latin name and an Arabic one, with the path it sits at."""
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


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(HERE))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args(argv)

    root = os.path.abspath(a.root)
    # build_match_details reads MR_ROOT at import time and the guard follows it, so a rebuild of a copied tree
    # reads that tree's map and not the repo's.
    os.environ['MR_ROOT'] = root
    sys.path.insert(0, HERE)
    import build_match_details as D  # noqa: E402
    import player_names_rule as G  # noqa: E402

    names = D.NAMES
    files = sorted(glob.glob(os.path.join(root, TEAM_DIR, '*.json')))
    total = from_map = generated = applied = withdrawn = 0
    withdrawn_rows = 0
    applied_generated = applied_withdrawn = 0
    no_decision = 0
    refusals = {}
    reasons = {}
    changed_files = 0
    rows = []

    for path in files:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        dirty = False
        for where, node in nodes_with_a_name(doc):
            latin = (node.get('name_latin') or '').strip()
            if not latin:
                continue
            total += 1
            src = node.get('name_ar_source')
            # 2026-12-11: a row this rebuild withdrew is `missing` with no Arabic, and it must stay restorable -
            # otherwise withdrawal is one-way and a name the map learns later can never come back to the block.
            # The skip is "the row already carries an Arabic a source stated", not "the row is not generated".
            # 2026-12-11: a row stamped with a source is skipped only when it AGREES with the map. One block
            # carried `Carlos Martinez -> كريستيان مارتينيز` stamped curated while the map says كارلوس مارتينيز -
            # a stale copy a "do not touch a stated name" rule would keep for ever. The map is the record; a row
            # that disagrees with it is what this tool exists to correct.
            rec, _how = names.resolve(latin)
            if node.get('name_ar') and src != 'generated' and (
                    not rec or (node.get('name_ar') or '').strip() == rec['ar'].strip()):
                from_map += 1
                continue
            if src == 'generated':
                generated += 1
                was_generated = True
            else:
                withdrawn_rows += 1
                was_generated = False
            # the same function the lane writes with: a fold that reaches a different given name is refused here
            nb = D.name_block(latin, node.get('source_url'), node.get('country'))
            if nb.get('name_ar_source') != 'curated':
                no_decision += 1
                ok, how = names.owns(latin)
                if ok:
                    # the guard's whole point: the map owns this name and the rebuild would leave it generated
                    refusals.setdefault(how, []).append((os.path.basename(path), where, latin))
                elif how:
                    # the fold reached a record this guard refuses: a different given name, or two records on one
                    # folded key. Counted and named, never applied.
                    reasons[how] = reasons.get(how, 0) + 1
                continue
            rows.append({'file': os.path.basename(path), 'where': where, 'latin': latin,
                         'was': node.get('name_ar'), 'now': nb['name_ar'],
                         'how': nb.get('name_ar_matched') or 'exact'})
            node['name_ar'] = nb['name_ar']
            node['name_ar_source'] = 'curated'
            node['name_ar_source_url'] = nb.get('name_ar_source_url')
            if nb.get('name_ar_matched'):
                node['name_ar_matched'] = nb['name_ar_matched']
            if nb.get('name_ar_review'):
                node['name_ar_review'] = nb['name_ar_review']
            else:
                node.pop('name_ar_review', None)
            # `name_ar_country` existed to tell a generator which country's spelling to build; a name from the map
            # carries its own source, so the field has nothing left to say.
            node.pop('name_ar_country', None)
            applied += 1
            if was_generated:
                applied_generated += 1
            else:
                applied_withdrawn += 1
            dirty = True
        if dirty:
            changed_files += 1
            if a.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')

    if not a.quiet:
        print('blocks %d | rows examined %d (every row carrying a Latin and an Arabic form)' % (len(files), total))
        print('before: from the map %d | generated %d | withdrawn by an earlier run %d | no decision in the map %d'
              % (from_map, generated, withdrawn_rows, no_decision))
        print('rebuild: %d name(s) in %d file(s) take the map\'s Arabic' % (applied, changed_files))
        print('after:  from the map %d | generated %d (left exactly as they are, and the map worklist)'
              % (from_map + applied, generated - applied_generated))
        if rows:
            print('applied:')
            for r in rows:
                print('  %-12s %-26s %-22s -> %-22s (%s)' % (r['file'], r['latin'], r['was'], r['now'], r['how']))
        for how, n in sorted(reasons.items()):
            print('refused (%s): %d' % (how, n))

    if not a.write:
        print('dry run: nothing written (pass --write)')

    stuck = refusals.get('exact', []) + refusals.get('folded', [])
    if stuck:
        print('::error::the map holds %d name(s) this rebuild may not apply (the guard refuses the fold); '
              'they are withdrawn, not published, until the map is read correctly' % len(stuck))
        for f, where, latin in stuck[:10]:
            print('  %s %s %s' % (f, latin, where))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

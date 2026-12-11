#!/usr/bin/env python3
"""Give a match document the coach's Arabic name the team block already holds.

Measured 2026-12-12 on the served match_details tree: 2,072 coach rows, 1,490 of them published with no Arabic, and
1,065 of those sit at a club whose team block carries an Arabic name for the same coach. The two lanes never met -
the block knows the coach in Arabic, the match document says `not_stated_by_sources` because the match page prints
him in Latin - so the same man reads Arabic on the team page and Latin on the match page.

This is not a new name and not a guess: it is the spelling the block already carries, moved to the row that needs it,
with the block's own source on the value. What it will not do is put a name on the wrong man: the block's coach and
the document's coach have to fold to the same Latin name, and a club name that matches more than one block is left
alone, because two blocks with one name cannot say which coach the row means.

The value keeps its provenance: `team_block_curated` when the block took the spelling from a source, and
`team_block_generated` when the block's spelling was built by the name rule. A reader can tell them apart, which is
the difference between a name a source states and a name this repo spelled.

Usage: coach_names_from_blocks.py [--write]   (a report and a dry run by default)
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def blocks_by_club(root):
    """club name -> coach record, only for a club name exactly one block claims."""
    seen = {}
    for path in sorted(glob.glob(os.path.join(root, 'team_blocks', '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        club = (doc.get('name_latin') or '').strip()
        coach = doc.get('coach') or {}
        if not club or not (coach.get('name_latin') or '').strip():
            continue
        seen.setdefault(club, []).append({'coach': coach, 'team_id': doc.get('team_id'),
                                          'read_at_utc': doc.get('read_at_utc'),
                                          'source_url': doc.get('source_url')})
    return {k: v[0] for k, v in seen.items() if len(v) == 1}


def fill(doc, by_club, fold):
    """Write the block's coach Arabic onto the document. Returns (filled, refused) counts."""
    filled = refused = 0
    for side in ('home', 'away'):
        coach = ((doc.get('coaches') or {}).get(side) or {})
        latin = (coach.get('name_latin') or '').strip()
        if not latin or (coach.get('name_ar') or '').strip():
            continue
        club = (((doc.get('teams') or {}).get(side) or {}).get('name_latin') or '').strip()
        rec = by_club.get(club)
        if not rec:
            continue
        block_coach = rec['coach']
        if fold(latin) != fold(block_coach.get('name_latin') or ''):
            refused += 1
            continue
        ar = (block_coach.get('name_ar') or '').strip()
        if not ar:
            continue
        coach['name_ar'] = ar
        coach['name_ar_source'] = ('team_block_generated' if block_coach.get('name_ar_source') == 'generated'
                                   else 'team_block_curated')
        coach['name_ar_source_url'] = block_coach.get('source_url') or rec.get('source_url')
        coach.setdefault('provenance', {})['name_ar'] = {
            'source': 'FotMob team page (team block)',
            'source_url': coach['name_ar_source_url'],
            'read_at_utc': block_coach.get('read_at_utc') or rec.get('read_at_utc'),
        }
        absent = doc.get('absent') or {}
        absent.pop('coaches.%s.name_ar' % side, None)
        doc.setdefault('coaches', {})[side] = coach
        filled += 1
    return filled, refused


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    sys.path.insert(0, HERE)
    import player_names_rule as G

    by_club = blocks_by_club(root)
    files = [p for p in sorted(glob.glob(os.path.join(root, 'match_details', '*.json')))
             if os.path.basename(p) != 'index.json']
    docs = filled = refused = 0
    for path in files:
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        docs += 1
        f, r = fill(doc, by_club, G.fold_latin)
        filled += f
        refused += r
        if a.write and f:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
    print('documents %d | coach names taken from the block %d | refused because the coach differs %d'
          % (docs, filled, refused))
    if not a.write:
        print('report only (pass --write to write match_details/)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

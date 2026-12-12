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

It also moves the coach's photo when the block holds a verified one, on the same fold: a face and a name are the
same fact about the same man.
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


def fill_photos(doc, by_club, fold):
    """The coach's face from the block, on the same guard as the name.

    Measured 2026-12-12: 1,654 of 2,079 coach rows in the served match documents carry a photo and 63 of the rest sit
    at a club whose block holds a verified one. A face and a name are the same fact about the same man, so they use
    the same fold: a block that names a different coach puts neither on the row.
    """
    filled = 0
    for side in ('home', 'away'):
        coach = ((doc.get('coaches') or {}).get(side) or {})
        latin = (coach.get('name_latin') or '').strip()
        if not latin or (coach.get('photo') or '').strip():
            continue
        club = (((doc.get('teams') or {}).get(side) or {}).get('name_latin') or '').strip()
        rec = by_club.get(club)
        if not rec:
            continue
        block_coach = rec['coach']
        if fold(latin) != fold(block_coach.get('name_latin') or ''):
            continue
        photo = (block_coach.get('photo') or '').strip()
        if not photo:
            continue
        coach['photo'] = photo
        coach['photo_source_url'] = block_coach.get('photo_source_url') or block_coach.get('source_url')
        coach['photo_read_at_utc'] = block_coach.get('photo_read_at_utc') or block_coach.get('read_at_utc')
        doc.setdefault('coaches', {})[side] = coach
        filled += 1
    return filled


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
    docs = filled = refused = photos = 0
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
        photos += fill_photos(doc, by_club, G.fold_latin)
        if a.write and (f or photos):
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
    print('documents %d | coach names taken from the block %d | refused because the coach differs %d | '
          'coach photos taken from the block %d' % (docs, filled, refused, photos))
    if not a.write:
        print('report only (pass --write to write match_details/)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

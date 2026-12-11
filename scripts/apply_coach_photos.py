#!/usr/bin/env python3
"""Put the coach photo the FotMob team page gives onto the team block's coach node.

Measured 2026-12-12: 377 of the 410 team blocks carry a coach with a Latin name and an Arabic name and no photo,
while `data/coach_photos.json` holds 298 verified photos (`photo_ok` is true only when the image answered 200 with
an image content type). The photo lane and the block lane were never joined: the block is what the served documents
read, so a coach with a photo in one file and none in the other renders as a name with an empty tile.

Nothing is guessed. A photo is written only when the block's coach name and the photo record's name are the same
person under the same fold the name map uses, so a page that changed coach since the read cannot put one man's face
on another man's row. A team with no verified photo keeps none, and the block says why in `coach_photo_absent`.

Usage: apply_coach_photos.py [--write]
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PHOTOS = os.path.join('data', 'coach_photos.json')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    sys.path.insert(0, HERE)
    import player_names_rule as G

    with open(os.path.join(root, PHOTOS), encoding='utf-8') as fh:
        photos = (json.load(fh).get('teams') or {})

    total = have = added = no_photo = mismatch = 0
    for path in sorted(glob.glob(os.path.join(root, 'team_blocks', '*.json'))):
        tid = os.path.basename(path)[:-5]
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        coach = doc.get('coach')
        if not isinstance(coach, dict) or not (coach.get('name_latin') or '').strip():
            continue
        total += 1
        if coach.get('photo'):
            have += 1
            continue
        rec = photos.get(str(doc.get('team_id') or tid)) or {}
        if not rec.get('photo') or not rec.get('photo_ok'):
            no_photo += 1
            coach['coach_photo_absent'] = (rec.get('error') or
                                           ('the image for this coach did not answer as an image' if rec.get('photo')
                                            else 'the team page named no coach for this team'))
            if a.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')
            continue
        if G.fold_latin(coach['name_latin']) != G.fold_latin(rec.get('name_latin') or ''):
            mismatch += 1
            coach['coach_photo_absent'] = ('the team page names a different coach now: %r' % (rec.get('name_latin'),))
            if a.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')
            continue
        coach['photo'] = rec['photo']
        coach['photo_source_url'] = rec.get('source_url')
        coach['photo_read_at_utc'] = rec.get('read_at_utc')
        coach.pop('coach_photo_absent', None)
        added += 1
        if a.write:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')

    print('coach nodes %d | already had a photo %d | given a verified photo %d | no verified photo %d | '
          'name differs %d' % (total, have, added, no_photo, mismatch))
    if not a.write:
        print('report only (pass --write to write team_blocks/)')
    return 0


if __name__ == '__main__':
    sys.exit(main())

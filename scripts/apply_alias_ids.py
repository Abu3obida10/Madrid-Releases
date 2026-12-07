#!/usr/bin/env python3
"""Apply the alias patch: a club gets its source id, and the crests that come with it.

Owner 2026-12-06 04:09Z. The patch names, for each club, the exact cid it replaces and how the id was verified
(competition + a published match row, or a unique latin name). This script does nothing else:

  - a canon side that normalizes to the patch's `from_cid` becomes `to_cid`, in match_channels and in match_center
  - match_center also gets `home_team_id` / `away_team_id` set to the id, because the app binds a crest to an id
  - a crest the patch carries is checked live (200 + image/*) and added to crests_by_id.json with its source
  - a club the patch leaves without an id is left on its `n:` cid and counted, never guessed

Owner 2026-12-07 07:18Z: the patch file moved into the repo's own working tree and the paths are arguments now,
because the second patch (team_ids.page_bound, 22 fixtures / 33 sides) is applied here rather than on the machine
that wrote the first one. A side whose published canon is not the `from_cid` the patch names is a skip, not a
silent no-op: the run lists it and, if more than three sides skip, stops without writing, because three skips in
33 is drift and thirty-three is a bad patch or a changed file.

usage: apply_alias_ids.py [--root DIR] [--patch FILE] [--write]
"""
import datetime
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, '/downloads')
import team_identity as T  # noqa: E402

ROOT = os.path.dirname(HERE)
PATCH = '/downloads/team_alias_patch-b916f1b6.json'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36'
NOW = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
MAX_SKIPS = 3


def cid_key(cid):
    """Compare a cid by its name part, normalized: the patch writes n:ايرزوروم سبور, a row may hold n:ايرزورومسبور."""
    return T.norm(cid.split(':', 1)[1]) if ':' in cid else T.norm(cid)


def apply_to_rows(rows, fix, centre):
    """(hits, already): a row already carrying `to_cid` is done, not skipped - that is what makes a re-run a no-op."""
    hit, already = 0, 0
    want = cid_key(fix['from_cid'])
    to = fix['to_cid']
    for m in rows:
        c = (m.get('canon') or '').split('|')
        if len(c) != 3:
            continue
        side_idx = 1 if fix['side'] == 'home' else 2
        if cid_key(c[side_idx]) == cid_key(to):
            already += 1
            continue
        if cid_key(c[side_idx]) != want:
            continue
        c[side_idx] = to
        m['canon'] = '|'.join(c)
        m['alias_patch'] = 'canon %s -> %s (%s)' % (fix['from_cid'], to, fix.get('verified_by') or 'patch')
        if centre:
            m['home_team_id' if fix['side'] == 'home' else 'away_team_id'] = int(to.split(':')[1])
            m['home_team_id_source' if fix['side'] == 'home' else 'away_team_id_source'] = 'alias patch ' + to
            m.pop('home_team_id_refused' if fix['side'] == 'home' else 'away_team_id_refused', None)
        hit += 1
    return hit, already


def main(argv):
    root = ROOT
    patch_path = PATCH
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    if '--patch' in argv:
        patch_path = argv[argv.index('--patch') + 1]
    write = '--write' in argv
    ch_path = os.path.join(root, 'match_channels.json')
    ct_path = os.path.join(root, 'match_center.json')
    cr_path = os.path.join(root, 'crests_by_id.json')
    patch = json.load(open(patch_path, encoding='utf-8'))
    ch = json.load(open(ch_path, encoding='utf-8'))
    ct = json.load(open(ct_path, encoding='utf-8'))
    crests = json.load(open(cr_path, encoding='utf-8')) if os.path.exists(cr_path) else {'teams': []}
    fixes = patch.get('match_center_canon_fixes') or []
    total, done, skips, crest_added = 0, 0, [], 0
    for fix in fixes:
        a, a_done = apply_to_rows(ch['matches'], fix, False)
        b, b_done = apply_to_rows(ct['matches'], fix, True)
        total += a + b
        done += (1 if (a_done or b_done) and not (a or b) else 0)
        if not (a or b) and not (a_done or b_done):
            skips.append(fix)
        print('  %-24s %-4s %-24s -> %-12s channels %d, centre %d%s'
              % (fix['match_key'][:24], fix['side'], fix['from_cid'], fix['to_cid'], a, b,
                 '' if (a or b) else ('   already applied' if (a_done or b_done) else
                                      '   SKIP: the published canon is not this from_cid')))
        url = fix.get('crest')
        if not url:
            continue
        code = subprocess.run(['curl', '-sS', '-o', '/dev/null', '-w', '%{http_code} %{content_type}',
                               '-A', UA, '--max-time', '20', url], capture_output=True, text=True).stdout.strip()
        if not (code.startswith('200') and 'image' in code):
            print('     crest not live: %s (%s)' % (url, code))
            continue
        tid = int(fix['to_cid'].split(':')[1])
        crests['teams'] = [t for t in crests.get('teams') or [] if int(t['ys_team_id']) != tid]
        crests['teams'].append({
            'ys_team_id': tid, 'name_ar': fix['from_cid'].split(':', 1)[1], 'crest': url,
            'crest_source': 'imgs.ysscores.com', 'crest_source_host': 'imgs.ysscores.com',
            'crest_source_page': 'alias patch %s' % patch.get('generated_at'),
            'read_at': NOW, 'why': 'carried by the alias patch, verified %s; checked live %s' % (fix.get('verified_by'), code),
        })
        crest_added += 1
        print('     crest added for %s (%s)' % (fix['to_cid'], code))
    print('alias patch %s: %d side(s) rekeyed | %d already applied | %d skipped | %d crest(s) added'
          % (patch.get('patch'), total, done, len(skips), crest_added))
    if len(skips) > MAX_SKIPS:
        print('ABORT: %d sides skipped, more than %d: a bad patch or a changed file, not drift. Nothing written.'
              % (len(skips), MAX_SKIPS))
        for fix in skips:
            print('  skipped %s %s (%s)' % (fix['match_key'], fix['side'], fix['from_cid']))
        return 2
    if not write:
        print('dry run: re-run with --write')
        return 0
    crests['count'] = len(crests.get('teams') or [])
    crests['checked_at'] = NOW
    json.dump(ch, open(ch_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(ct, open(ct_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if crest_added:
        json.dump(crests, open(cr_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('written: match_channels.json, match_center.json%s' % (', crests_by_id.json' if crest_added else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

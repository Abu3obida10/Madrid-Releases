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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# 2026-12-10 (owner): the hardcoded '/downloads' is gone. It was this lane's old working directory, and importing
# this module from a test put that path at sys.path[0] for the whole process - after which `import tests.<module>`
# resolved to whatever copy of tests/ sat in /downloads, so the gate's own collector measured a stale tree. A
# library module does not get to decide where the process imports from; the caller does.
import team_identity as T  # noqa: E402

ROOT = os.path.dirname(HERE)
PATCH = '/downloads/team_alias_patch-b916f1b6.json'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36'
NOW = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
MAX_SKIPS = 3


def cid_key(cid):
    """Compare a cid by its name part, normalized: the patch writes n:ايرزوروم سبور, a row may hold n:ايرزورومسبور."""
    return T.norm(cid.split(':', 1)[1]) if ':' in cid else T.norm(cid)


def named_row(rows, key):
    """The row an entry names, by its own key only.

    Never through legacy_keys or rekeyed_from: on 2026-12-07 that fallback landed three entries on
    rows they were not written for, two of them today's cards, and nothing on a card looked wrong.
    """
    for m in rows:
        if m.get('match_key') == key:
            return m
    return None


def apply_to_rows(rows, fix, centre):
    """Apply one entry to the one row it names. Returns (applied, already, absent, refused, reason).

    absent: this file holds no row with the named key. Normal, because each entry is offered to both
    files and the row usually lives in one of them.
    refused: the named row is here but is not in the state the entry describes. Never normal, and it
    stops the write rather than moving something else to make it fit.
    """
    m = named_row(rows, fix['match_key'])
    if m is None:
        return 0, 0, 1, 0, ''
    side = 'home_team_id' if fix['side'] == 'home' else 'away_team_id'
    side_idx = 1 if fix['side'] == 'home' else 2
    c = (m.get('canon') or '').split('|')
    if len(c) != 3:
        return 0, 0, 0, 1, 'the row has no readable canon'
    if cid_key(c[side_idx]) == cid_key(fix['to_cid']):
        return 0, 1, 0, 0, ''
    if cid_key(c[side_idx]) != cid_key(fix['from_cid']):
        return 0, 0, 0, 1, ('the %s side reads %r and the entry expects %r'
                            % (fix['side'], c[side_idx], fix['from_cid']))
    others = []
    for x in rows:
        if x is m:
            continue
        cx = (x.get('canon') or '').split('|')
        if len(cx) == 3 and cid_key(cx[side_idx]) == cid_key(fix['from_cid']):
            others.append(x.get('match_key'))
    if others:
        return 0, 0, 0, 1, ('%d other row(s) read the same name on the %s side (%s); the entry names one row'
                            % (len(others), fix['side'], ', '.join(str(o) for o in others[:3])))
    c[side_idx] = fix['to_cid']
    m['canon'] = '|'.join(c)
    m['alias_patch'] = 'canon %s -> %s (%s)' % (fix['from_cid'], fix['to_cid'], fix.get('verified_by') or 'patch')
    if centre:
        m[side] = int(fix['to_cid'].split(':')[1])
        m[side + '_source'] = 'alias patch ' + fix['to_cid']
        m.pop(side + '_refused', None)
    return 1, 0, 0, 0, ''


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
    refused = []
    for fix in fixes:
        a, a_done, _a_absent, a_ref, a_why = apply_to_rows(ch['matches'], fix, False)
        b, b_done, _b_absent, b_ref, b_why = apply_to_rows(ct['matches'], fix, True)
        total += a + b
        if a_ref or b_ref:
            refused.append((fix, a_why or b_why))
        elif not (a or b):
            if a_done or b_done:
                done += 1
            else:
                skips.append(fix)
        print('  %-24s %-4s %-24s -> %-12s channels %d, centre %d%s'
              % (fix['match_key'][:24], fix['side'], fix['from_cid'], fix['to_cid'], a, b,
                 '' if (a or b) else ('   already applied' if (a_done or b_done) else
                                      '   SKIP: no row with that key in either file')))
        if a_ref or b_ref:
            print('     REFUSED: %s' % (a_why or b_why))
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
    print('alias patch %s: %d side(s) rekeyed | %d already applied | %d skipped | %d refused | %d crest(s) added'
          % (patch.get('patch'), total, done, len(skips), len(refused), crest_added))
    if refused:
        print('ABORT: %d entr(y/ies) name a row that is not in the state the entry describes. Nothing written.'
              % len(refused))
        for fix, why in refused:
            print('  refused %s %s: %s' % (fix['match_key'], fix['side'], why))
        return 3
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
    # 2026-12-07: a patched file kept the last full build's stamp, so a reader could not tell a fresh patch from a
    # stale file. The applier stamps the write, exactly as the builder does.
    # An applier changes a served body, so it must move that body's marker. Writing with a plain
    # json.dump left the marker standing and the stamp audit fails a commit that does that.
    import sys as _sys
    _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from feed_stamp import save_feed
    for _path, _doc in ((ch_path, ch), (ct_path, ct)):
        _changed, _marker = save_feed(_path, _doc, scope={'merged': False, 'by': 'apply_alias_ids'})
        print('marker %s -> %s (changed %s)' % (os.path.basename(_path), _marker, _changed))
    if crest_added:
        json.dump(crests, open(cr_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('written: match_channels.json, match_center.json%s' % (', crests_by_id.json' if crest_added else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

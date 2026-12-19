#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Build player_stats/team_crosswalk.json: ys/365 team id -> FotMob team id.

Order the parent set on 2026-12-07:
  1. fixture_pair first. A match_center row that carries both ids for the same side is a pair
     with no name matching at all - the fixture itself is the evidence.
  2. name matching only for what (1) leaves uncovered: exact string equality on
     team_blocks_index.name_latin, unique, never fuzzy, never transliterated.
  3. a pair that two different rows disagree about is dropped whole as conflicting_pair.
     A conflict is never settled by taking the first one.

Every pair carries `source` and `evidence` (the file and the key it came from) so the join can be
re-checked without trusting this script.
"""
import collections
import json
import os
import sys
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'player_stats', 'team_crosswalk.json')


def main():
    centre = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
    evidence = collections.defaultdict(list)
    for r in centre:
        for side in ('home', 'away'):
            ys = r.get('%s_team_id' % side)
            fm = r.get('%s_fotmob_id' % side)
            if ys in (None, '') or fm in (None, ''):
                continue
            evidence[(str(ys), str(fm))].append(r['match_key'])

    by_ys = collections.defaultdict(set)
    for (ys, fm) in evidence:
        by_ys[ys].add(fm)
    conflicting = {ys: sorted(fms) for ys, fms in by_ys.items() if len(fms) > 1}
    pairs = {}
    for (ys, fm), keys in evidence.items():
        if ys in conflicting:
            continue
        pairs[ys] = {
            'fotmob_team_id': fm,
            'source': 'fixture_pair',
            'evidence': {'file': 'match_center.json', 'keys': sorted(keys)},
        }

    # name pass: only clubs that (1) left uncovered and that carry a Latin name in the canon
    # table. Read-only use of team_canon.json - this lane does not write it.
    names = {}
    try:
        canon = json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))['teams']
    except Exception:  # noqa: BLE001
        canon = []
    block_index = json.load(open(os.path.join(ROOT, 'team_blocks_index.json'), encoding='utf-8'))['teams']
    latin_to_blocks = collections.defaultdict(list)
    for fm_id, meta in block_index.items():
        if meta.get('name_latin'):
            latin_to_blocks[meta['name_latin']].append(fm_id)
    for t in canon:
        for cid in [t.get('cid') or '']:
            if not cid.startswith(('ys:', '365:', 'fm:')):
                continue
            ys = cid.split(':', 1)[1]
            if ys in pairs:
                continue
            for nm in t.get('names_latin') or []:
                hits = latin_to_blocks.get(nm) or []
                if len(hits) == 1:
                    pairs[ys] = {'fotmob_team_id': hits[0], 'source': 'name_exact',
                                 'evidence': {'file': 'team_canon.json+team_blocks_index.json',
                                              'key': '%s -> %s' % (cid, nm)}}
                    names[ys] = nm
                elif len(hits) > 1:
                    pairs[ys] = {'fotmob_team_id': None, 'source': 'name_ambiguous',
                                 'evidence': {'file': 'team_blocks_index.json', 'key': nm,
                                              'candidates': sorted(hits)}}

    # clubs that a 365sourced lineup sheet needs and that (1) and (2) left uncovered: ask 365 for
    # its own English name and match that exactly. Only these, not all 400-odd - one request each.
    needed = set()
    try:
        centre_by_key = {r['match_key']: r for r in centre}
        index = json.load(open(os.path.join(ROOT, 'lineups_index.json'), encoding='utf-8'))['matches']
        for key, entry in index.items():
            if not entry.get('file') or not os.path.exists(os.path.join(ROOT, entry['file'])):
                continue
            shard = json.load(open(os.path.join(ROOT, entry['file']), encoding='utf-8'))
            if shard.get('lineup_source') in ('enetpulse', 'optaSdapi'):
                continue
            for side in ('home', 'away'):
                tid = (shard.get(side) or {}).get('team_id')
                if tid is not None and not (pairs.get(str(tid)) or {}).get('fotmob_team_id'):
                    needed.add(str(tid))
    except Exception as e:  # noqa: BLE001
        print('needed-set failed:', repr(e))
        needed = set()
    for ys in sorted(needed):
        pairs.setdefault(ys, {'fotmob_team_id': None, 'source': 'uncovered'})
    if needed:
        pass_365_names(pairs, block_index, only=set(needed))

    out = {
        'schema': 'team-crosswalk/1',
        'updated_at': __import__('datetime').datetime.now(
            __import__('datetime').timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'note': ('ys/365 team id -> FotMob team id. fixture_pair comes from a match_center row that '
                 'carries both ids for one side; name_exact is an exact, unique match on '
                 'team_blocks_index.name_latin; name_ambiguous and conflicting_pair are recorded '
                 'failures and never resolved by picking one.'),
        'counts': {
            'pairs': len([p for p in pairs.values() if p.get('fotmob_team_id')]),
            'from_fixture_pair': len([p for p in pairs.values() if p['source'] == 'fixture_pair']),
            'from_name_exact': len([p for p in pairs.values() if p['source'] == 'name_exact']),
            'conflicting_pair': len(conflicting),
            'name_ambiguous': len([p for p in pairs.values() if p['source'] == 'name_ambiguous']),
            'from_name_exact_365': len([p for p in pairs.values() if p['source'] == 'name_exact_365']),
            'name_no_exact_match': len([p for p in pairs.values() if p['source'] == 'name_no_exact_match']),
            'name_unreadable': len([p for p in pairs.values() if p['source'] == 'name_unreadable']),
        },
        'conflicts': {ys: {'fotmob_team_ids': fms, 'keys': sorted({k for (y, f) in evidence if y == ys for k in evidence[(y, f)]})}
                      for ys, fms in conflicting.items()},
        'pairs': pairs,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(json.dumps(out['counts'], ensure_ascii=False))
    print('wrote', OUT)
    return 0




# ------------------------------------------------------------------ 365 English-name pass
UA365 = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36'
BASE365 = ('https://webws.365scores.com/web/competitors/?appTypeId=5&langId=1'
           '&timezoneName=Egypt&userCountryId=63&competitors=%s')


def name_365(team_id):
    """The English name 365 prints for a club. langId=1 is the English edition; 27 is Arabic."""
    import urllib.request
    url = BASE365 % team_id
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA365})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode('utf-8', 'replace'))
    for c in d.get('competitors') or []:
        if str(c.get('id')) == str(team_id):
            return c.get('name'), url
    return None, url


def pass_365_names(pairs, block_index, only=None):
    """Clubs with no pair yet: 365's own English name, exact and unique on the block's name_latin.

    No normalisation, no 'Club'/'FC' stripping, no transliteration, no Arabic involved at all.
    A name that does not match exactly stays unmatched with the reason and both names kept.
    """
    latin_to_blocks = collections.defaultdict(list)
    for fm_id, meta in block_index.items():
        if meta.get('name_latin'):
            latin_to_blocks[meta['name_latin']].append(fm_id)
    added = {}
    for ys, entry in list(pairs.items()):
        if only is not None and ys not in only:
            continue
        if entry.get('fotmob_team_id'):
            continue
        try:
            nm, url = name_365(ys)
        except Exception as e:  # noqa: BLE001
            pairs[ys] = {'fotmob_team_id': None, 'source': 'name_unreadable',
                         'evidence': {'file': '365scores competitors', 'key': ys, 'error': str(e)}}
            continue
        if not nm:
            pairs[ys] = {'fotmob_team_id': None, 'source': 'name_unreadable',
                         'evidence': {'file': '365scores competitors', 'key': ys, 'url': url}}
            continue
        hits = latin_to_blocks.get(nm) or []
        if len(hits) == 1:
            pairs[ys] = {'fotmob_team_id': hits[0], 'source': 'name_exact_365',
                         'evidence': {'file': '365scores competitors + team_blocks_index.json',
                                      'key': nm, 'url': url, 'block': 'team_blocks/%s.json' % hits[0]}}
            added[ys] = nm
        else:
            pairs[ys] = {'fotmob_team_id': None,
                         'source': 'name_ambiguous' if hits else 'name_no_exact_match',
                         'evidence': {'file': 'team_blocks_index.json', 'name_from_365': nm,
                                      'url': url, 'candidates': sorted(hits)}}
    return added


if __name__ == '__main__':
    sys.exit(main())

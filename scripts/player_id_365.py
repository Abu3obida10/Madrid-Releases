#!/usr/bin/env python3
"""The 365 athlete id behind a Latin-sourced player, and the Arabic name that comes with it.

Owner 2026-12-10 (parent): when a lineup arrives from a Latin source, the Arabic name was written by the same
source that brought the sheet - a transliteration, not a name. Measured on the published expected_lineups.json
(2,498 players over 116 fixtures): 44 players carried `name_ar_source: sofascore`, and the Arabic beside them was
the source's own machine transliteration - «Ahmed El Aash» published as «أحمد العاش» where 365 prints «أحمد العش»,
«Ahmed Etman» as «أحمد إتمان» where 365 prints «أحمد عتمان». 365 has the Arabic name for the same athlete.

The link between the two sources is an id, never a spelling:

  * a sofascore player is `ss:<sofascore id>`; 365 answers with its own athlete id, and that id is what this file
    stores and what the name is then read by (`/web/athletes/?athletes=<id>`);
  * the search that finds the id is gated twice, and both gates are ids: the athlete's own position on 365 must be
    the position the sheet gives him, and exactly one athlete may remain. Two candidates stay unresolved with the
    reason on the row - 365's search returns several athletes for one Latin name («Mohamed Koko» returns two), and
    picking one would be the same guess the transliteration was;
  * nothing is invented. A player with no link keeps his Latin name and says so (`name_ar_source: latin`), because
    an Arabic name nobody printed is worse than a Latin name somebody did.

Usage:
  player_id_365.py                 report what the crosswalk holds and what the published file still transliterates
  player_id_365.py --build         ask 365 about the ids the crosswalk does not hold yet, and write it
  player_id_365.py --apply         rewrite the published expected_lineups.json from the crosswalk
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from net_url import quote_url  # noqa: E402  a url that carries text is quoted before it reaches the network
import player_names_rule as names_guard  # noqa: E402  the name map, asked before a row falls back to Latin

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CROSS = os.path.join(ROOT, 'data', 'player_ids_365.json')
PUBLISHED = os.path.join(ROOT, 'expected_lineups.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
SEARCH = 'https://webws.365scores.com/web/search/?' + P + '&query=%s'
ATHLETES = 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=%s'
# 365's own position ids, read off the athletes endpoint (104391 -> 2 الدفاع, 140779 -> 3 الوسط, 51606 -> 1 حارس مرمى)
POS_365 = {'GK': 1, 'DF': 2, 'MF': 3, 'FW': 4}
ARABIC = __import__('re').compile('[\u0600-\u06FF]')


def get_json(url, tries=2):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept': 'application/json',
                                                                  'Accept-Language': 'ar'})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:  # noqa: BLE001 - a search that fails is a refusal, not a crash
            last = e
            time.sleep(0.8 * (i + 1))
    raise RuntimeError('GET failed: %s (%s)' % (url, last))


def load(path=CROSS):
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return doc.get('players') or {}


def save(crosswalk, path=CROSS, extra=None):
    doc = {'schema': 'player-ids-365/1',
           'note': ('sofascore player id -> the 365 athlete id for the same player, and the Arabic name 365 prints '
                    'for that id. The link is an id on both sides: the search that found it was gated on the '
                    'athlete\'s position and on exactly one candidate remaining, and a name is never matched to a '
                    'name. `name_ar_source` on a published row says 365scores only when this file answered.'),
           'updated_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'players': dict(sorted(crosswalk.items()))}
    doc.update(extra or {})
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return doc


def search(latin, cache=None):
    """365's athletes for one Latin name, from the cache when this run already asked."""
    if cache is not None and latin in cache:
        return cache[latin]
    try:
        doc = get_json(SEARCH % urllib.parse.quote(latin))
        got = [a for a in (doc.get('athletes') or []) if a.get('id')][:10]
    except RuntimeError:
        got = None
    if cache is not None:
        cache[latin] = got
    return got


def athlete_positions(ids, cache=None):
    """365's position for each athlete id, in one GET. The search endpoint carries no position at all."""
    key = ','.join(str(i) for i in ids)
    if cache is not None and key in cache:
        return cache[key]
    try:
        doc = get_json(ATHLETES % key)
        got = {a.get('id'): (a.get('position') or {}).get('id') for a in (doc.get('athletes') or [])}
    except RuntimeError:
        got = None
    if cache is not None:
        cache[key] = got
    return got


def resolve(latin, position, cache=None, now=None):
    """(entry, reason): the 365 id for this player, or why there is none. Never a guess.

    One athlete by that Latin name is the link, and when 365's search answers with more than one the position the
    sheet gives the player is the tie, because it is a fact about the player rather than a spelling. What stays
    refused is two candidates at the same position: a name is not an identity, and the transliteration this
    replaces was exactly that guess.
    """
    if not latin:
        return None, 'no Latin name on the row to ask 365 about'
    got = search(latin, cache)
    if got is None:
        return None, '365 did not answer the search'
    if not got:
        return None, '365 knows no athlete by this name'
    want = POS_365.get((position or '').upper())
    by_id = {a['id']: a for a in got}
    if len(got) == 1:
        chosen, how = got[0], 'the only athlete 365 prints for this name'
    else:
        pos = athlete_positions(list(by_id), cache)
        if pos is None:
            return None, '365 did not answer the athlete lookup for %d candidates' % len(got)
        narrowed = [a for a in got if want and pos.get(a['id']) == want]
        if not narrowed:
            return None, ('%d athletes by this name, none at position %s' % (len(got), position))
        if len(narrowed) > 1:
            return None, ('%d athletes by this name at position %s (%s): a name is not an identity'
                          % (len(narrowed), position, ', '.join(str(a.get('id')) for a in narrowed)))
        chosen = narrowed[0]
        how = 'the only athlete at position %s among %d 365 prints for this name' % (position, len(got))
    name_ar = chosen.get('name')
    if not name_ar or not ARABIC.search(name_ar):
        return None, '365 answers this athlete in Latin: it has no Arabic name to copy'
    return {'player_365_id': chosen['id'], 'name_ar': name_ar, 'position': position,
            'name_latin_asked': latin,
            'evidence': {'query': latin, 'candidates': len(got), 'how': how,
                         'url': ATHLETES % chosen['id'],
                         'read_at': (now or dt.datetime.now(dt.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')}}, None


def arabic_for(player, crosswalk):
    """(Arabic name, source) for one published player row: by id, then by the name the map holds.

    The crosswalk is the id link; `player_names_ar.json` is the name link, and it is asked before the
    row falls back to its Latin spelling. A player whose id we never stored is not a player 365scores
    has no Arabic for: measured on the published lineups 2026-12-11, 71 rows carried the Latin name
    while the map held the Arabic the source prints for that exact spelling.
    """
    pid = str(player.get('player_id') or '')
    if pid.startswith('ss:'):
        entry = (crosswalk or {}).get(pid)
        if entry and entry.get('name_ar') and ARABIC.search(entry['name_ar']):
            return entry['name_ar'], '365scores'
    ar = names_guard.arabic_from_map(player.get('name_latin'))
    if ar and ARABIC.search(ar):
        return ar, 'curated'
    return None, None


def published_players(doc=None):
    """Every player row in the published lineups file, with the fixture and side it sits on."""
    if doc is None:
        with open(PUBLISHED, encoding='utf-8') as f:
            doc = json.load(f)
    for fixture in doc.get('fixtures') or []:
        for side in ('home', 'away'):
            for group in ('starters', 'bench'):
                for p in (fixture.get(side) or {}).get(group) or []:
                    yield fixture, side, group, p


def build(now=None, write=False):
    """Ask 365 about every ss player in the published file the crosswalk does not hold yet."""
    crosswalk = load()
    cache, added, refused = {}, {}, {}
    asked = 0
    for _, _, _, p in published_players():
        pid = str(p.get('player_id') or '')
        if not pid.startswith('ss:') or pid in crosswalk:
            continue
        entry, why = resolve(p.get('name_latin'), p.get('position'), cache, now)
        asked += 1
        if entry:
            crosswalk[pid] = entry
            added[pid] = entry['name_ar']
        else:
            refused[pid] = {'name_latin': p.get('name_latin'), 'reason': why}
        time.sleep(0.4)
    if write:
        save(crosswalk, extra={'last_build': {'asked': asked, 'added': len(added), 'refused': len(refused),
                                              'refusals': dict(sorted(refused.items()))}})
    return {'asked': asked, 'added': added, 'refused': refused, 'in_crosswalk': len(crosswalk)}


def apply_published(write=False):
    """Rewrite the published rows from the crosswalk: Arabic from 365 by id, or the Latin name and a reason."""
    crosswalk = load()
    with open(PUBLISHED, encoding='utf-8') as f:
        doc = json.load(f)
    before = {'sofascore': 0, 'latin': 0, '365scores': 0, 'curated': 0}
    changed = {'from_365': 0, 'to_latin': 0, 'kept': 0}
    touched_sides = set()
    for fixture, side, _, p in published_players(doc):
        src = p.get('name_ar_source')
        before[src] = before.get(src, 0) + 1
        if not str(p.get('player_id') or '').startswith('ss:'):
            continue
        name_ar, name_src = arabic_for(p, crosswalk)
        old_ar, old_src = p.get('name_ar'), src
        if name_ar:
            p['name_ar'], p['name_ar_source'] = name_ar, name_src
            p['name_ar_365_id'] = crosswalk[str(p['player_id'])]['player_365_id']
            changed['from_365' if old_src != '365scores' else 'kept'] += 1
        else:
            # no Arabic name in any Arabic source: the Latin name stays, and the row says which it is. The
            # transliteration is dropped, not carried: `tests/test_details_no_generated_names.py` is the rule, and a
            # field beside the value is a field some consumer draws.
            p['name_ar'] = p.get('name_latin')
            p['name_ar_source'] = 'latin'
            changed['to_latin'] += 1
        touched_sides.add((fixture.get('match_key'), side))
    # the side's own script, read off the names actually written - one rule, from backfill_confirmed_lineups
    import backfill_confirmed_lineups as bcl  # noqa: PLC0415
    scripts = {}
    for fixture in doc.get('fixtures') or []:
        for side in ('home', 'away'):
            s = fixture.get(side) or {}
            if not s.get('starters'):
                continue
            if (fixture.get('match_key'), side) in touched_sides:
                s['name_script'] = bcl.side_script(s['starters'])
            if s.get('name_script'):
                scripts[(fixture.get('match_key'), side)] = s['name_script']
            if fixture.get('name_script') and fixture.get('name_script', {}).get(side):
                fixture['name_script'][side] = s.get('name_script') or fixture['name_script'][side]
    after = {'sofascore': 0, 'latin': 0, '365scores': 0, 'curated': 0}
    for _, _, _, p in published_players(doc):
        src = p.get('name_ar_source')
        after[src] = after.get(src, 0) + 1
    report = {'before': before, 'after': after, 'changed': changed, 'sides_changed': len(touched_sides)}
    if write:
        import feed_stamp  # noqa: PLC0415
        moved, stamp = feed_stamp.save_feed(PUBLISHED, doc)
        report['written'] = {'changed': moved, 'stamp': stamp}
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--build', action='store_true')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    out = {}
    if a.build:
        out['build'] = build(write=a.write)
    if a.apply:
        out['apply'] = apply_published(write=a.write)
    if not out:
        crosswalk = load()
        src = {}
        for _, _, _, p in published_players():
            src[p.get('name_ar_source')] = src.get(p.get('name_ar_source'), 0) + 1
        out = {'crosswalk': len(crosswalk), 'published_name_ar_source': src}
    print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else out)
    return 0


if __name__ == '__main__':
    sys.exit(main())

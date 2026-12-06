#!/usr/bin/env python3
"""player_names_ar.json: the Latin player names the feed prints -> the Arabic name 365scores prints.

Why this file: match_center.json carries 239 distinct Latin player names (Patrik Schick, Raphinha,
Josué Dorrio ...) beside 368 Arabic ones, because the scorer sources are mixed. The app can only
render one language on the scorers line, so it needs one map.

How a name is resolved, and why nothing is invented:
  * 220 of the 239 names already carry a 365scores athlete id inside the photo URL the feed
    publishes (imagecache.365scores.com/.../Athletes/<id>). That id is asked for directly at
    365scores' athletes endpoint, and the name that comes back is the name 365 prints for that
    same athlete. No transliteration, no search, no guessing.
  * a name whose athlete id 365 answers in Latin (it does for 35 English lower-league players) is
    NOT resolved: 365 has no Arabic name for him, so there is nothing to copy.
  * a name with no athlete id at all stays unresolved. A name search is not used: 365's search
    returns several athletes for one Latin name ("Mamadou Koné" returns three), and picking one
    would be a guess.

Usage: build_player_names_ar.py [--write]
Env: FEED_URL overrides the feed the names are read from.
"""
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'player_names_ar.json')
FEED = os.environ.get('FEED_URL') or 'https://madrid-live.mostafahassan1582000.workers.dev/match_center.json'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
ATHLETES = 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=%s'
AR = re.compile(r'[\u0600-\u06FF]')


def get_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar',
                                                       'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:
            last = e
            time.sleep(2 + 2 * i)
    raise last


def feed_names():
    """(latin name -> {photo urls, clubs}) from the published feed."""
    try:
        mc = get_json(FEED)
        src = 'worker'
    except Exception:
        mc = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
        src = 'repo copy'
    latin = {}
    arabic = set()
    for m in mc.get('matches') or []:
        sc = m.get('scorers') or {}
        for side in ('home', 'away'):
            for s in (sc.get(side) or []):
                p = (s.get('player') or '').strip()
                if not p:
                    continue
                if AR.search(p):
                    arabic.add(p)
                    continue
                rec = latin.setdefault(p, {'photo': [], 'clubs': set()})
                if s.get('photo') and s['photo'] not in rec['photo']:
                    rec['photo'].append(s['photo'])
                rec['clubs'].add(m.get('home_ar') if side == 'home' else m.get('away_ar'))
    return latin, arabic, src, (mc.get('updated_at') or '')


def athlete_id(rec):
    for u in rec['photo']:
        m = re.search(r'Athletes/(\d+)', u)
        if m:
            return m.group(1)
    return None


def main():
    write = '--write' in sys.argv
    latin, arabic, src, feed_updated = feed_names()
    ids = {n: athlete_id(r) for n, r in latin.items()}
    with_id = {n: i for n, i in ids.items() if i}
    names = {}
    batch = 25
    items = list(with_id.items())
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]
        try:
            d = get_json(ATHLETES % ','.join(v for _, v in chunk))
        except Exception as e:
            print('batch %d failed: %r' % (i, e))
            time.sleep(3)
            continue
        got = {str(a.get('id')): a for a in (d.get('athletes') or [])}
        for name, aid in chunk:
            a = got.get(aid)
            if not a:
                continue
            ar = (a.get('name') or '').strip()
            if not ar or not AR.search(ar):
                continue  # 365 prints this athlete in Latin: nothing Arabic to copy
            names[name] = {
                'ar': ar,
                'source': '365scores',
                'source_url': ATHLETES % aid,
                'athlete_id': aid,
                'nationality_ar': a.get('nationalityName'),
            }
        time.sleep(1)

    unresolved = []
    for n in sorted(latin):
        if n in names:
            continue
        if ids.get(n):
            reason = '365 has this athlete but prints his name in Latin, so it has no Arabic name to copy'
        else:
            reason = 'the feed carries no athlete id for this name (photo from another source or none)'
        unresolved.append({'name': n, 'reason': reason, 'clubs': sorted(latin[n]['clubs'])})

    doc = {
        'schema': 1,
        'block': 'player_names_ar',
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'feed_updated_at': feed_updated,
        'feed_source': src,
        'note': ('Key is the Latin player name exactly as match_center.json prints it. Value is the Arabic '
                 'name 365scores prints for the same athlete id, with the URL it came from. Nothing is '
                 'transliterated and no name is guessed: a name 365 answers in Latin, or a name the feed has '
                 'no athlete id for, is listed in unresolved and never mapped.'),
        'counts': {
            'latin_names': len(latin),
            'resolved': len(names),
            'unresolved': len(unresolved),
            'sources_used': 1,
            'names_with_a_365_id': len(with_id),
        },
        'sources': {'365scores': 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=<id>'},
        'names': names,
        'unresolved': unresolved,
    }
    print('latin %d | resolved %d | unresolved %d | with id %d | feed %s' % (
        len(latin), len(names), len(unresolved), len(with_id), feed_updated))
    if not write:
        print('report only (pass --write to publish)')
        return 0
    if os.path.exists(OUT):
        before = len(json.load(open(OUT, encoding='utf-8')).get('names') or {})
        if len(names) < before:
            print('REFUSING to write: this build resolves %d names, the published file has %d' % (len(names), before))
            return 1
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print('written', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())

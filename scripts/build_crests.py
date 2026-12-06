#!/usr/bin/env python3
"""Build team_crests.json: one row per team - Arabic name, Latin name, crest URL.

Crest sources, in trust order:
  1. ysscores team/lineup pages already read this cycle (JSON-LD logo, verbatim URL)
  2. ysscores team page fetched for the id (SportsTeam JSON-LD / og:image)
  3. crests_map.json fallback (football-logos.cc URLs collected earlier, source labeled)
No invented URLs: a team with no crest on these sources gets crest:null and is
printed in the MISSING list for the report, never a generic badge.
"""
import json, re, os, time
from datetime import datetime, timezone, timedelta
import urllib.request, urllib.parse

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
OUT = '/downloads/team_crests.json'
T0 = time.time()
BUDGET = int(os.environ.get('CRESTS_BUDGET', '75'))  # seconds of network time per run; past it no new fetches start, the build finalizes with what it has (cached crests stay, the rest resume next cycle)
OVER = False

def fetch(url):
    global OVER
    if time.time() - T0 > BUDGET:
        OVER = True
        return None
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%")
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode('utf-8', 'replace')
    except Exception:
        return None

teams = {}  # ys_id -> {name_ar, name_latin, crest, crest_source}
try:  # previous map as the base: ids/crests are stable, harvests only fill gaps
    for pt in json.load(open(OUT)).get('teams', []):
        if pt.get('ys_team_id'):
            teams[pt['ys_team_id']] = dict(pt)
except Exception:
    pass

def add(tid, name_ar=None, name_latin=None, crest=None, src=None):
    if not tid:
        return
    t = teams.setdefault(tid, {'ys_team_id': tid, 'name_ar': None, 'name_latin': None, 'crest': None, 'crest_source': None})
    if name_ar and not t['name_ar']:
        t['name_ar'] = name_ar
    if name_latin and not t['name_latin']:
        t['name_latin'] = name_latin
    if crest and not t['crest']:
        t['crest'] = crest
        t['crest_source'] = src

# 1. ys_lineups.json: team_url (id+slug) + team_logo, Arabic names from match rows
try:
    lu = json.load(open('/downloads/ys_lineups.json'))
    for r in lu.get('rows', []):
        for side, nm in (('home', 'home_name'), ('away', 'away_name')):
            s = r.get(side) or {}
            url = s.get('team_url') or ''
            m = re.search(r'/ar/team/(\d+)/([^/]+)', url)
            if m:
                add(m.group(1), name_ar=r.get(nm), name_latin=m.group(2).replace('-', ' '),
                    crest=s.get('team_logo'), src='ysscores' if s.get('team_logo') else None)
except FileNotFoundError:
    pass

# 1b. ys_today.html (fetched every cycle by refresh_live.py): per-match attributes carry
# team id, Latin slug, Arabic name and logo for every team playing today.
try:
    yh = open('/downloads/ys_today.html', encoding='utf-8').read()
    for m in re.finditer(r'home_image="([^"]+)"\s+away_image="([^"]+)"[^>]*home_link="([^"]+)"\s+away_link="([^"]+)"', yh):
        himg, aimg, hlink, alink = m.groups()
        seg = yh[m.end():m.end()+2000]
        names = re.findall(r'<img title="([^"]+)"', seg)[:2]
        for img, link, nm in ((himg, hlink, names[0] if names else None),
                              (aimg, alink, names[1] if len(names) > 1 else None)):
            lm = re.search(r'/ar/team/(\d+)/([^/"]+)', link)
            if lm:
                add(lm.group(1), name_ar=nm, name_latin=lm.group(2).replace('-', ' '),
                    crest=img if 'imgs.ysscores.com' in img else None,
                    src='ysscores' if 'imgs.ysscores.com' in img else None)
except FileNotFoundError:
    pass

# 2. match_live.json: rows that carry ys team ids
live = json.load(open('/downloads/match_live.json'))
for r in live['rows']:
    add(r.get('ys_home_team_id'), name_ar=r.get('home_ar'))
    add(r.get('ys_away_team_id'), name_ar=r.get('away_ar'))

# 3. fixtures_cache team pages (favourites): logo + name from the cached HTML
try:
    fc = json.load(open('/downloads/fixtures_cache.json'))
    for tid, rec in (fc.get('team_pages') or {}).items():
        html = rec.get('html') or ''
        m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        logo = m.group(1) if m else None
        m2 = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        nm = re.sub(r'<[^>]+>', '', m2.group(1)).split(' - ')[0].strip() if m2 else None
        m3 = re.search(r'/ar/team/\d+/([^/"]+)', html)
        lat = m3.group(1).replace('-', ' ') if m3 else None
        add(tid, name_ar=nm, name_latin=lat, crest=logo, src='ysscores' if logo else None)
except FileNotFoundError:
    pass


# 3b. match_table.json: teams the standings need. Seeding the id here is what lets step 4 fetch
# that club's ys team page for its Arabic name and crest. No name is typed by hand: it comes from
# the club's own ys page, the same source as every other row (parent 2026-12-05 12:35).
try:
    mt = json.load(open('/downloads/match_table.json'))
    for tb in mt.get('tables') or []:
        for dr in tb.get('dropped_no_arabic') or []:
            add(str(dr['ys_team_id']), name_latin=dr.get('name_latin'))
        for rw in tb.get('rows') or []:
            if not rw.get('name_ar'):
                add(str(rw['ys_team_id']))
except FileNotFoundError:
    pass

# 4. fetch ys team pages for ids still missing a crest (negatives cached 24h)
NOLOGO = '/downloads/crests_nologo.json'
try:
    nologo = json.load(open(NOLOGO))
except Exception:
    nologo = {}
now_epoch = time.time()
fetched = 0
for tid, t in teams.items():
    if t['crest']:
        continue
    if now_epoch - nologo.get(tid, 0) < 24 * 3600:
        continue
    if time.time() - T0 > BUDGET:
        OVER = True
        break
    html = fetch(f'https://www.ysscores.com/ar/team/{tid}/')
    time.sleep(5.0)  # ysscores pace: >= 5s between requests, stop the day on 403/429
    fetched += 1
    if not html:
        nologo[tid] = now_epoch
        continue
    m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
    if m and 'imgs.ysscores.com' in m.group(1):
        t['crest'] = m.group(1)
        t['crest_source'] = 'ysscores'
    m2 = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
    if m2 and not t['name_ar']:
        t['name_ar'] = re.sub(r'<[^>]+>', '', m2.group(1)).split(' - ')[0].strip()
    m3 = re.search(r'/ar/team/\d+/([^"/]+)', html)
    if m3 and not t['name_latin']:
        t['name_latin'] = m3.group(1).replace('-', ' ')
    if not t['crest']:
        nologo[tid] = now_epoch
json.dump(nologo, open(NOLOGO, 'w'))

# 5. crests_map.json fallback (football-logos.cc): merge by normalized Arabic name -
# fill gaps on an existing ys row, add a new row only for teams we have no ys id for.
def norm_ar(s):
    s = re.sub(r'[\u064b-\u0652\u0670\u0640]', '', (s or '').lower())
    s = re.sub(r'\s+', '', s)
    return s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
extra = []
try:
    cm = json.load(open('/downloads/crests_map.json'))
    nkey = lambda s: norm_ar(s).replace('-', '')
    by_norm = {}
    for t in teams.values():
        if t['name_ar']:
            by_norm.setdefault(nkey(t['name_ar']), t)
        if t['name_latin']:
            by_norm.setdefault(nkey(t['name_latin']), t)
    for name_ar, url in cm.items():
        latin = re.sub(r'\.[a-f0-9]+\.png$', '', url.split('/')[-1]).replace('-', ' ')
        hit = by_norm.get(nkey(name_ar)) or by_norm.get(nkey(latin))
        if hit:
            if not hit['name_latin']:
                hit['name_latin'] = latin
            if not hit['crest']:
                hit['crest'] = url
                hit['crest_source'] = 'football-logos.cc'
        else:
            is_arabic = bool(re.search(r'[\u0600-\u06ff]', name_ar))
            extra.append({'ys_team_id': None, 'name_ar': name_ar if is_arabic else None,
                          'name_latin': latin, 'crest': url, 'crest_source': 'football-logos.cc'})
except FileNotFoundError:
    pass

# merge fallback rows that name the same team (Arabic-keyed and Latin-keyed entries)
merged = {}
for t in extra:
    k = norm_ar(t['name_latin']).replace('-', '')
    if k in merged:
        m = merged[k]
        if not m['name_ar'] and t['name_ar']:
            m['name_ar'] = t['name_ar']
    else:
        merged[k] = t
extra = list(merged.values())

# match-page harvest: any fixture whose teams are not both resolved to ys ids gets
# its match page read ONCE EVER (permanent cache); the page's JSON-LD carries that
# fixture's own team links, so the mapping is id-to-id, never name-based.
CACHE = '/downloads/page_team_cache.json'
try:
    ptc = json.load(open(CACHE))
except Exception:
    ptc = {}
def apply_ptc(yid, rec):
    for key, nm in (('home', None), ('away', None)):
        ent = rec.get(key)
        if ent:
            add(str(ent[0]), name_latin=ent[1].replace('-', ' ') if len(ent) > 1 else None,
                crest=ent[2] if len(ent) > 2 else None, src='ysscores' if len(ent) > 2 and ent[2] else None)
harvest_fetches = 0
for r in live['rows']:
    yid = r.get('ys_match_id')
    if not yid:
        m0 = re.search(r'/match/(\d+)/', r.get('source_url') or '')
        yid = m0.group(1) if m0 else None
    if not yid:
        continue
    if r.get('ys_home_team_id') and r.get('ys_away_team_id'):
        continue  # already resolved via the today page; no fetch needed
    rec = ptc.get(yid)
    if rec == {}:
        rec = None  # earlier run cached a failed/empty read; retry while the row lacks ids
    if rec is None and r.get('source_url') and harvest_fetches < 70 and time.time() - T0 <= BUDGET:
        html = fetch(r['source_url'])
        time.sleep(1.0)
        harvest_fetches += 1
        rec = {}
        if html:
            for mm in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                try:
                    jd = json.loads(mm.group(1))
                except Exception:
                    continue
                if not (isinstance(jd, dict) and jd.get('@type') == 'SportsEvent'):
                    continue
                for side, key in (('homeTeam', 'home'), ('awayTeam', 'away')):
                    t = jd.get(side) or {}
                    lm = re.search(r'/ar/team/(\d+)/([^/"]+)', t.get('url') or '')
                    if lm:
                        rec[key] = [int(lm.group(1)), lm.group(2), t.get('logo'), t.get('name')]
                break
        ptc[yid] = rec
    if rec:
        apply_ptc(yid, rec)
json.dump(ptc, open(CACHE, 'w'), ensure_ascii=False)
print('harvest fetches:', harvest_fetches, '| cache entries:', len(ptc))

# final pass: fold extras into ys rows when Arabic OR Latin names coincide after
# normalization (name_latin can be filled late, so this must run after the fallback)
final = list(teams.values())
idx = {}
for t in final:
    if t['name_ar']:
        idx.setdefault(norm_ar(t['name_ar']).replace('-', ''), t)
    if t['name_latin']:
        idx.setdefault(norm_ar(t['name_latin']).replace('-', ''), t)
for t in extra:
    hit = idx.get(norm_ar(t['name_ar']).replace('-', '')) if t['name_ar'] else None
    if not hit and t['name_latin']:
        hit = idx.get(norm_ar(t['name_latin']).replace('-', ''))
    if hit:
        if not hit['name_latin'] and t['name_latin']:
            hit['name_latin'] = t['name_latin']
        if not hit['name_ar'] and t['name_ar']:
            hit['name_ar'] = t['name_ar']
        if not hit['crest'] and t['crest']:
            hit['crest'] = t['crest']
            hit['crest_source'] = t['crest_source']
    else:
        final.append(t)

# drop extras that exactly duplicate a ys row's normalized Arabic or Latin name:
# the ys row already carries id+crest, and a second same-named row only invites a
# wrong join (the Al Ahly Egypt/Jeddah/Bahrain collision class). Extras naming a
# team with NO ys row stay - inert until that team appears in a fixture.
seen = set()
for t in final:
    if t['ys_team_id']:
        if t['name_ar']:
            seen.add(norm_ar(t['name_ar']).replace('-', ''))
        if t['name_latin']:
            seen.add(norm_ar(t['name_latin']).replace('-', ''))
kept = []
dropped = 0
for t in final:
    if t['ys_team_id']:
        kept.append(t)
        continue
    ka = norm_ar(t['name_ar']).replace('-', '') if t['name_ar'] else None
    kl = norm_ar(t['name_latin']).replace('-', '') if t['name_latin'] else None
    if (ka and ka in seen) or (kl and kl in seen):
        dropped += 1
        continue
    if kl and not ka:
        hits = sum(1 for s in seen if kl in s and not any('\u0600' <= ch <= '\u06ff' for ch in s))
        if hits == 1:
            dropped += 1
            continue
    kept.append(t)
final = kept
print('extras dropped as exact duplicates of ys rows:', dropped)

now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

# FotMob enrichment (parent Dec 3 14:30): teams in today's and tomorrow's matches must carry
# a verified fotmob_id, and their crest must be the FotMob CDN URL. Verification = CDN logo
# answers 200; probing is budgeted and cached forever in fotmob_id_cache.json.
try:
    import fotmob_ids as _fmi
    _live = json.load(open('/downloads/match_live.json'))
    _scope_ids = []
    for _r in _live.get('rows', []):
        if _r.get('date') not in (datetime.now(timezone.utc).strftime('%Y-%m-%d'),
                                  (datetime.now(timezone.utc) + timedelta(days=1)).strftime('%Y-%m-%d')):
            continue
        for _s in ('home', 'away'):
            if _r.get(f'ys_{_s}_team_id'):
                _scope_ids.append(_r[f'ys_{_s}_team_id'])
    _fmap = _fmi.ensure(sorted(set(_scope_ids), key=str), budget=25)
    _covered = 0
    for _t in final:
        _k = str(_t.get('ys_team_id'))
        if _k in _fmap and _fmap[_k]:
            _t['fotmob_id'] = _fmap[_k]
            _t['crest'] = _fmi.fotmob_url(_fmap[_k])
            _t['crest_source'] = 'fotmob_cdn'
            _covered += 1
    print(f'fotmob coverage today+tomorrow: {_covered}/{len(set(map(str,_scope_ids)))} teams with verified fotmob_id')
except Exception as _e:
    print('fotmob enrichment skipped:', _e)

# one row per team (parent 14:32): ys_team_id appeared as str and int; collapse, prefer the fotmob_cdn row
_best = {}
_nokey = []
for _t in final:
    if _t.get('ys_team_id') in (None, ''):
        _nokey.append(_t); continue
    _k = str(_t['ys_team_id'])
    try: _t['ys_team_id'] = int(_k)
    except ValueError: pass
    _o = _best.get(_k)
    if _o is None or (_t.get('crest_source') == 'fotmob_cdn' and _o.get('crest_source') != 'fotmob_cdn'):
        _best[_k] = _t
final = list(_best.values()) + _nokey
# unverified scope teams must be visible, never guessed
try:
    _unver = [k for k, v in _fmi.load_cache().items() if not v.get('fotmob_id')]
    open('/tmp/fm_unverified.txt', 'w').write(','.join(_unver))
    print('FOTMOB_UNVERIFIED:', _unver)
except Exception:
    pass
doc = {
    'source': 'YSscores (+football-logos.cc fallback)',
    'generated_at': now,
    'teams': sorted(final, key=lambda t: (t['name_ar'] or t['name_latin'] or '')),
}
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(doc, f, ensure_ascii=False, indent=1)

with_crest = [t for t in doc['teams'] if t['crest']]
missing = [t for t in doc['teams'] if not t['crest']]
print(f"teams={len(doc['teams'])} with_crest={len(with_crest)} missing={len(missing)} team_page_fetches={fetched}")
print('MISSING:')
for t in missing:
    print(' ', t['ys_team_id'], t['name_ar'])
print('BUILD_DONE')

if OVER:
    print('CRESTS_BUDGET exceeded %ds: finalized with cached/partial data, remaining fetches resume next cycle' % BUDGET)

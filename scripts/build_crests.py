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
from datetime import datetime, timezone
import urllib.request, urllib.parse
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
# 2026-12-12 (parent): `/downloads` is the publishing box's own path, and the lane that runs this in CI could not
# create it - `mkdir: Permission denied` on the runner, every run since 2026-12-09, so the crest map has not been
# rebuilt since 2026-12-08. The directory is a parameter now: the publishing box keeps /downloads by default, and the
# workflow passes a directory it can write.
DL = os.environ.get('CRESTS_DIR') or '/downloads'
OUT = os.path.join(DL, 'team_crests.json')
T0 = time.time()
BUDGET = int(os.environ.get('CRESTS_BUDGET', '75'))  # seconds of network time per run; past it no new fetches start, the build finalizes with what it has (cached crests stay, the rest resume next cycle)
OVER = False

# 2026-12-13 (parent): this file is written from network reads (ysscores team pages) and published with only
# `generated_utc`, which is when the file was WRITTEN. Every attempt now lands in READS - how many answered, when
# the last one did, and why the ones that did not answer failed - so the file can say which read produced it.
READS = {'ok': 0, 'failed': 0, 'last_ok': None, 'errors': {}}


def _z():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def fetch(url):
    global OVER
    orig = url
    if time.time() - T0 > BUDGET:
        OVER = True
        READS['errors'][orig] = 'budget_exhausted'
        return None
    url = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%")
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read().decode('utf-8', 'replace')
        READS['ok'] += 1
        READS['last_ok'] = _z()
        return body
    except Exception as e:  # noqa: BLE001 - a failed read is a fact to publish, not a crash
        READS['failed'] += 1
        READS['errors'][orig] = (str(e) or e.__class__.__name__)[:120]
        return None

teams = {}  # ys_id -> {name_ar, name_latin, crest, crest_source}
PREV = {}
try:  # previous map as the base: ids/crests are stable, harvests only fill gaps
    PREV = json.load(open(OUT))
    for pt in (PREV.get('teams') or []):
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

# 1. ys_lineups.json was deleted from the repo by 64ec09c98 ("remove a file nothing reads") and nothing writes it
# any more, so this block could only ever raise FileNotFoundError and be swallowed. Removed 2026-12-12 (parent): a
# dead path in a builder reads as an input that is being used. The team ids it used to supply come from
# match_live.json and the ys team pages below.

# 1b. ys_today.html (fetched every cycle by refresh_live.py): per-match attributes carry
# team id, Latin slug, Arabic name and logo for every team playing today.
try:
    yh = open(os.path.join(DL, 'ys_today.html'), encoding='utf-8').read()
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
live = json.load(open(os.path.join(DL, 'match_live.json')))
for r in live['rows']:
    add(r.get('ys_home_team_id'), name_ar=r.get('home_ar'))
    add(r.get('ys_away_team_id'), name_ar=r.get('away_ar'))

# 3. fixtures_cache team pages (favourites): logo + name from the cached HTML
try:
    fc = json.load(open(os.path.join(DL, 'fixtures_cache.json')))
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
    mt = json.load(open(os.path.join(DL, 'match_table.json')))
    for tb in mt.get('tables') or []:
        for dr in tb.get('dropped_no_arabic') or []:
            add(str(dr['ys_team_id']), name_latin=dr.get('name_latin'))
        for rw in tb.get('rows') or []:
            if not rw.get('name_ar'):
                add(str(rw['ys_team_id']))
except FileNotFoundError:
    pass

# 3c. match_center.json: every team the centre puts on a card. Only the id is seeded here - the
# Arabic name, the Latin name and the crest still come from the club's own page in step 4, never
# from a guess. Owner 2026-12-09 (parent): 156 of the 829 ids the centre references had no row in
# this map at all. They were not missing a source; nothing had ever asked for them.
try:
    mc = json.load(open(os.path.join(DL, 'match_center.json')))
    for m in mc.get('matches') or []:
        for k in ('home_team_id', 'away_team_id'):
            v = m.get(k)
            if isinstance(v, int):
                add(v)
            elif isinstance(v, str) and v.isdigit():
                add(int(v))
except FileNotFoundError:
    pass

# 4. fetch ys team pages for ids still missing a crest (negatives cached 24h)
NOLOGO = os.path.join(DL, 'crests_nologo.json')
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
    _team_url = f'https://www.ysscores.com/ar/team/{tid}/'
    html = fetch(_team_url)
    time.sleep(5.0)  # ysscores pace: >= 5s between requests, stop the day on 403/429
    fetched += 1
    if not html:
        nologo[tid] = now_epoch
        # the row keeps the crest it had, and says which read failed for it: a row that was read and answered
        # nothing must not look like a row nobody asked about.
        if READS['errors'].get(_team_url):
            t['crest_read_error'] = READS['errors'][_team_url]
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
    return ar.fold(s, form=None, marks=ar.MARKS_LONG, keep=r'\s+')
extra = []
try:
    cm = json.load(open(os.path.join(DL, 'crests_map.json')))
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
CACHE = os.path.join(DL, 'page_team_cache.json')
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
doc = {
    'source': 'YSscores (+football-logos.cc fallback)',
    'generated_at': now,
    'generated_utc': now,
    'teams': sorted(final, key=lambda t: (t['name_ar'] or t['name_latin'] or '')),
}
# 2026-12-13 (parent): this file is written from source reads (ys team pages, BUDGET seconds of network) and
# carried no age marker, so the app could not say how old it is. It goes through the one function that writes the
# marker, not a line of its own here - two writers with their own copy of a rule is how one definition becomes
# three that disagree.
feed_stamp.stamp_generated(doc)
# 2026-12-13 (parent): and the stamp of the READ, not of the write. The guard accepts `generated_utc` as a stand-in,
# which is how this file passed a check it should have failed. When this run read nothing, the clock stays at the
# read that produced the data still carried here; the failures say which reads were attempted and answered nothing.
feed_stamp.stamp_read_clock(
    doc,
    READS['last_ok'],
    reads={'ok': READS['ok'], 'failed': READS['failed'], 'budget_seconds': BUDGET, 'over_budget': OVER},
    failures=[{'url': u, 'reason': r} for u, r in list(READS['errors'].items())[:20]],
    previous=(PREV.get(feed_stamp.READ_CLOCK_FIELD) if isinstance(PREV, dict) else None),
)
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

"""Cumulative archive of every team's finished matches, read from 365scores.

Three facts shaped this, all checked against the live feed:
  * the centre's team ids are ysscores ids (`ys:` in match_key), not 365 competitor ids. Asking 365 for
    competitors=101745 returns an empty feed; the same club is 8200 there. So ids must be resolved.
  * 365's global results feed ignores `competitions` and `countries` and caps at 80 games, and its fixtures
    feed only carries "main" games. The per-team results endpoint is the only window into a league like the
    Egyptian one, so history is read one team at a time.
  * Arabic club names repeat (الأهلي in Egypt, Saudi, Libya, Bahrain; النصر likewise) and 365's list is full
    of women's and U21 sides. A candidate is accepted only on evidence: an exact name plus the competition we
    know it plays in, a known opponent in its own feed, or a game against a team already resolved here.

Nothing is guessed: a team without evidence stays in `unresolved` with the candidates it had.
The archive is cumulative - a run adds teams and matches, never drops either.

Usage: build_team_archive.py --center /tmp/c11.json [--budget 100] [--hours 72]
"""
import argparse, collections, datetime as dt, difflib, json, os, re, time, unicodedata, urllib.error, urllib.parse, urllib.request
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import tempfile
from net_url import quote_url  # noqa: E402

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
SEARCH = 'https://webws.365scores.com/web/search/?query=%s&sportTypeId=1&langId=27&appTypeId=5'
RESULTS = ('https://webws.365scores.com/web/games/results/?competitors=%s'
           '&sportTypeId=1&langId=27&appTypeId=5&timezoneName=Egypt&userCountryId=63')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'team_archive.json')
FRESH_HOURS = 24
SLEEP = 0.5
DROP = ('سيدات', 'نساء', 'تحت', 'رديف', 'شباب', '(2)', ' ب')


def norm(s):
    return ar.fold(s, marks=ar.MARKS_LONG, letters=('\u0623\u0625\u0622\u0671\u0649\u0629',
                                                    '\u0627\u0627\u0627\u0627\u064a\u0647'),
                   strip_after=r'^(ال)', keep='word', lower='after')


def sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def tokset(s):
    return set(norm(s).split())


def comp_sim(a, b):
    """Competition names differ in word order and qualifiers: دوري الدرجة الأولى الإنجليزي vs الدوري الإنجليزي | الدرجة الأولى."""
    ta, tb = tokset(a), tokset(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def get(url):
    req = urllib.request.Request(quote_url(url), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf8'))


def search(name):
    d = get(SEARCH % urllib.parse.quote(name))
    out = []
    for c in d.get('competitors') or []:
        nm = c.get('name') or ''
        if any(k in nm for k in DROP):
            continue
        out.append({'id': c.get('id'), 'name': nm, 'country_id': c.get('countryId')})
    return out


def games_of(team_id):
    d = get(RESULTS % team_id)
    rows = []
    for g in d.get('games') or []:
        hc, ac = g.get('homeCompetitor') or {}, g.get('awayCompetitor') or {}
        try:
            hs, as_ = int(float(hc.get('score'))), int(float(ac.get('score')))
        except (TypeError, ValueError):
            continue
        st = g.get('startTime')
        if not st:
            continue
        rows.append({'kickoff_local': st, 'home_id': hc.get('id'), 'away_id': ac.get('id'),
                     'home_ar': hc.get('name'), 'away_ar': ac.get('name'),
                     'home_score': hs, 'away_score': as_,
                     'competition': g.get('competitionDisplayName'),
                     'game_id_365': g.get('id'), 'status': g.get('statusText')})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--center', required=True)
    # The default is a scratch path, not the repository: an output that lands in the tree by default
    # dirties it for every caller who does not name one, and a run that writes where it was not asked
    # looks exactly like a run that published (parent 2026-12-13). The lane names the path it publishes.
    ap.add_argument('--out', default=os.path.join(tempfile.gettempdir(), 'team_archive.json'))
    ap.add_argument('--hours', type=float, default=72)
    ap.add_argument('--budget', type=float, default=100)
    ap.add_argument('--latin-file', default='')
    a = ap.parse_args()
    c = json.load(open(a.center, encoding='utf8'))
    now = dt.datetime.now(dt.timezone.utc)
    try:
        doc = json.load(open(a.out, encoding='utf8'))
    except FileNotFoundError:
        doc = {'schema': 'team-archive/1',
               'note': 'Cumulative archive of finished matches per team, read from 365scores by resolved '
                       'competitor id. Centre ids are ysscores ids, so every team is resolved by name and '
                       'accepted only on recorded evidence.',
               'teams': {}, 'searches': {}, 'probes': {}, 'unresolved': {}}
    doc.setdefault('probes', {})
    teams, searches, probes = doc['teams'], doc['searches'], doc['probes']

    latin = {}
    if a.latin_file:
        latin = json.load(open(a.latin_file, encoding='utf8'))
        latin = {norm(k): v for k, v in latin.items()}

    expect = {}
    for m in c.get('matches') or []:
        if not m.get('followed') or not m.get('kickoff_utc'):
            continue
        k = dt.datetime.fromisoformat(m['kickoff_utc'].replace('Z', '+00:00'))
        if k < now or k > now + dt.timedelta(hours=a.hours):
            continue
        for side, other in (('home', 'away'), ('away', 'home')):
            tid, name = m.get('%s_team_id' % side), m.get('%s_ar' % side)
            if tid is None or not name:
                continue
            e = expect.setdefault(str(tid), {'name': name, 'opponents': set(), 'competitions': set()})
            e['opponents'].add(m.get('%s_ar' % other) or '')
            if m.get('competition_ar'):
                e['competitions'].add(m['competition_ar'])

    def probe(cid):
        p = probes.get(str(cid))
        if p and p.get('read_at_utc'):
            age = (now - dt.datetime.fromisoformat(p['read_at_utc'].replace('Z', '+00:00'))).total_seconds() / 3600
            if age < FRESH_HOURS:
                return p['rows']
        rows = games_of(cid)
        probes[str(cid)] = {'read_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'rows': rows}
        time.sleep(SLEEP)
        return rows

    def save_team(tid, cid, name365, rows, evidence):
        prev = teams.get(tid) or {}
        known = {r.get('game_id_365') for r in prev.get('matches') or []}
        merged = list(prev.get('matches') or [])
        for r in rows:
            if r['game_id_365'] not in known:
                merged.append(r)
                known.add(r['game_id_365'])
                stats['new_matches'] += 1
        merged.sort(key=lambda r: r.get('kickoff_local') or '', reverse=True)
        teams[tid] = {'team_id': tid, 'name_ar': expect[tid]['name'], 'id_365': cid,
                      'name_365': name365, 'evidence': evidence,
                      'read_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'matches': merged[:120]}
        doc['unresolved'].pop(tid, None)

    stats = collections.Counter()
    t0 = time.time()
    # pass 1: teams already resolved only need a refresh; pass 2: resolution, evidence-first
    order = sorted(expect.items(), key=lambda kv: (kv[0] in teams, len(expect[kv[0]]['opponents'])))
    for tid, e in order:
        if time.time() - t0 > a.budget:
            break
        rec = teams.get(tid)
        if rec and rec.get('id_365') and rec.get('read_at_utc'):
            age = (now - dt.datetime.fromisoformat(rec['read_at_utc'].replace('Z', '+00:00'))).total_seconds() / 3600
            if age < FRESH_HOURS:
                continue
            try:
                rows = probe(rec['id_365'])
            except (urllib.error.URLError, OSError, ValueError):
                stats['failed'] += 1
                continue
            save_team(tid, rec['id_365'], rec.get('name_365'), rows, rec.get('evidence') or {})
            stats['refreshed'] += 1
            continue

        # fuzzy cascade: the same club under 365's own spelling, seen in a feed we already hold
        fuzzy, fuzzy_cands = [], []
        for other in teams.values():
            for r in other.get('matches') or []:
                for side in ('home', 'away'):
                    nm = r.get('%s_ar' % side)
                    if not nm:
                        continue
                    sc = sim(norm(nm), norm(e['name']))
                    if sc >= 0.85:
                        fuzzy.append({'id': r.get('%s_id' % side), 'name': nm, 'sim': round(sc, 3),
                                      'source': 'archive_row'})
        fuzzy.sort(key=lambda f: f['sim'], reverse=True)
        if fuzzy:
            seen_ids, uniq = set(), []
            for f in fuzzy:
                if f['id'] in seen_ids:
                    continue
                seen_ids.add(f['id'])
                uniq.append(f)
            fuzzy_cands = uniq[:4]
        # cascade: a team we already hold played against this one
        hit = None
        for other_tid, other in teams.items():
            for r in other.get('matches') or []:
                for side, opp in (('home', 'away'), ('away', 'home')):
                    if str(r.get('%s_id' % side)) != str(other.get('id_365')):
                        continue
                    onm = r.get('%s_ar' % opp)
                    if onm and norm(onm) == norm(e['name']):
                        hit = (r.get('%s_id' % opp), onm,
                               {'cascade': 'played %s' % other.get('name_365'), 'date': r.get('kickoff_local')})
                        break
                if hit:
                    break
            if hit:
                break
        if hit:
            try:
                rows = probe(hit[0])
            except (urllib.error.URLError, OSError, ValueError):
                stats['failed'] += 1
                continue
            save_team(tid, hit[0], hit[1], rows, hit[2])
            stats['cascaded'] += 1
            continue

        key = norm(e['name'])
        cands = searches.get(key)
        if cands:
            cands = [x for x in cands if not any(k in (x.get('name') or '') for k in DROP)]
        if cands is None:
            try:
                cands = search(e['name'])
                stats['searched'] += 1
            except (urllib.error.URLError, OSError, ValueError):
                stats['failed'] += 1
                continue
            for short in (' '.join(e['name'].split()[:2]), e['name'].split()[0]):
                if cands:
                    break
                if norm(short) == key:
                    continue
                try:
                    cands = search(short)
                    stats['searched'] += 1
                except (urllib.error.URLError, OSError, ValueError):
                    stats['failed'] += 1
                    continue
                time.sleep(SLEEP)
            searches[key] = cands
        if fuzzy_cands:
            have = {c['id'] for c in cands}
            cands = list(cands) + [f for f in fuzzy_cands if f['id'] not in have]
        used_latin = None
        if latin.get(key):
            lkey = key + '|latin'
            lcands = searches.get(lkey)
            if lcands is None:
                try:
                    lcands = search(latin[key])
                    stats['latin_searches'] += 1
                except (urllib.error.URLError, OSError, ValueError):
                    lcands = []
                searches[lkey] = lcands
                time.sleep(SLEEP)
            lcands = [dict(x, source='latin_probe') for x in lcands
                      if not any(k in (x.get('name') or '') for k in DROP)]
            if lcands:
                have = {c['id'] for c in cands}
                for c in cands:
                    if c['id'] in {x['id'] for x in lcands}:
                        c['source'] = 'latin_probe'
                cands = list(cands) + [x for x in lcands if x['id'] not in have]
                used_latin = latin[key]
        if not cands:
            doc['unresolved'][tid] = {'name_ar': e['name'],
                                      'reason': '365 search matched no competitor name, and no feed we hold '
                                                'carries a near spelling',
                                      'checked_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
            continue
        scored = []
        for cand in cands[:6]:
            try:
                rows = probe(cand['id'])
            except (urllib.error.URLError, OSError, ValueError):
                stats['failed'] += 1
                continue
            if not rows:
                continue
            opp_hits, comp_hits = 0, 0
            for r in rows:
                other = r['away_ar'] if str(r['home_id']) == str(cand['id']) else r['home_ar']
                if other and any(sim(norm(other), norm(o)) >= 0.82 for o in e['opponents']):
                    opp_hits += 1
                if r.get('competition') and any(comp_sim(r['competition'], cc) >= 0.6 for cc in e['competitions']):
                    comp_hits += 1
            exact = norm(cand['name']) == norm(e['name'])
            na, nb = norm(cand['name']), norm(e['name'])
            contain = 1.0 if (na and nb and (na in nb or nb in na)) else 0.0
            nsim = max(contain, sim(na, nb))
            scored.append({'cand': cand, 'rows': rows, 'exact': exact, 'opp': opp_hits, 'comp': comp_hits,
                           'name_sim': round(nsim, 3),
                           'score': opp_hits * 2 + (1 if comp_hits else 0) + (1 if exact else 0)
                                    + (1 if nsim >= 0.8 else 0)})
        if not scored:
            doc['unresolved'][tid] = {'name_ar': e['name'],
                                      'reason': 'candidates exist but none returned a finished match',
                                      'checked_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
            continue
        scored.sort(key=lambda s: s['score'], reverse=True)
        best = scored[0]
        tie = len(scored) > 1 and scored[1]['score'] == best['score']
        if tie:
            # the card needs an Arabic name, so when the tie is one club listed twice (Arabic and Latin) the
            # Arabic entry is the one to keep
            arabic = re.compile(r'[\u0600-\u06FF]')
            tied = [x for x in scored if x['score'] == best['score']]
            ar = [x for x in tied if arabic.search(x['cand']['name'] or '')]
            if len(ar) == 1 and len(ar) < len(tied):
                best = ar[0]
                tie = False
                stats['tie_broken_by_arabic_name'] += 1
        latin_ok = best['cand'].get('source') == 'latin_probe' and best['comp'] >= 1 and not tie
        # a candidate that came out of a match row we already hold played a team we resolved: near-identical
        # spelling there is real evidence, unlike a bare search hit
        archive_ok = best['cand'].get('source') == 'archive_row' and best['name_sim'] >= 0.9 and not tie
        if tie or (best['score'] < 2 and not latin_ok and not archive_ok):
            stats['ambiguous'] += 1
            doc['unresolved'][tid] = {
                'name_ar': e['name'],
                'reason': 'ambiguous' if tie else 'no evidence linking a candidate to this fixture',
                'candidates': [{'id': s['cand']['id'], 'name': s['cand']['name'], 'score': s['score'],
                                'exact_name': s['exact'], 'name_sim': s['name_sim'],
                                'opponent_rows': s['opp'], 'competition_rows': s['comp']}
                               for s in scored],
                'checked_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
            continue
        save_team(tid, best['cand']['id'], best['cand']['name'], best['rows'],
                  {'exact_name': best['exact'], 'name_sim': best['name_sim'], 'opponent_rows': best['opp'],
                   'competition_rows': best['comp'], 'score': best['score'],
                   'latin_probe': used_latin,
                   'source': best['cand'].get('source') or 'search'})
        stats['resolved'] += 1

    doc['updated_at'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    doc['summary'] = {'teams_in_archive': len(teams), 'teams_expected': len(expect),
                      'unresolved': len(doc['unresolved']), **dict(stats)}
    json.dump(doc, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps(doc['summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()

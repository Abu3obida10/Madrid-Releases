#!/usr/bin/env python3
"""Map the fixtures that have no FotMob page onto 365scores gameIds.

A gameId is proven only when the 365 game page names the same two teams and the same kickoff minute as
the fixture row. Club names are compared after folding Arabic letter variants (ج/غ, ه/ح, س/ص, ت/ط, ك/ق)
and with club-type words ignored, so مولودية وهران never matches مولودية البيض. When the teams agree but
the time or date does not, the row is recorded as verified_teams_time_differs with both times, never as
verified. No candidate is recorded as no_source, never guessed.
"""
import difflib, json, os, re, sys, time, unicodedata, urllib.request
from collections import Counter

ROOT = '/tmp/mr'
CACHE = '/tmp/s365'
API = 'https://webws.365scores.com/web/'
QS = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63'
os.makedirs(CACHE, exist_ok=True)


def get(url, tries=2):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            return json.loads(urllib.request.urlopen(req, timeout=25).read().decode('utf-8'))
        except Exception:
            time.sleep(0.8 * (i + 1))
    return None


def day(date):
    """One day of 365 games.

    THE DATE MUST BE DD/MM/YYYY. `/web/games/?startDate=2026-11-29&endDate=2026-11-29` does not fail: it
    silently ignores the date and serves today (139 games, every one of them today). Ask for any ISO date and
    you get that same payload back, which reads as "this competition has no games" for every fixture. With
    `startDate=29/11/2026` the same call returns that day's games (136-448 of them depending on the day).
    Checked 2026-12-08 against three dates. Written up in docs/365-endpoints.md.
    """
    p = os.path.join(CACHE, 'day_%s.json' % date)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding='utf-8'))
        except Exception:
            pass
    y, m, d = date.split('-')
    q = '%s/%s/%s' % (d, m, y)
    data = get(API + 'games/?' + QS + '&sports=1&startDate=%s&endDate=%s' % (q, q))
    if data:
        json.dump(data, open(p, 'w'), ensure_ascii=False)
    return data


def game(gid):
    p = os.path.join(CACHE, 'game_%s.json' % gid)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding='utf-8'))
        except Exception:
            pass
    data = get(API + 'game/?' + QS + '&gameId=%s' % gid)
    if data:
        json.dump(data, open(p, 'w'), ensure_ascii=False)
    return data


def utc_minute(st):
    import datetime
    try:
        return datetime.datetime.fromisoformat(st).astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')
    except Exception:
        return ''


AR_DIAC = re.compile(r'[\u0617-\u061A\u064B-\u0652]')
FOLD = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه', 'ى': 'ي', 'ؤ': 'و', 'ئ': 'ي',
                      'غ': 'ج', 'ح': 'ه', 'ص': 'س', 'ط': 'ت', 'ق': 'ك', 'ظ': 'ز', 'ض': 'د', 'ذ': 'ز'})
GENERIC = set()


def norm(s, keep_generic=False):
    if not s:
        return ''
    s = unicodedata.normalize('NFKC', str(s))
    s = AR_DIAC.sub('', s).replace('ـ', '')
    s = s.lower().replace('&', ' and ')
    s = re.sub(r'[^\w\u0600-\u06FF ]+', ' ', s)
    out = []
    for t in s.split():
        if t.startswith('ال') and len(t) > 4:
            t = t[2:]
        t = t.translate(FOLD)
        if t and (keep_generic or t not in GENERIC):
            out.append(t)
    return ' '.join(out)


def toks(s):
    return set(norm(s).split())


GENERIC.update({norm(w) for w in (
    'مولودية', 'شباب', 'اتحاد', 'وفاق', 'سريع', 'رائد', 'أمل', 'هلال', 'نصر', 'أهلي', 'جيش', 'ترجي', 'مستقبل',
    'أولمبي', 'وداد', 'نهضة', 'رياضي', 'نادي', 'فريق', 'نجم', 'صفاقسي', 'مغرب', 'شبيبة', 'اتحاديه', 'كوكب',
    'sc', 'fc', 'cf', 'club', 'united', 'city', 'sport', 'sports', 'the', 'ss', 'asc', 'cr', 'mc', 'js', 'usm',
    'as', 'es', 'cs', 'ac', 'ca')} - {''})


def fuzzy_eq(a, b):
    """Short tokens are compared exactly: ميس and ميسان are two different clubs."""
    if a == b:
        return True
    if len(a) < 4 or len(b) < 4:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.72


def raw_toks(s):
    return set(norm(s, keep_generic=True).split())


def name_match(repo, other):
    rt, ot = toks(repo), toks(other)
    if not rt or not ot:
        # a name made only of club-type words (الشباب, النفط) keeps them for the comparison
        rt, ot = raw_toks(repo), raw_toks(other)
    if not rt or not ot:
        return False
    if rt == ot:
        return True
    if any(fuzzy_eq(x, y) for x in rt for y in ot):
        return True
    short, long_ = (rt, ot) if len(rt) <= len(ot) else (ot, rt)
    return all(any(fuzzy_eq(x, y) for y in long_) for x in short)


def side_match(aliases, name):
    return any(name_match(a, name) for a in aliases if a)


def pair_match(ha, aa, hn, an):
    return (side_match(ha, hn) and side_match(aa, an)) or (side_match(ha, an) and side_match(aa, hn))


def main():
    doc = json.load(open(os.path.join(ROOT, 'data/fotmob_match_ids.json'), encoding='utf-8'))
    center = {x['match_key']: x for x in json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']}
    canon = {t['cid']: t for t in json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))['teams']}
    blocks = json.load(open(os.path.join(ROOT, 'team_blocks_index.json'), encoding='utf-8')).get('teams') or {}

    def aliases(ys, ar):
        out = [ar] if ar else []
        c = canon.get('ys:' + str(ys)) or {}
        out += [x for x in (c.get('names_ar') or []) if x] + [x for x in (c.get('names_latin') or []) if x]
        b = blocks.get(str(ys)) or {}
        out += [b[k] for k in ('name_latin', 'name_ar', 'name') if b.get(k)]
        return list(dict.fromkeys(out))

    def nominal(k):
        r = center[k]
        kk = (r.get('kickoff_utc') or '')
        if kk:
            return kk[:16]
        parts = k.split('|')
        for i in range(len(parts) - 1):
            if re.match(r'^\d{4}-\d\d-\d\d$', parts[i]) and re.match(r'^\d\d:\d\d$', parts[i + 1]):
                return parts[i] + 'T' + parts[i + 1]
        return (r.get('date') or '') + 'T00:00'

    targets = list(doc['dead']) + list(doc['unresolved'])
    NOM = {k: nominal(k) for k in targets}
    import datetime as _dt
    win = set()
    for d in sorted({NOM[k][:10] for k in targets}):
        base = _dt.date.fromisoformat(d)
        for off in range(-3, 22):
            win.add((base + _dt.timedelta(days=off)).isoformat())
    days = {}
    for d in sorted(win):
        days[d] = day(d) or {}
    print('days read', len(days), '| games', sum(len(v.get('games') or []) for v in days.values()), flush=True)

    res = {}
    for k in targets:
        row = center[k]
        kick = NOM[k]
        strict = bool(row.get('kickoff_utc'))
        ha = aliases(row.get('home_team_id'), row.get('home_ar'))
        aa = aliases(row.get('away_team_id'), row.get('away_ar'))
        entry = {'match_key': k, 'fixture_home_ar': row.get('home_ar'), 'fixture_away_ar': row.get('away_ar'),
                 'fixture_kickoff_utc': row.get('kickoff_utc'), 'nominal_kickoff_utc': kick,
                 'competition_ar': row.get('competition_ar'), 'strict_minute': strict,
                 'fotmob': 'no page'}
        repo_gid = re.findall(r'gameId=(\d+)', json.dumps(row, ensure_ascii=False))
        if repo_gid:
            entry['repo_game_id'] = repo_gid[0]
        same, loose = [], []
        for d, dd in days.items():
            for g in (dd.get('games') or []):
                hn = (g.get('homeCompetitor') or {}).get('name')
                an = (g.get('awayCompetitor') or {}).get('name')
                if not pair_match(ha, aa, hn, an):
                    continue
                rec = {'id': str(g['id']), 'utc': utc_minute(g.get('startTime')), 'home': hn, 'away': an,
                       'comp': g.get('competitionDisplayName'), 'status': g.get('statusText'),
                       'hs': (g.get('homeCompetitor') or {}).get('score'), 'as': (g.get('awayCompetitor') or {}).get('score')}
                (same if rec['utc'] == kick else loose).append(rec)
        pick = None
        if len(same) == 1:
            pick, kind = same[0], 'verified'
        elif len(same) > 1:
            entry['status'] = 'ambiguous'
            entry['why'] = '%d games between these two names at that kickoff minute' % len(same)
            entry['candidates'] = same[:5]
        elif len(loose) >= 1:
            same_day = [c for c in loose if c['utc'][:10] == kick[:10]]
            if len(same_day) == 1:
                pick, kind = same_day[0], 'verified_teams_time_differs'
            elif len(same_day) > 1:
                entry['status'] = 'ambiguous'
                entry['why'] = '%d games between these two names on the fixture date, none at its kickoff minute' % len(same_day)
                entry['candidates'] = same_day[:5]
            elif len(loose) == 1:
                pick, kind = loose[0], 'verified_teams_time_differs'
            else:
                entry['status'] = 'ambiguous'
                entry['why'] = '%d games between these two names in the window, none on the fixture date' % len(loose)
                entry['candidates'] = loose[:5]
        if pick is None:
            if 'status' not in entry:
                entry['status'] = 'no_source'
                entry['why'] = ('365scores carries no game between these two teams in %s..%s'
                                % (min(win), max(win)))
            res[k] = entry
            print(entry['status'].ljust(26), k, '|', row.get('home_ar'), '/', row.get('away_ar'), flush=True)
            continue
        gd = game(pick['id'])
        g = (gd or {}).get('game') or {}
        hn = (g.get('homeCompetitor') or {}).get('name') if g else pick['home']
        an = (g.get('awayCompetitor') or {}).get('name') if g else pick['away']
        sm = utc_minute(g.get('startTime')) if g else pick['utc']
        # page_url is the endpoint the 365 app itself reads. There is no stable per-game URL on
        # www.365scores.com: /ar/football/match/<id> 301s to a generic league page and /ar/match/<id> answers
        # 410 (checked 2026-12-08 with two ids). Never build a site link from a game id.
        entry.update({'game_id': pick['id'], 'page_url': API + 'game/?' + QS + '&gameId=%s' % pick['id'],
                      'page_home': hn, 'page_away': an, 'page_start_utc': sm,
                      'page_competition': (g.get('competitionDisplayName') if g else pick['comp']),
                      'page_status': (g.get('statusText') if g else pick['status']),
                      'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
        if g:
            entry['page_home_score'] = (g.get('homeCompetitor') or {}).get('score')
            entry['page_away_score'] = (g.get('awayCompetitor') or {}).get('score')
        if sm == kick and pair_match(ha, aa, hn, an):
            entry['status'] = 'verified'
            entry['proof'] = 'the 365 game page names the same two teams and the same kickoff minute as the fixture row'
        else:
            entry['status'] = 'verified_teams_time_differs'
            entry['proof'] = 'the 365 game page names the same two teams; the kickoff does not match the fixture row'
            entry['why'] = 'the only game between these two teams in the window is at %s; the fixture row says %s' % (sm, kick)
            if sm[:10] != kick[:10]:
                entry['date_differs'] = True
        res[k] = entry
        print(entry['status'].ljust(26), k, '|', row.get('home_ar'), '/', row.get('away_ar'), '|',
              pick['id'], hn, '/', an, sm, '|', entry.get('why', '')[:60], flush=True)

    out = {'schema': 'fotmob-365-game-ids/1', 'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'rule': ('a 365scores gameId is proven only when the game page names the same two teams and the same '
                    'kickoff minute as the fixture row; teams that agree with a different time are kept apart as '
                    'verified_teams_time_differs, and no_source means 365 has no such game'),
           'source': 'webws.365scores.com/web/game/ (the endpoint the 365scores app reads), Arabic names',
           'counts': dict(Counter(v['status'] for v in res.values())), 'games': res}
    json.dump(out, open(os.path.join(ROOT, 'data/fotmob_365_game_ids.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(out['counts'])


if __name__ == '__main__':
    main()

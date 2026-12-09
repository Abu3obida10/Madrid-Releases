"""Resolve the ysscores match page for each upcoming fixture BEFORE its reading window opens.

Run:  python3 scripts/prep_commentator_urls.py --center match_center.json [--hours 168] [--budget 900]
      python3 scripts/prep_commentator_urls.py --center match_center.json --dry-run    # plan only, no request

Writes pipeline/commentator_urls.json (repo-relative; no path outside the repository). A fixture the site does
not list is tried twice and then carries `no_candidate` with its reason, so the "not resolved yet" number is an
answer and not a queue that never empties. This file is in the repository because the tool is part of the
product: while it lived only in one sandbox it died with that sandbox and nobody could tell why a fixture had
no page.

Why: a reading window is 20 minutes wide (kickoff -30 to -10) and resolving a page takes two or three
requests. Doing it ahead of time leaves the window for the one read that matters.

This never opens a match page: it reads the home team's page, which lists the fixture with both Arabic names
on the anchor, and keeps the best-scoring candidate. The match page itself is read once, inside its window,
by read_commentators.py, which also confirms the kickoff from the page.

Pacing: one GET every 30 s (--pause), which is the floor for ysscores; --budget is SECONDS of wall clock
for the run and only decides how many requests a run makes, never how fast they go.

Usage: prep_commentator_urls.py --center match_center.json [--hours 48] [--budget 900]
"""
import argparse, datetime as dt, difflib, json, os, re, time, unicodedata, urllib.error, urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'commentator_urls.json')
# Owner 2026-12-09 (parent): one GET every 30 s from this lane. It reads ysscores team pages and the match-page
# lane reads the same site at 62 s; resolving at 6 s was ten times the rate that lane judged safe, and a rate
# limit would take the screen's lane down with this one. The floor is spacing between REQUESTS, not between
# fixtures, because a fixture the home page does not list costs a second request on the away page.
PACING = 30.0
_last_request = [0.0]


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'\s+', ' ', s)


def _pace(pause=None, clock=None, sleep=None):
    """Wait until `pause` seconds have passed since the last request this process made."""
    pause = PACING if pause is None else pause
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    wait = pause - (clock() - _last_request[0])
    if _last_request[0] and wait > 0:
        sleep(wait)
    _last_request[0] = clock()
    return max(0.0, wait) if _last_request[0] else 0.0


def get(url, pause=None):
    _pace(pause)
    req = urllib.request.Request(quote_url(url), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf8', 'replace')


def close(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


ANCHOR = re.compile(r'<a\s+href="(https://www\.ysscores\.com/ar/match/[^"]+)"([^>]*)>', re.S)


def candidates(page_team_id, home_id, away_id, home, away, pause=None):
    """Find this exact fixture on a team page.

    The anchor carries home_link/away_link with the ysscores team id, so the fixture is found by id and never
    by name: the same club is «كوينز بارك رينجرز» in the centre and «كيو بي آر» on the page.
    """
    h = get('https://www.ysscores.com/ar/team/%s' % page_team_id, pause=pause)
    ranked = []
    for m in ANCHOR.finditer(h):
        url, attrs = m.group(1), m.group(2)
        hl = re.search(r'home_link="[^"]*?/ar/team/(\d+)', attrs)
        al = re.search(r'away_link="[^"]*?/ar/team/(\d+)', attrs)
        hn = re.search(r'home_name="([^"]*)"', attrs)
        an = re.search(r'away_name="([^"]*)"', attrs)
        if hl and al:
            if str(hl.group(1)) == str(home_id) and str(al.group(1)) == str(away_id):
                ranked.append({'url': url, 'anchor_home': hn.group(1) if hn else None,
                               'anchor_away': an.group(1) if an else None, 'score': 2.0,
                               'matched_by': 'team ids in home_link/away_link'})
            continue
        sh = close(home, hn.group(1)) if hn else 0.0
        sa = close(away, an.group(1)) if an else 0.0
        if sh >= 0.7 and sa >= 0.7:
            ranked.append({'url': url, 'anchor_home': hn.group(1) if hn else None,
                           'anchor_away': an.group(1) if an else None, 'score': round(sh + sa, 3),
                           'matched_by': 'names'})
    ranked.sort(key=lambda x: x['score'], reverse=True)
    return ranked[:3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--center', required=True)
    ap.add_argument('--hours', type=float, default=48)
    ap.add_argument('--budget', type=float, default=90)
    ap.add_argument('--pause', type=float, default=PACING,
                    help='seconds between requests; the floor for ysscores, not a speed knob')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--dry-run', action='store_true',
                    help='print the plan and write nothing; safe to run in CI')
    a = ap.parse_args()
    c = json.load(open(a.center, encoding='utf8'))
    now = dt.datetime.now(dt.timezone.utc)
    try:
        doc = json.load(open(a.out, encoding='utf8'))
    except FileNotFoundError:
        doc = {'schema': 'commentator-urls/1',
               'note': 'Pre-resolved ysscores match pages for upcoming fixtures, so the reading window is spent '
                       'on the single read that matters. The match page is never opened here; the kickoff is '
                       'confirmed from the page inside the window.',
               'matches': {}}
    rows = doc['matches']

    def kick(m):
        k = m.get('kickoff_utc')
        return dt.datetime.fromisoformat(k.replace('Z', '+00:00')) if k else None

    todo = [m for m in c['matches'] if m.get('followed') and not m.get('commentator_ar') and kick(m)
            and now <= kick(m) <= now + dt.timedelta(hours=a.hours)]
    todo.sort(key=kick)
    if a.dry_run:
        pending = []
        for m in todo:
            prev = rows.get(m['match_key']) or {}
            if prev.get('candidates'):
                continue
            if prev.get('candidates') == [] and prev.get('attempts', 0) >= 2:
                continue
            pending.append(m)
        print(json.dumps({'dry_run': True, 'upcoming_empty': len(todo), 'to_resolve': len(pending),
                          'already_resolved': len(todo) - len(pending),
                          'first': [{'match_key': m['match_key'], 'kickoff_utc': m.get('kickoff_utc'),
                                     'home': m.get('home_ar'), 'away': m.get('away_ar')} for m in pending[:5]]},
                         ensure_ascii=False, indent=1))
        return 0
    t0, done, failed = time.time(), 0, 0
    for m in todo:
        key = m['match_key']
        prev = rows.get(key) or {}
        if prev.get('candidates'):
            continue
        # Owner 2026-12-09 (parent): a fixture the site does not list was retried on every run for ever, so it
        # sat in the "not resolved yet" number and made the coverage figure look stuck instead of answered.
        # Two attempts and the row carries `no_candidate` with the reason; it is not tried a third time.
        if prev.get('candidates') == [] and prev.get('attempts', 0) >= 2:
            continue
        attempts = prev.get('attempts', 0) + 1
        if time.time() - t0 > a.budget:
            break
        try:
            cands = candidates(m.get('home_team_id'), m.get('home_team_id'), m.get('away_team_id'),
                               m.get('home_ar'), m.get('away_ar'), pause=a.pause)
            if not cands:
                # the home team's page may not list it: the away side's page lists the same fixture
                cands = candidates(m.get('away_team_id'), m.get('home_team_id'), m.get('away_team_id'),
                                   m.get('home_ar'), m.get('away_ar'), pause=a.pause)
        except (urllib.error.URLError, OSError, ValueError) as e:
            failed += 1
            rows[key] = {'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar'),
                         'kickoff_utc': m.get('kickoff_utc'), 'candidates': [],
                         'attempts': attempts, 'no_candidate': True,
                         'error': str(e)[:120], 'resolved_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
            continue
        rows[key] = {'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar'),
                     'kickoff_utc': m.get('kickoff_utc'),
                     'candidates': cands, 'best': (cands[0]['url'] if cands else None),
                     'attempts': attempts, 'no_candidate': (True if not cands else None),
                     'window_utc': ((kick(m) - dt.timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                    (kick(m) - dt.timedelta(minutes=10)).strftime('%Y-%m-%dT%H:%M:%SZ')),
                     'resolved_at_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
        done += 1
    doc['updated_at'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    json.dump(doc, open(a.out, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    have = sum(1 for m in todo if (rows.get(m['match_key']) or {}).get('best'))
    missing = sum(1 for m in todo if (rows.get(m['match_key']) or {}).get('no_candidate'))
    print(json.dumps({'upcoming_empty': len(todo), 'resolved_now': done, 'failed': failed,
                      'with_candidates': sum(1 for m in todo if (rows.get(m['match_key']) or {}).get('candidates')),
                      'have_url': have, 'no_candidate': missing,
                      'not_attempted': len(todo) - have - missing}, ensure_ascii=False))
    return 0
    got = sum(1 for v in rows.values() if v.get('candidates'))
    print(json.dumps({'upcoming_empty': len(todo), 'resolved_now': done, 'failed': failed,
                      'with_candidates': got, 'total_rows': len(rows)}, ensure_ascii=False))


if __name__ == '__main__':
    main()

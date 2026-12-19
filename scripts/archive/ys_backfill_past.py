#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""One deliberate backfill of the past fixtures that carry no channel, from ysscores match pages.

Not part of the cycle and not a second writer: it reads `match_channels.json` to know which fixtures
to go after and writes `channel_ys_layer.json` only. The layer reaches the published file on the next
channels refresh, through the apply step that already exists.

Why it cannot just call ys_channel_layer.py --backfill: that mode resolves a fixture to a match page
through `ys_index()`, which is built from /ar/today_matches and /ar/tomorrow_matches. A fixture from
5 December has no id on either page, so every target would print "no ys fixture" and no page would be
read. The ids for past fixtures come from somewhere else: the home team's page, which lists the whole
season with `match_id` and both team names on every row.

Per fixture: one GET of the home team page (unless the layer already holds an id), one GET of the
match page. 62 s between every GET, the data owner's rule. A page that refuses or parses to nothing is
dropped with its reason and the run keeps going.

Usage:
  ys_backfill_past.py --run            the run
  ys_backfill_past.py --plan           what it would do, no network
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ys_channel_layer as yl  # noqa: E402
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

PUB = os.path.join(ROOT, 'match_channels.json')
LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
PROGRESS = os.path.join(ROOT, 'pipeline', 'ys_backfill_progress.json')
UA = yl.UA
BASE = yl.BASE
GAP = 62
TODAY = '2026-12-07'
EMPTY_STOP = 60      # pages read with nothing new: stop and report, do not spend the rest of the budget


def log(msg):
    line = '%s %s' % (dt.datetime.now(dt.timezone.utc).strftime('%H:%M:%SZ'), msg)
    print(line, flush=True)
    with open(PROGRESS + '.log', 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def pace():
    """Hold the 62 s gap to the source, counting the time since the last GET wherever it happened.

    The gap is between two requests to ysscores, not between two lines of this loop: when the run is
    resumed minutes later, the wait has already been served and sleeping again only wastes the budget.
    """
    prog = yl.load(PROGRESS, {}) or {}
    last = prog.get('last_get')
    if last:
        try:
            wait = GAP - (dt.datetime.now(dt.timezone.utc)
                          - dt.datetime.strptime(last, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
                          ).total_seconds()
        except ValueError:
            wait = 0
        if wait > 0:
            time.sleep(wait)
    prog = yl.load(PROGRESS, {}) or {}
    prog['last_get'] = yl.stamp()
    yl.write(PROGRESS, prog)


def fetch(url, gap=GAP):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=35) as r:
        return r.read().decode('utf-8', 'replace')


def team_page_matches(page):
    """[(match_id, home_name, away_name, date)] from a team page, date carried down from its title."""
    out = []
    cur = None
    for chunk in re.split(r'(?=<div class="matches-week-title|<a\s+href="https://www\.ysscores\.com/ar/match/)', page):
        d = re.search(r'<span class="date">[^<]*?(\d{1,2})-(\d{1,2})-(\d{4})</span>', chunk)
        if d:
            try:
                cur = dt.date(int(d.group(3)), int(d.group(2)), int(d.group(1)))
            except ValueError:
                cur = None
        m = re.search(r'<a\s+href="https://www\.ysscores\.com/ar/match/(\d+)/[^"]*"[\s\S]{0,900}?'
                      r'home_name="([^"]*)"\s+away_name="([^"]*)"[\s\S]{0,400}?'
                      r'home_link="https://www\.ysscores\.com/ar/team/(\d+)/[^"]*"[\s\S]{0,200}?'
                      r'away_link="https://www\.ysscores\.com/ar/team/(\d+)/', chunk)
        if m:
            out.append((m.group(1), m.group(2), m.group(3), cur, m.group(4), m.group(5)))
    return out


def resolve_id(row, gap=GAP):
    """(match_id, url, reason) for one fixture: the home team page, then the row that names our away side."""
    mk = row.get('match_key') or ''
    ids = re.findall(r'ys:(\d+)', mk)
    if len(ids) < 2:
        return None, None, 'no ysscores team ids in the match_key'
    home_id, away_id = ids[0], ids[1]
    url = '%s/ar/team/%s/x' % (BASE, home_id)
    try:
        page = fetch(url)
    except Exception as e:  # noqa: BLE001
        return None, None, 'team page failed: %s' % e
    cands = team_page_matches(page)
    away = yl.norm(row.get('away_name_ar') or row.get('away') or '')
    home = yl.norm(row.get('home_name_ar') or row.get('home') or '')
    want = row.get('date') or (row.get('kickoff_utc') or '')[:10]
    scored = []
    # The two team ids in the match_key are exact keys: two clubs can be spelled differently on two
    # pages, an id cannot. Names are the fallback, only for a page whose links carry no ids.
    by_id = [c for c in cands if c[5] == away_id or c[4] == home_id]
    if by_id:
        near = []
        for c in by_id:
            if not c[3] or not want:
                near.append(c)
                continue
            try:
                if abs((c[3] - dt.date.fromisoformat(want)).days) <= 3:
                    near.append(c)
            except ValueError:
                near.append(c)
        if len(near) == 1:
            return near[0][0], '%s/ar/match/%s/x' % (BASE, near[0][0]), None
    for mid, h, a, d, hid, aid in cands:
        s = yl.difflib.SequenceMatcher(None, away, yl.norm(a)).ratio()
        s2 = yl.difflib.SequenceMatcher(None, home, yl.norm(h)).ratio()
        if d and want:
            try:
                gap_days = abs((d - dt.date.fromisoformat(want)).days)
            except ValueError:
                gap_days = 99
            if gap_days > 3:
                continue
        scored.append((min(s, s2), mid, h, a, d))
    if not scored:
        return None, None, 'no row on the home team page within 3 days of %s' % want
    scored.sort(key=lambda x: -x[0])
    best = scored[0]
    if best[0] < 0.80:
        return None, None, 'no row on the home team page names %s - %s (best %.2f)' % (
            row.get('home_name_ar'), row.get('away_name_ar'), best[0])
    if len(scored) > 1 and best[0] - scored[1][0] < 0.05:
        return None, None, 'ambiguous on the home team page (%.2f vs %.2f)' % (best[0], scored[1][0])
    return best[1], '%s/ar/match/%s/x' % (BASE, best[1]), None


def main():
    run = '--run' in sys.argv
    pub = yl.load(PUB, None)
    layer = yl.load(LAYER, {'schema': 1, 'matches': []})
    if not pub:
        sys.exit('match_channels.json not found')
    have = {r.get('match_key'): r for r in layer.get('matches') or []}
    before = len(have)
    targets = [m for m in pub['matches']
               if (m.get('date') or '') < TODAY and not yl.has_channel(m)]
    targets.sort(key=lambda m: (m.get('kickoff_utc') or '', m.get('match_key') or ''), reverse=True)
    # resume: every page attempted is written down as it is read, so a run that is cut short continues
    # where it stopped instead of re-reading the same pages
    prog = yl.load(PROGRESS, {}) or {}
    attempted = set(prog.get('attempted') or [])
    if attempted:
        targets = [m for m in targets if m.get('match_key') not in attempted]
        log('resuming: %d already attempted, %d left' % (len(attempted), len(targets)))
    cap = None
    for i, a in enumerate(sys.argv):
        if a == '--max-pages' and i + 1 < len(sys.argv):
            cap = int(sys.argv[i + 1])
    log('targets: %d past fixtures with no channel; layer holds %d rows before' % (len(targets), before))
    if not run:
        for m in targets[:10]:
            print(m.get('date'), m.get('match_key'), m.get('home_name_ar'), '-', m.get('away_name_ar'))
        print('... %d total' % len(targets))
        return 0

    stats = {'targets': len(targets), 'pages': 0, 'team_pages': 0, 'match_pages': 0, 'filled': 0,
             'refused': 0, 'empty': 0, 'stated_none': 0, 'already': 0, 'stopped': None,
             'attempted': sorted(attempted)}
    refusals = []
    new_rows = 0
    for i, row in enumerate(targets, 1):
        if cap is not None and stats['match_pages'] >= cap:
            stats['stopped'] = 'page cap %d reached' % cap
            log(stats['stopped'])
            break
        key = row.get('match_key')
        prev = have.get(key)
        mid = (prev or {}).get('ys_match_id')
        url = (prev or {}).get('url')
        reason = None
        if not mid:
            pace()
            mid, url, reason = resolve_id(row)
            stats['pages'] += 1
            stats['team_pages'] += 1
        if not mid:
            stats['refused'] += 1
            attempted.add(key)
            yl.write(PROGRESS, {'attempted': sorted(attempted), 'updated': yl.stamp(),
                                'last_get': (yl.load(PROGRESS, {}) or {}).get('last_get')})
            refusals.append({'match_key': key, 'fixture': '%s - %s' % (row.get('home_name_ar'), row.get('away_name_ar')),
                             'reason': reason})
            log('[%d/%d] REFUSED %s - %s: %s' % (i, len(targets), row.get('home_name_ar'), row.get('away_name_ar'), reason))
            continue
        pace()
        try:
            page = fetch(url)
        except Exception as e:  # noqa: BLE001
            stats['pages'] += 1
            stats['refused'] += 1
            refusals.append({'match_key': key, 'fixture': '%s - %s' % (row.get('home_name_ar'), row.get('away_name_ar')),
                             'reason': 'match page failed: %s' % e})
            log('[%d/%d] REFUSED %s: %s' % (i, len(targets), key, e))
            continue
        stats['pages'] += 1
        stats['match_pages'] += 1
        info = yl.extract(page)
        rec = {'match_key': key, 'ys_match_id': mid, 'url': url,
               'home': row.get('home_name_ar') or row.get('home'),
               'away': row.get('away_name_ar') or row.get('away'),
               'competition': row.get('competition'), 'competition_ar': row.get('competition'), 'kickoff_utc': row.get('kickoff_utc'),
               'fetched_at': yl.stamp(), 'source': 'ysscores', 'match_score': 1.0,
               'home_away_swapped': False}
        rec.update(info)
        sc, rg = yl.scope_of(info.get('channel'), row.get('competition'))
        rec['broadcast_scope'], rec['region'] = sc, rg
        rec['channel_state'] = 'listed' if info.get('channel') else 'not_listed'
        if not info.get('channel'):
            # A page that names no broadcaster is a source stating there is none, not a blank we never
            # filled: the row keeps the page URL and the read time, so the count of these is a fact about
            # the source rather than a hole in our data.
            rec['channel_note'] = 'page names no broadcaster (read %s)' % rec['fetched_at']
            rec['channel_none_source'] = url
        if key not in have:
            new_rows += 1
        have[key] = rec
        attempted.add(key)
        prog = yl.load(PROGRESS, {}) or {}
        prog.update({'attempted': sorted(attempted), 'updated': yl.stamp()})
        yl.write(PROGRESS, prog)
        if info.get('channel'):
            stats['filled'] += 1
            log('[%d/%d] FILLED %s - %s: %s / %s' % (i, len(targets), row.get('home_name_ar'),
                                                    row.get('away_name_ar'), info.get('channel'), info.get('commentator')))
        else:
            stats['empty'] += 1
            stats['stated_none'] += 1
            log('[%d/%d] source states no broadcaster: %s - %s' % (i, len(targets), row.get('home_name_ar'),
                                                                   row.get('away_name_ar')))
        if stats['match_pages'] >= EMPTY_STOP and stats['filled'] == 0:
            stats['stopped'] = 'stopped at %d match pages with nothing filled' % stats['match_pages']
            log(stats['stopped'])
            break

    rows = sorted(have.values(), key=lambda r: (r.get('kickoff_utc') or '', r.get('match_key') or ''))
    layer['matches'] = rows
    layer['schema'] = 1
    layer['updated'] = yl.stamp()
    layer['source'] = 'ysscores match pages (/ar/match/<id>/x), "معلومات اللقاء" block'
    layer['counts'] = {'rows': len(rows), 'with_channel': sum(1 for r in rows if r.get('channel')),
                       'with_commentator': sum(1 for r in rows if r.get('commentator'))}
    yl.write(LAYER, layer)
    stats['layer_before'] = before
    stats['layer_after'] = len(rows)
    stats['new_rows'] = new_rows
    stats['refusals'] = refusals
    prev = yl.load(PROGRESS, {}) or {}
    cum = prev.get('cum') or {'pages': 0, 'filled': 0, 'stated_none': 0, 'refused': 0, 'refusals_all': []}
    cum['pages'] += stats['pages']
    cum['filled'] += stats['filled']
    cum['stated_none'] += stats['stated_none']
    cum['refused'] += len(refusals)
    cum['refusals_all'] = (cum.get('refusals_all') or []) + refusals
    stats['cum'] = cum
    stats['attempted'] = sorted(attempted)
    stats['finished_at'] = yl.stamp()
    stats['last_get'] = (yl.load(PROGRESS, {}) or {}).get('last_get')
    yl.write(PROGRESS, stats)
    log('done: %d pages (%d team, %d match), %d filled, %d empty, %d refused, layer %d -> %d rows'
        % (stats['pages'], stats['team_pages'], stats['match_pages'], stats['filled'], stats['empty'],
           stats['refused'], before, len(rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

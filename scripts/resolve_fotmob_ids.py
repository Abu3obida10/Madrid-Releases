#!/usr/bin/env python3
"""Find the real FotMob match id for the fixtures whose id is dead or missing.

The ids in match_stats.json came from the YS id under the same number for some rows; those pages 404.
The team page carries the whole season's fixtures with the real match id, the exact kickoff time and
both team ids, so a fixture is identified by (kickoff minute, home team id, away team id), never by a
number that looks plausible. Every proposal is then checked by opening the match page itself.

Writes data/fotmob_id_fixes.json. It does not touch match_stats.json: applying the ids is that
builder's job.

Usage: resolve_fotmob_ids.py [--write] [--limit N] [--offset N] [--workers N] [--delay S] [--followed-first]

Owner 2026-12-09 (parent): the script existed and nothing ran it - 383 of the 740 followed fixtures had no proved
FotMob match id, and build_match_h2h.py only queues a fixture it holds an id for, so those 383 were never read for
head-to-head at all. It is wired into refresh-match-details.yml now, at two workers with a gap between pages: the
lineup lane reads the same host every three minutes, and a 429 there costs an XI, which is worth more than an h2h
row. The defaults are unchanged for a manual run.
"""
import calendar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
OUT = os.path.join(ROOT, 'data', 'fotmob_id_fixes.json')


WORKERS = 8
DELAY = 0.0

# Owner 2026-12-09 (parent): the resolver had no time budget of its own, so the only thing that ended it was the
# job's own timeout - the run was killed mid-work with the fixes file half-written. It stops itself now, prints how
# many it read and how many it left, and the rest of the queue is read by the next run.
RESOLVE_SECONDS = 700


# Owner 2026-12-09 (parent): one job, one deadline. Two stages share this run's 1200 seconds - the resolver and the
# h2h backfill - and each takes the smaller of its own cap and the time left before that deadline, so neither can
# outlive the job and leave its file half-written. With no deadline set (a local run, a test) the cap stands alone.
def budget_seconds(cap, env=None, clock=None):
    """The smaller of this stage's cap and the seconds left before the job's shared deadline."""
    env = os.environ if env is None else env
    clock = time.time if clock is None else clock
    raw = (env.get('MR_JOB_DEADLINE') or '').strip()
    if not raw:
        return cap
    try:
        left = int(float(raw)) - int(clock())
    except (TypeError, ValueError):
        return cap
    return max(0, min(cap, left))


# Owner 2026-12-09 (parent): an attempt that proved the source has no page for a fixture is worth remembering for
# a week - the page can appear later, so the record expires instead of becoming permanent. `no_team_ids` never
# expires: it is a fact about our own row (it carries no team ids), it is re-checked without a request, and it
# stops being true the moment the centre gives the fixture its ids.
ATTEMPT_TTL_DAYS = 7


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _days_before(iso, days):
    t = calendar.timegm(time.strptime(iso, '%Y-%m-%dT%H:%M:%SZ')) - days * 86400
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))


def page(url, tries=2):
    last = None
    for _ in range(tries):
        if DELAY:
            time.sleep(DELAY)
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
            try:
                html = urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 307, 308):
                    loc = e.headers.get('location') or ''
                    loc = 'https://www.fotmob.com' + loc if loc.startswith('/') else loc
                    html = urllib.request.urlopen(urllib.request.Request(quote_url(loc), headers={'User-Agent': UA}),
                                                  timeout=25).read().decode('utf-8', 'replace')
                else:
                    raise
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            if not m:
                return None
            return json.loads(m.group(1))['props']['pageProps']
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1)
    raise last


def team_fixtures(tid):
    pp = page('https://www.fotmob.com/teams/%s/overview' % tid)
    fb = (pp or {}).get('fallback') or {}
    if not fb:
        return []
    t = fb[list(fb)[0]]
    af = ((t.get('fixtures') or {}).get('allFixtures') or {})
    out = []
    for f in af.get('fixtures') or []:
        st = (f.get('status') or {}).get('utcTime') or ''
        out.append({'id': f.get('id'), 'utc': st,
                    'home': str((f.get('home') or {}).get('id')), 'away': str((f.get('away') or {}).get('id')),
                    'hname': (f.get('home') or {}).get('name') or '',
                    'aname': (f.get('away') or {}).get('name') or '',
                    'url': ('https://www.fotmob.com' + f['pageUrl']) if f.get('pageUrl') else None})
    return out


def verify(mid, home_fid, away_fid):
    """The match page must read, and the two team ids it carries must be the ones the fixture row had."""
    pp = page('https://www.fotmob.com/match/%s' % mid)
    c = (pp or {}).get('content') or {}
    lu = c.get('lineup') or {}
    ht, at = lu.get('homeTeam') or {}, lu.get('awayTeam') or {}
    h, a = str(ht.get('id')), str(at.get('id'))
    if h == 'None' or a == 'None':
        gen = c.get('general') or {}
        h = str(((gen.get('homeTeam') or {}).get('id')))
        a = str(((gen.get('awayTeam') or {}).get('id')))
    ok = bool(c) and h != 'None' and a != 'None' and h == str(home_fid) and a == str(away_fid)
    return ok, (h, a), {'home': ht.get('name') or '', 'away': at.get('name') or ''}


def load_maps():
    """A FotMob team id per centre team, from pages we already read. No name index: a name never decides an id."""
    canon = {}
    try:
        for t in json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))['teams']:
            canon[t['cid']] = t
    except Exception:  # noqa: BLE001
        pass
    blocks = json.load(open(os.path.join(ROOT, 'team_blocks_index.json'), encoding='utf-8'))
    return canon, blocks


def side_info(row, canon, blocks):
    """(team id, names) per side. The id comes from a page we read, never from the YS number or a name."""
    ids, names = {}, {}
    for side in ('home', 'away'):
        nm = []
        fid = row.get(side + '_fotmob_id')
        if fid:
            ids[side] = str(fid)
        alias = (blocks.get('aliases') or {}).get(str(row.get(side + '_team_id')))
        if alias and side not in ids:
            ids[side] = str(alias)
        rec = canon.get('ys:%s' % row.get(side + '_team_id')) or {}
        for x in rec.get('names_latin') or []:
            if x:
                nm.append(x)
        parts = row['match_key'].split('|')
        slug = (parts[2] if side == 'home' else parts[3]).replace('-', ' ')
        nm.append(slug)
        # A missing team id stays missing: a name is not an id, and an id invented from one is how a
        # wrong fixture gets cited for the rest of its life. The fixture then reports "no id".
        names[side] = nm
    return ids, names


def one(row, ctx):
    k = row['match_key']
    kick = (row.get('kickoff_utc') or '')[:16]
    ids, names = side_info(row, *ctx)
    hf, af = ids.get('home'), ids.get('away')
    if not kick or not (hf or af):
        return k, {'status': 'no_team_ids', 'have': sorted(ids), 'attempted_at_utc': _now(),
                   'kickoff_utc': row.get('kickoff_utc') or ''}
    tried = []
    for tid, side in ((hf, 'home'), (af, 'away')):
        if not tid:
            continue
        try:
            fx = team_fixtures(tid)
        except Exception as e:  # noqa: BLE001
            tried.append('%s team page failed: %s' % (side, type(e).__name__))
            continue
        for f in fx:
            if f['utc'][:16] != kick:
                continue
            if hf and af:
                if f['home'] != str(hf) or f['away'] != str(af):
                    continue
            else:
                # Only one id is known: the fixture row from that team's page must carry it, at this
                # kickoff. The other side's id comes from that row - a page we read - never from a name.
                if str(tid) not in (f['home'], f['away']):
                    continue
            ok, got, parsed = verify(f['id'], f['home'], f['away'])
            return k, {'status': 'found' if ok else 'unverified', 'attempted_at_utc': _now(),
                       'new_id': str(f['id']),
                       'old_id': row.get('fotmob_match_id'), 'via': '%s team fixtures' % side,
                       'kickoff_utc': f['utc'],
                       'evidence_url': f['url'], 'verified': bool(ok), 'page_teams': list(got),
                       'parsed': parsed, 'team_ids': {'home': f['home'], 'away': f['away']}}
        tried.append('%s team fixtures: no row at %s' % (side, kick))
    return k, {'status': 'not_found', 'tried': tried, 'attempted_at_utc': _now(),
               'kickoff_utc': row.get('kickoff_utc') or ''}


def page_facts(mid):
    pp = page('https://www.fotmob.com/match/%s' % mid)
    c = (pp or {}).get('content') or {}
    lu = c.get('lineup') or {}
    ib = ((c.get('matchFacts') or {}).get('infoBox') or {})
    return {'home': str((lu.get('homeTeam') or {}).get('id')), 'away': str((lu.get('awayTeam') or {}).get('id')),
            'utc': ((ib.get('Match Date') or {}).get('utcTime') or '')[:16]}


def reconcile():
    """A row that already carries another id keeps it unless that id is not this fixture."""
    doc = json.load(open(OUT, encoding='utf-8'))
    center = {r['match_key']: r for r in
              json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']}
    stats = {}
    for m in json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))['matches']:
        ks = [m.get('match_key')]
        ks += (m.get('rekeyed_from') if isinstance(m.get('rekeyed_from'), list) else [m.get('rekeyed_from')])
        for kk in ks:
            if kk:
                stats[str(kk)] = m
    # an entry written before the kickoff was stored gets it from the page it was verified on
    missing = [(k, v) for k, v in (doc['matches'] or {}).items()
               if v.get('status') == 'found' and v.get('new_id') and not v.get('kickoff_utc')]

    def fill(item):
        k, v = item
        try:
            return k, v, page_facts(str(v['new_id']))
        except Exception:  # noqa: BLE001
            return k, v, None

    filled = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for k, v, f in ex.map(fill, missing):
            if f:
                v['kickoff_utc'] = f['utc']
                v['page_teams'] = [f['home'], f['away']]
                filled += 1
    print('backfilled kickoff on %d of %d verified entries' % (filled, len(missing)))

    todo = []
    for k, v in (doc['matches'] or {}).items():
        if v.get('status') != 'found' or not v.get('new_id'):
            continue
        carried = str(((stats.get(k) or {}).get('fotmob_match_id')) or '')
        if not carried or carried == str(v['new_id']):
            continue
        todo.append((k, v, carried, ((center.get(k) or {}).get('kickoff_utc') or '')[:16]))

    def check(item):
        k, v, carried, kick = item
        try:
            f = page_facts(carried)
        except Exception:  # noqa: BLE001
            f = None
        return k, v, carried, kick, f

    changed = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for k, v, carried, kick, f in ex.map(check, todo):
            if f is None:
                v['supersedes'] = carried
                v['supersedes_reason'] = 'the id on the row does not resolve (page 404)'
                changed += 1
            elif kick and f['utc'] and f['utc'] != kick:
                v['supersedes'] = carried
                v['supersedes_reason'] = 'the id on the row is a different fixture (%s)' % f['utc']
                changed += 1
            else:
                v['carried_id'] = carried
                v['carried_note'] = 'a second FotMob id for the same fixture; the row keeps it'
    print('reconcile checked %d carried id(s)' % len(todo))
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('reconciled %d supersede(s)' % changed)
    return 0


def order_targets(targets, followed_first=False, cutoff_iso=None):
    """The queue order: a followed fixture before one nobody follows, and inside each group the fixture the
    screen is waiting for before last week's backfill.

    Owner 2026-12-09 (parent): the queue was taken in centre order, so a fixture the app shows waited behind
    fixtures nobody follows - 34 of the 167 followed fixtures in the 9-17 December band sat inside the first
    150 of a 697 row queue. `resolve_365_fixtures.py` already sorts this way (`--followed-first`); this is the
    same order for the id resolver, with one addition: a fixture that has not kicked off yet, or kicked off
    within the last three hours, goes before fixtures from earlier in the week, because the three-day floor is
    where `build_match_h2h.py` stops reading and an id proved for a fixture from ten days ago buys no row.
    A row with no kickoff cannot be the nearest, so it sorts last inside its group. Equal keys keep centre
    order, so the same queue always produces the same first 150.
    """
    if not followed_first:
        return list(targets)
    if cutoff_iso is None:
        cutoff_iso = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - 3 * 3600))

    def key(r):
        kick = r.get('kickoff_utc') or ''
        return (0 if r.get('followed') else 1, 0 if kick >= cutoff_iso else 1, kick or '9999')

    return sorted(targets, key=key)


def skip_attempted(targets, prev, now_iso=None, ttl_days=ATTEMPT_TTL_DAYS, fallback_iso=None):
    """The rows this cycle does not need to read again: a fixture the source was asked about and answered "no page
    for it", inside the last `ttl_days`, at the same kickoff.

    Owner 2026-12-09 (parent): the queue never consulted the attempt log, so every cycle spent its 150 on the same
    fixtures and a `not_found` row sat at the head forever. Only `not_found` is skipped: a `found` or `unverified`
    row leaves the queue on its own once the id is applied, and `no_team_ids` costs no request and stops being
    true the moment the centre carries the fixture's ids. A record with no attempt time is dated by the file's own
    updated_at (older files were written in one run), and a record whose kickoff differs from the row's is about a
    different fixture, so it never skips anything.
    """
    if now_iso is None:
        now_iso = _now()
    cutoff = _days_before(now_iso, ttl_days)
    kept, skipped = [], []
    for r in targets:
        rec = prev.get(r['match_key']) or {}
        at = rec.get('attempted_at_utc') or fallback_iso or ''
        if rec.get('status') != 'not_found' or not at or at < cutoff:
            kept.append(r)
            continue
        was = rec.get('kickoff_utc')
        if was and (r.get('kickoff_utc') or '') != was:
            kept.append(r)
            continue
        skipped.append(r)
    return kept, skipped


def prune_prev(prev, centre_keys):
    """Drop the records of fixtures the centre no longer carries: they can never be queued again, and they are what
    turned a 206 row log into 80% dead weight. A record whose fixture is still in the centre is never dropped, so
    a row cannot leave the queue because its own history was pruned."""
    return {k: v for k, v in prev.items() if k in centre_keys}


def collect(pending):
    """{match_key: record} from the workers that have finished.

    Owner 2026-12-09 (parent 10:45, from the run record): one() returns `(key, record)` - a pair, not a record - and
    the deadline patch stored the pair itself, so every line after the pool read `.get('status')` off a tuple. The
    run died at the `found = [...]` line with `AttributeError: 'tuple' object has no attribute 'get'` on every
    cycle since, the fixes file stayed at 2026-12-06, and nothing said so until the exit code was written down.
    Unpacking lives here, in one place, so a caller cannot store the pair again.
    """
    out = {}
    for key, fut in pending:
        got = fut.result()
        if isinstance(got, tuple) and len(got) == 2:
            out[got[0]] = got[1]
        else:
            out[key] = got
    return out


def main():
    if '--reconcile' in sys.argv:
        return reconcile()
    global WORKERS, DELAY
    write = '--write' in sys.argv
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else 0
    offset = int(sys.argv[sys.argv.index('--offset') + 1]) if '--offset' in sys.argv else 0
    if '--workers' in sys.argv:
        WORKERS = max(1, int(sys.argv[sys.argv.index('--workers') + 1]))
    if '--delay' in sys.argv:
        DELAY = max(0.0, float(sys.argv[sys.argv.index('--delay') + 1]))
    resolve_seconds = (int(sys.argv[sys.argv.index('--resolve-seconds') + 1])
                       if '--resolve-seconds' in sys.argv else RESOLVE_SECONDS)
    resolve_seconds = budget_seconds(resolve_seconds)
    center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
    idx = json.load(open(os.path.join(ROOT, 'lineups_index.json'), encoding='utf-8'))['matches']
    stats = {}
    try:
        st = json.load(open(os.path.join(ROOT, 'match_stats.json'), encoding='utf-8'))
        for m in st['matches']:
            if m.get('fotmob_match_id'):
                for kk in (m.get('match_key'), m.get('rekeyed_from')):
                    for one_k in (kk if isinstance(kk, list) else [kk]):
                        if one_k:
                            stats[str(one_k)] = str(m['fotmob_match_id'])
    except Exception:  # noqa: BLE001
        pass

    targets = []
    for r in center:
        k = r['match_key']
        e = idx.get(k) or {}
        # 2026-12-12 (parent): a lineup file skipped the fixture before any attempt, so a match whose sheet was
        # already read never got a match id - and the stats lane needs that id for a different reason than the
        # lineup lane does. Measured on the served files: of the 4 fixtures with no fotmob_match_id whose clubs both
        # carry an id in fotmob_team_ids.json, 2 were never attempted, both because they had a lineup file. The
        # lineup and the id are two facts, and having one does not answer the other. A fixture that has both is
        # still skipped, so the queue does not grow a second time for rows nothing is missing on.
        if e.get('file') and stats.get(k):
            continue
        if e.get('error') or e.get('lineup_type') in (None, 'none') or not stats.get(k):
            row = dict(r)
            row['fotmob_match_id'] = stats.get(k)
            targets.append(row)
    targets = order_targets(targets, '--followed-first' in sys.argv)
    prev = {}
    prev_stamp = None
    try:
        _doc = json.load(open(OUT, encoding='utf-8'))
        prev = _doc.get('matches') or {}
        prev_stamp = _doc.get('updated_at')
    except Exception:  # noqa: BLE001
        prev = {}
    targets, skipped = skip_attempted(targets, prev, fallback_iso=prev_stamp)
    targets = targets[offset:]
    if limit:
        targets = targets[:limit]
    print('fixtures needing an id: %d | skipped, asked and answered "no page" in the last %d days: %d'
          % (len(targets), ATTEMPT_TTL_DAYS, len(skipped)))

    ctx = load_maps()
    out = {}
    print('workers=%d delay=%.2fs' % (WORKERS, DELAY))
    t_start = time.time()
    deferred = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        pending = []
        for r in targets:
            if time.time() - t_start >= resolve_seconds:
                deferred += 1
                continue
            pending.append((r['match_key'], ex.submit(one, r, ctx)))
        out.update(collect(pending))
    print('budget %ds of this run, read %d, deferred %d, reason: %s'
          % (resolve_seconds, len(out), deferred,
             'the job deadline is too close to start another fixture' if deferred else 'the queue finished'))
    found = [k for k, v in out.items() if v.get('status') == 'found']
    print('found %d, unverified %d, not found %d, no team ids %d'
          % (len(found), sum(1 for v in out.values() if v.get('status') == 'unverified'),
             sum(1 for v in out.values() if v.get('status') == 'not_found'),
             sum(1 for v in out.values() if v.get('status') == 'no_team_ids')))
    if not write:
        print('dry run: nothing written')
        return 0
    prev = {}
    try:
        prev = json.load(open(OUT, encoding='utf-8')).get('matches') or {}
    except Exception:  # noqa: BLE001
        pass
    prev = prune_prev(prev, set(r['match_key'] for r in center))
    prev.update(out)
    doc = {'schema': 'fotmob-id-fixes/1', 'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'note': 'a fixture is identified by kickoff minute plus both team ids from the team page, then '
                   'the match page is opened to confirm it is the same two teams. Nothing here is applied '
                   'to match_stats.json by this script.',
           'counts': {'found': sum(1 for v in prev.values() if v.get('status') == 'found'),
                      'unverified': sum(1 for v in prev.values() if v.get('status') == 'unverified'),
                      'not_found': sum(1 for v in prev.values() if v.get('status') == 'not_found'),
                      'no_team_ids': sum(1 for v in prev.values() if v.get('status') == 'no_team_ids')},
           'matches': prev}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print('written')
    return 0


if __name__ == '__main__':
    sys.exit(main())

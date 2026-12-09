#!/usr/bin/env python3
"""Fetch the goals FilGoal prints on its own match page, for the fixtures where only ysscores named them.

Owner 2026-12-08 (parent): the merge reads the ys page, so of 1102 goals in match_scorers.json 344 are named by
ysscores alone and nothing can confirm them. This is the fetch half of the reverse check, kept out of the scorer
lane so that lane stays offline and testable: it writes data/filgoal_goals.json, and the merge reads that file.

Which fixtures: only those that (a) carry at least one goal whose state is single_source_ysscores and (b) already
have a FilGoal page in data/filgoal_match_pages.json. A fixture with no page is not fetched, and it is counted as
no_page rather than treated as a failure - it is absence, not an error.

The page is attached to the fixture by the pages table, which was built on same Cairo date + kickoff within 20
minutes + a slug name match, and then the page itself has to agree: its own data-match-id must equal the id we
asked for, or the page is rejected. A wrong page can therefore never contribute a goal.

Rate: one request per second or slower, cached in .fg_cache like the sibling reader, and every fid that fails is
written to data/filgoal_goals_failed.json with its reason. A failure is never silent and never retried inside the
run.

Usage: fetch_filgoal_goals.py [--limit N] [--refresh] [--dry-run]
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filgoal_events  # noqa: E402
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.fg_cache')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
DELAY = 1.0  # one request per second or slower, as the owner asked
OUT = 'data/filgoal_goals.json'
FAILED = 'data/filgoal_goals_failed.json'
PAGES = 'data/filgoal_match_pages.json'
SCORERS = 'match_scorers.json'

NOTE = ('goals read off the match-events block of each FilGoal match page, for the fixtures where ysscores named a '
        'goal alone. Keyed by our match_key so the merge can read it offline. A page is used only when its own '
        'data-match-id equals the id the pages table gave us; anything the reader cannot parse is in rejected with '
        'a reason, and an alt it has never seen is counted in unknown_alts and never treated as a goal.')


def now():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def fids_needed(scorers_doc, pages_doc):
    """match_key -> (fid, how many goals only ysscores named) for the fixtures worth fetching."""
    pages = (pages_doc or {}).get('matches') or {}
    out = {}
    for row in (scorers_doc or {}).get('rows') or []:
        only_ys = [s for s in (row.get('scorers') or [])
                   if s.get('state') == 'single_source_ysscores']
        named = [s for s in (row.get('scorers') or [])
                 if isinstance(s, dict) and (s.get('player') or s.get('player_name_ar'))]
        # two kinds of fixture are worth reading: one whose goal only ysscores named (the page can confirm it), and
        # one with no goal list at all (the page is the only source that could name its goals). The second kind was
        # missed at first, and it is exactly the two rows that sat not_parsed with a page in hand.
        if not only_ys and named:
            continue
        page = None
        for key in [row.get('match_key')] + list(row.get('legacy_keys') or []):
            cand = pages.get(key) if key else None
            if cand and cand.get('filgoal_match_id') and not cand.get('error'):
                page = cand
                break
        if page is None:
            continue
        out[row['match_key']] = (str(page['filgoal_match_id']), len(only_ys))
    return out


def get(url, cache_key, refresh=False, delay=DELAY):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, cache_key)
    if os.path.exists(path) and not refresh:
        with open(path, encoding='utf-8') as f:
            return f.read()
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode('utf-8', 'ignore')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(body)
    time.sleep(delay)
    return body


def goals_for(fid, fetch=None):
    """The page's goals, or a failure reason. Never a guess: an unreadable page yields no goals."""
    url = 'https://www.filgoal.com/matches/%s' % fid
    fetch = fetch or (lambda u, k: get(u, k))
    body = fetch(url, 'm_%s.html' % fid)
    parsed = filgoal_events.parse_events(body)
    # the block first: without it there is no id to compare and no events to read, and saying so is more use than
    # reporting a mismatch against a page that never claimed to be this match.
    if any(r.get('reason') == 'no_events_block' for r in parsed.get('rejected') or []):
        return None, 'no_events_block', parsed
    seen = str(parsed.get('match_id') or '')
    if seen != str(fid):
        return None, 'match_id_mismatch:%s' % (seen or 'none'), None
    return parsed, None, parsed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--scorers', default=os.path.join(ROOT, SCORERS))
    ap.add_argument('--pages', default=os.path.join(ROOT, PAGES))
    ap.add_argument('--out', default=os.path.join(ROOT, OUT))
    ap.add_argument('--failed', default=os.path.join(ROOT, FAILED))
    args = ap.parse_args(argv)

    need = fids_needed(load(args.scorers), load(args.pages))
    todo = sorted(need.items())
    if args.limit:
        todo = todo[:args.limit]
    if args.dry_run:
        print(json.dumps({'fixtures': len(need), 'fids': len({v[0] for v in need.values()}),
                          'goals_only_ys': sum(v[1] for v in need.values())}, ensure_ascii=False))
        return 0

    # the previous read is always kept: a refresh re-reads every page but a page that fails this time keeps the
    # goals it gave last time, so a transient 429 cannot empty a good entry
    prev = {}
    if os.path.exists(args.out):
        prev = load(args.out).get('matches') or {}
    failed = {}
    if os.path.exists(args.failed) and not args.refresh:
        failed = load(args.failed).get('failed') or {}

    doc = {'schema': 'filgoal-goals/1', 'generated_at': None, 'note': NOTE, 'matches': dict(prev)}
    tried = ok = 0
    for match_key, (fid, _n) in todo:
        if match_key in doc['matches'] and not args.refresh:
            continue
        tried += 1
        try:
            parsed, reason, _raw = goals_for(fid, fetch=lambda u, k: get(u, k, args.refresh))
        except Exception as exc:  # noqa: BLE001 - a network failure is a recorded failure, not a crash
            parsed, reason = None, 'fetch_error:%s' % str(exc)[:120]
        if reason:
            failed[fid] = {'reason': reason, 'match_key': match_key, 'tried_at_utc': now()}
            continue
        failed.pop(fid, None)
        doc['matches'][match_key] = {
            'filgoal_match_id': str(fid),
            'source_url': 'https://www.filgoal.com/matches/%s' % fid,
            'read_at_utc': now(),
            'events': len(parsed.get('events') or []),
            'goals': parsed.get('goals') or [],
            'rejected': parsed.get('rejected') or [],
            'unknown_alts': parsed.get('unknown_alts') or [],
        }
        ok += 1

    have = list(doc['matches'].values())
    alts = {}
    for v in have:
        for a in v.get('unknown_alts') or []:
            key = a.get('alt') if isinstance(a, dict) else str(a)
            alts[key] = alts.get(key, 0) + 1
    doc['generated_at'] = now()
    doc['counts'] = {
        'fixtures_needed': len(need),
        'fids_needed': len({v[0] for v in need.values()}),
        'fids_tried': tried,
        'ok': ok,
        'failed': len(failed),
        'stored': len(have),
        'goals': sum(len(v.get('goals') or []) for v in have),
        'own_goals': sum(1 for v in have for g in (v.get('goals') or []) if g.get('type') == 'own_goal'),
        'rejected': sum(len(v.get('rejected') or []) for v in have),
        'unknown_alts': alts,
    }
    if not args.dry_run:
        os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
        with open(args.out, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        with open(args.failed, 'w', encoding='utf-8') as f:
            json.dump({'generated_at': doc['generated_at'], 'failed': failed}, f,
                      ensure_ascii=False, indent=1)
    print(json.dumps(doc['counts'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

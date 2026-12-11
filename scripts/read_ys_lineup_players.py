#!/usr/bin/env python3
"""Read the players a ysscores lineup page names and write `data/ys_lineup_players.json`, one page at a time.

What it records, per page: for each of the two containers the page prints (`A` and `B`), every player link as
the numeric ysscores player id from the `/player/<id>/<slug>` URL, the Latin slug from the same URL, and the Arabic
name the page prints in its `<h5>`. The page's URL and the moment it was read sit beside them.

What it does not record: who starts and who is on the bench, shirt numbers, positions, which container is the home
side, and any image. The page prints classes and a formation that say some of that, and none of it is parsed here;
a consumer that needs it reads the page again, not this file.

A page is stored only when it proves it is this fixture: its canonical URL carries the match id the centre row
proves, and the kickoff in its structured data equals the row's own kickoff. Otherwise nothing is stored and the
reason is printed.

Reads one page per fixture, `--delay` seconds apart. Stops on 403, 429, a challenge page or five failures, writes what
it has, and never retries a blocked request. A page that proves the fixture but prints no formation lists yet is not a
failure: its lineups are not out, it is counted as `not published yet` and read again on the next run.

Usage:
  read_ys_lineup_players.py                    # followed fixtures within a day of now whose page is not stored yet
  read_ys_lineup_players.py --match-key KEY     # one fixture
  read_ys_lineup_players.py --dry-run
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from read_ys_match_pages import page_is_fixture, url_names_match

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, 'data', 'ys_lineup_players.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
URL = 'https://www.ysscores.com/ar/lineup/%s/x'
UA = 'MadridTV-personal-app (+https://madrid-live.mostafahassan1582000.workers.dev)'
BLOCK_STATUS = (403, 429)
CHALLENGE_WORDS = ('captcha', 'cf-challenge', 'just a moment', 'access denied', 'are you a robot',
                   'unusual traffic')
SCHEMA = 'ys-lineup-players/1'
# 2026-12-12 (parent): a page that proves this fixture and prints no formation lists is a page whose lineups are
# not out yet - the state every fixture passes through for the hours before its teams are announced. The reader
# counted it as a failure: at 13:16Z it read eight fixtures kicking off six hours later, hit five of these in a
# row, printed STOPPED: five failures in a row, stored nothing and exited 3, and the store has not grown since
# 2026-12-11T01:32Z. A reader that stops on the normal state of a page cannot populate a store. It is named,
# counted and left for the next run; only a page that fails to prove the fixture, a wrong kickoff, a redirect, an
# HTTP error or a challenge counts toward the stop.
NOT_PUBLISHED = 'the page printed no player links'


def now_utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def proven_match_id(rec):
    """The match id the row's own listing reads prove, or ''. One id, stated with this row's kickoff."""
    ids = set()
    for src in (rec or {}).get('kickoff_sources') or []:
        if not isinstance(src, dict) or src.get('kind') != 'listing_read':
            continue
        mid = str(src.get('match_id') or '')
        if not mid.isdigit():
            continue
        if src.get('value_utc') != rec.get('kickoff_utc'):
            return ''
        ids.add(mid)
    return ids.pop() if len(ids) == 1 else ''


def page_kickoff_utc(html):
    """The kickoff the page's structured data states, as an ISO Z string, or None."""
    m = re.search(r'"startDate"\s*:\s*"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\+00:00|Z)"', html or '')
    return m.group(1) + 'Z' if m else None


def page_match_id(html):
    m = re.search(r'rel="canonical"\s+href="[^"]*/lineup/(\d+)/', html or '')
    return m.group(1) if m else None


def _plain(s):
    s = re.sub(r'<[^>]+>', ' ', s or '')
    s = s.replace('&amp;', '&').replace('&#039;', "'").replace('&quot;', '"')
    return re.sub(r'\s+', ' ', s).strip() or None


def parse_players(html):
    """{'A': [...], 'B': [...]} from the two player containers; each player has ys_player_id, slug, name_ar.

    A link whose container is neither A nor B is not read. A player the page lists twice in one container is
    listed once.
    """
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'<div id="formation_list_players-([AB])"', html or '')]
    out = {'A': [], 'B': []}
    seen = {'A': set(), 'B': set()}
    for m in re.finditer(r'<a\b[^>]*href="[^"]*/player/(\d+)/([^"/]*)"[^>]*>(.*?)</a>', html or '', re.S):
        side = None
        for pos, name in marks:
            if pos <= m.start():
                side = name
        if side is None:
            continue
        pid, slug = m.group(1), m.group(2)
        if pid in seen[side]:
            continue
        seen[side].add(pid)
        h5 = re.search(r'<h5>(.*?)</h5>', m.group(3), re.S)
        out[side].append({'ys_player_id': pid, 'slug': slug or None, 'name_ar': _plain(h5.group(1)) if h5 else None})
    return out


def read_one(mid, timeout):
    req = urllib.request.Request(URL % mid, headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if not url_names_match(r.geturl(), mid, 'lineup'):
            raise ValueError('redirected to a different lineup')
        return r.status, r.read().decode('utf-8', 'replace')


def entry_for(rec, mid, html, read_at):
    """The stored entry, or (None, why)."""
    if page_match_id(html) != mid:
        return None, 'the page names match %s, the row proves %s' % (page_match_id(html), mid)
    said = page_kickoff_utc(html)
    if said != rec.get('kickoff_utc'):
        return None, 'the page states kickoff %s, the row says %s' % (said, rec.get('kickoff_utc'))
    if not page_is_fixture(html, rec, mid, 'lineup'):
        return None, 'the lineup page team or match identity is not proven'
    players = parse_players(html)
    n = len(players['A']) + len(players['B'])
    if not n:
        return None, NOT_PUBLISHED
    return {'ys_match_id': mid, 'match_key': rec['match_key'], 'source_url': URL % mid, 'read_at_utc': read_at,
            'kickoff_utc_read': said, 'containers': players,
            'counts': {'A': len(players['A']), 'B': len(players['B']), 'players': n}}, None


# 2026-12-12 (parent): the window was +/- one day, so the reader went to a page six hours before kickoff, found the
# state every fixture passes through - the page is there, the formation lists are not - and burned its whole run on
# it. Lineups are published close to the whistle. A followed fixture is read from two hours before its kickoff until
# three hours after it: early enough to catch the announcement, late enough that a lane which ran while the match was
# being played still stores the lineup it played, and a fixture further out is left to the run that reaches it.
READ_BEFORE = datetime.timedelta(hours=2)
READ_AFTER = datetime.timedelta(hours=3)


def _kickoff_at(rec):
    v = str(rec.get('kickoff_utc') or '')
    for fmt in ('%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S+00:00'):
        try:
            return datetime.datetime.strptime(v, fmt)
        except ValueError:
            continue
    return None


def in_read_window(rec, now):
    """Whether this fixture is close enough to its kickoff that its lineup page is worth a request."""
    ko = _kickoff_at(rec)
    if ko is None:
        return False
    return ko - READ_BEFORE <= now <= ko + READ_AFTER


def targets(store_pages, centre_rows, now, match_key=None):
    """The fixtures to read now. `now` is a UTC datetime (a date is read as midnight UTC)."""
    if not isinstance(now, datetime.datetime):
        now = datetime.datetime(now.year, now.month, now.day)
    out = []
    for rec in centre_rows:
        if match_key and rec.get('match_key') != match_key:
            continue
        if not match_key:
            if not rec.get('followed'):
                continue
            if not in_read_window(rec, now):
                continue
        mid = proven_match_id(rec)
        if mid and rec['match_key'] not in store_pages:
            out.append((rec, mid))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--match-key')
    ap.add_argument('--delay', type=float, default=3.0)
    ap.add_argument('--timeout', type=float, default=25.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    doc = load(STORE, {}) or {}
    pages = doc.get('pages') or {}
    centre = (load(CENTRE, {}) or {}).get('matches') or []
    todo = targets(pages, centre, datetime.datetime.utcnow(), args.match_key)
    print('stored: %d | to read: %d' % (len(pages), len(todo)))
    if args.dry_run:
        for rec, mid in todo:
            print('would read %s for %s' % (mid, rec['match_key']))
        return 0
    ok = failures = pending = 0
    stopped = None
    for i, (rec, mid) in enumerate(todo):
        if i:
            time.sleep(args.delay)
        try:
            status, html = read_one(mid, args.timeout)
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUS:
                stopped = 'http %d on %s' % (e.code, mid)
                break
            failures += 1
            print('  %s -> http %d' % (mid, e.code))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        except Exception as e:
            failures += 1
            print('  %s -> %s' % (mid, e.__class__.__name__))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        low = html.lower()
        if any(w in low for w in CHALLENGE_WORDS):
            stopped = 'challenge page on %s' % mid
            break
        entry, why = entry_for(rec, mid, html, now_utc())
        if entry is None and why == NOT_PUBLISHED:
            # not a failure and not a reset: the page answered, its lineups are simply not out yet
            pending += 1
            print('  %s -> lineups not published yet' % mid)
            continue
        if entry is None:
            failures += 1
            print('  %s -> not stored: %s' % (mid, why))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        failures = 0
        ok += 1
        pages[rec['match_key']] = entry
        print('  %s -> %d players (%d + %d)' % (mid, entry['counts']['players'], entry['counts']['A'], entry['counts']['B']))
        doc = {'schema': SCHEMA, 'generated_at': now_utc(), 'pages': pages,
               'note': 'ids, Latin slugs and Arabic names the page prints; starters, bench, numbers, positions and '
                       'sides are not recorded here'}
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    print('stored %d page(s) this run | not published yet: %d' % (ok, pending))
    if stopped:
        print('STOPPED: %s' % stopped)
        return 3
    return 0 if ok or not todo else 2


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Link a ysscores page already in the store to the centre fixture it belongs to.

Why this exists (parent 2026-12-13 03:14): the pages carry values the screen never shows, and the reason is not the
read - it is the link. Measured on the published store at 2026-12-13T01:14Z: 680 pages, 449 with a `for_match_key`,
and **19 Egyptian pages that carry a referee and have no `for_match_key` at all**, while the Egyptian league shows
0 of 50 referees. The referee lane can only see a page the row it belongs to names, so a page with no key is a
value nobody can reach. Reading those pages again proved it: 16 pages re-read at 2.5 s apart, every one 200, and
not one field changed - the data was there the whole time.

What it does: for each page in `ys_match_page.json` that has no `for_match_key`, one GET of the page, read the
`SportsEvent` the page itself publishes, and link the page to the centre row whose kickoff and two team ids are the
same three values. It never links on a name, never links on a near miss, and never overwrites a key that exists.

The guard, in the parent's words: **a wrong link is worse than no link.** So a page is linked only when all three
agree - the home team id, the away team id, and the kickoff - and anything else is refused with the reason recorded
in the run's own counts. A page whose fixture is not in the centre is `not_in_centre`, not a failure; the centre is
a rolling window and a fixture that left it has no row to link to.

Etiquette is the reader's, unchanged: one GET per page, `--delay` seconds apart (default 2.5), never two at once,
and it stops on 403, 429 or a challenge page instead of retrying, changing identity or routing around a block.

Usage:
  link_ys_pages.py --dry-run                 # fetch and report, write nothing
  link_ys_pages.py --write                   # write the links it proved
  link_ys_pages.py --pages 42967119 73503342 # named page ids only
  link_ys_pages.py --write --limit 40        # at most 40 pages this run (resumable)

Exit: 0 finished, 2 nothing to do, 3 stopped on a block, 4 stopped on repeated errors.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, 'ys_match_page.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
ROUTE = 'match'

import read_ys_match_pages as R  # noqa: E402 - the reader owns the URL, the UA and the block rules

LINKED_BY = 'scripts/link_ys_pages.py'


def page_teams_and_kickoff(html, page_id):
    """The three values the link needs, read off the page's own SportsEvent, or (None, reason).

    The page publishes one `SportsEvent` in JSON-LD: its kickoff, and each team's own URL under `/ar/team/<id>`.
    Those ids are the identity the centre's `match_key` carries, so the match is on ids and a clock - never on a
    spelling. A page with no event, two events, or an event that is not this page is refused by name.
    """
    events = []
    for content in re.findall(r'<script\b[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            obj = json.loads(content)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get('@type') == 'SportsEvent':
            events.append(obj)
    if len(events) != 1:
        return None, 'no_single_sports_event'
    event = events[0]
    if not R.url_names_match(str(event.get('url') or ''), page_id, ROUTE):
        return None, 'page_url_is_not_this_page'
    start = str(event.get('startDate') or '').replace('+00:00', 'Z')
    if not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', start):
        return None, 'no_kickoff_on_page'
    ids, names = [], []
    for side in ('homeTeam', 'awayTeam'):
        team = event.get(side)
        if not isinstance(team, dict):
            return None, 'no_%s' % side.lower()
        path = urlsplit(str(team.get('url') or '')).path
        m = re.match(r'^/ar/team/(\d+)(?:/|$)', path)
        if not m:
            return None, 'no_%s_id' % side.lower()
        ids.append(m.group(1))
        names.append(str(team.get('name') or '').strip())
    return {'home_id': ids[0], 'away_id': ids[1], 'kickoff_utc': start, 'home_name': names[0],
            'away_name': names[1]}, None


def centre_index(centre_rows):
    """kickoff + both team ids -> the row. The centre's match_key already carries exactly those three values."""
    out = {}
    for rec in centre_rows:
        key = str(rec.get('match_key') or '').split('|')
        if len(key) != 4 or not all(re.fullmatch(r'ys:\d+', k) for k in key[2:]):
            continue
        ident = (str(rec.get('kickoff_utc') or ''), key[2][3:], key[3][3:])
        out[ident] = rec
    return out


def find_row(found, index):
    """The one row the page's three values name, or (None, reason)."""
    ident = (found['kickoff_utc'], found['home_id'], found['away_id'])
    rec = index.get(ident)
    if rec:
        return rec, None
    # same two teams, different clock: the fixture moved, and a moved clock is not a match to force
    for (ko, h, a), row in index.items():
        if h == found['home_id'] and a == found['away_id']:
            return None, 'teams_match_kickoff_differs'
    if any(h == found['home_id'] or a == found['away_id'] for (_ko, h, a) in index):
        return None, 'one_team_matches'
    return None, 'not_in_centre'


def run(args):
    try:
        with open(STORE, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        print('link_ys_pages: cannot read %s (%s)' % (STORE, e))
        return 2
    try:
        with open(CENTRE, encoding='utf-8') as fh:
            centre = json.load(fh)
    except (OSError, ValueError) as e:
        print('link_ys_pages: cannot read %s (%s)' % (CENTRE, e))
        return 2
    pages = doc.get('pages') or {}
    index = centre_index(centre.get('matches') or [])
    if not index:
        print('link_ys_pages: the centre has no row with a usable match_key, nothing to link to')
        return 2

    # A refusal is a fact with a date on it, not a verdict: a fixture can enter the centre's window later, so a page
    # refused today is retried after --retry-days instead of being re-opened on every run.
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=args.retry_days)

    def refused_recently(page):
        at = R.parse_at(((page or {}).get('link_refused') or {}).get('at') or '')
        return bool(at and at >= cutoff)

    comps = {str(rec.get('competition_ar') or '') for rec in centre.get('matches') or []}
    if args.pages:
        wanted = [str(p) for p in args.pages]
    else:
        pool = [pid for pid, page in pages.items()
                if not (page or {}).get('for_match_key') and not refused_recently(page)]
        # order only, never a filter: a page whose own competition label is one the centre publishes is the likelier
        # link, and the ones labelled differently are still opened - the labels differ by spelling, not by league
        wanted = sorted(pool, key=lambda pid: (str((pages.get(pid) or {}).get('comp') or '') not in comps, str(pid)))
    if args.limit:
        wanted = wanted[:args.limit]
    if not wanted:
        print('link_ys_pages: every page in the store already carries a for_match_key, nothing to do')
        return 2

    counts = {'linked': 0, 'already_linked': 0, 'not_in_centre': 0, 'teams_match_kickoff_differs': 0,
              'one_team_matches': 0, 'unreadable': 0, 'error': 0, 'blocked': 0}
    failures = 0
    print('link_ys_pages: %d page(s) to open, delay %.1fs, %s' % (
        len(wanted), args.delay, 'dry run - nothing written' if not args.write else 'writing'))
    for pid in wanted:
        page = pages.get(pid) or {}
        if page.get('for_match_key'):
            counts['already_linked'] += 1
            continue
        try:
            status, html = R.read_one(pid, args.timeout)
        except urllib.error.HTTPError as e:
            if e.code in R.BLOCK_STATUS:
                counts['blocked'] += 1
                print('  %s -> blocked (%d), stopping here and keeping what was proved' % (pid, e.code))
                break
            failures += 1
            counts['error'] += 1
            print('  %s -> HTTP %d' % (pid, e.code))
            if failures >= 5:
                print('link_ys_pages: five failures in a row, stopping')
                _finish(doc, counts, args)
                return 4
            time.sleep(args.delay)
            continue
        except Exception as e:  # noqa: BLE001 - one bad page must not stop the run
            failures += 1
            counts['error'] += 1
            print('  %s -> error: %s' % (pid, e))
            if failures >= 5:
                print('link_ys_pages: five failures in a row, stopping')
                _finish(doc, counts, args)
                return 4
            time.sleep(args.delay)
            continue
        failures = 0
        if status in R.BLOCK_STATUS or any(w in (html or '').lower() for w in R.CHALLENGE_WORDS):
            counts['blocked'] += 1
            print('  %s -> blocked or challenged (%s), stopping' % (pid, status))
            break
        found, why = page_teams_and_kickoff(html or '', pid)
        if not found:
            counts['unreadable'] += 1
            print('  %s -> unreadable: %s' % (pid, why))
            time.sleep(args.delay)
            continue
        rec, why = find_row(found, index)
        if not rec:
            counts[why] = counts.get(why, 0) + 1
            print('  %s -> refused: %s (%s %s, %s)' % (pid, why, found['home_id'], found['away_id'],
                                                       found['kickoff_utc']))
            if args.write:
                page['link_refused'] = {'reason': why, 'at': R.now_utc(),
                                        'evidence': {'home_team_id': found['home_id'],
                                                     'away_team_id': found['away_id'],
                                                     'kickoff_utc': found['kickoff_utc'],
                                                     'page_url': R.URL % pid}}
                pages[pid] = page
            time.sleep(args.delay)
            continue
        if not args.write:
            counts['linked'] += 1
            print('  %s -> would link to %s' % (pid, rec.get('match_key')))
        else:
            page['for_match_key'] = rec.get('match_key')
            page['linked_by'] = LINKED_BY
            page['linked_at_utc'] = R.now_utc()
            page['link_evidence'] = {'home_team_id': found['home_id'], 'away_team_id': found['away_id'],
                                     'kickoff_utc': found['kickoff_utc'],
                                     'page_url': R.URL % pid,
                                     'home_name_on_page': found['home_name'],
                                     'away_name_on_page': found['away_name']}
            pages[pid] = page
            counts['linked'] += 1
            print('  %s -> linked to %s' % (pid, rec.get('match_key')))
        time.sleep(args.delay)
    _finish(doc, counts, args)
    return 3 if counts['blocked'] else 0


def _finish(doc, counts, args):
    print('link_ys_pages: %s' % ' | '.join('%s %d' % (k, v) for k, v in sorted(counts.items()) if v))
    if args.write and (counts['linked'] or any(counts.get(k) for k in
                                               ('not_in_centre', 'teams_match_kickoff_differs',
                                                'one_team_matches', 'unreadable'))):
        doc['generated_at'] = R.now_utc()
        doc['linker'] = LINKED_BY
        with open(STORE, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        print('link_ys_pages: wrote %d link(s) and %d refusal(s) into %s'
              % (counts['linked'], sum(counts.get(k, 0) for k in ('not_in_centre', 'teams_match_kickoff_differs',
                                                                  'one_team_matches', 'unreadable')),
                 os.path.basename(STORE)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true', help='write the links into ys_match_page.json')
    ap.add_argument('--dry-run', action='store_true', help='fetch and report only (default)')
    ap.add_argument('--pages', nargs='+', default=[], help='named page ids only')
    ap.add_argument('--limit', type=int, default=0, help='at most this many pages this run')
    ap.add_argument('--delay', type=float, default=2.5, help='seconds between page reads')
    ap.add_argument('--timeout', type=int, default=30)
    ap.add_argument('--retry-days', type=int, default=3,
                    help='open a page refused less than this many days ago again (a fixture can enter the window)')
    args = ap.parse_args(argv)
    if args.write and args.dry_run:
        print('link_ys_pages: --write and --dry-run are exclusive')
        return 2
    return run(args)


if __name__ == '__main__':
    sys.exit(main())

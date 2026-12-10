#!/usr/bin/env python3
"""Read the days behind today: the finished rows and the live rows of the same listing the upcoming path reads.

2026-12-10: `parse_day` keeps a row only when it prints a clock, and a row that has started prints none. A finished
row puts its score inside `class="match-date"`, and a live row moves to `class="active-match-progress"` with
`data-minutes`. Measured on the 2026-12-09 listing: 38 rows in the HTML, 0 returned by `parse_day`. On the
2026-12-10 listing: 63 rows, 61 returned, the 2 live ones dropped. So nothing in the feed could answer "what
finished" or "what is on now", and 16 of the 38 finished fixtures on 2026-12-09 were absent from match_center
entirely, by team-id pair.

This is a second path, beside `parse_day` rather than inside it. `parse_day` feeds every row the feed publishes and
its behaviour must not move, so it is not touched here.

A finished row carries no time anywhere on the listing: measured on the 123,874-byte 2026-12-09 page, 0 matches of
`HH:MM`, no time attribute (the only `data-` names are status, toggle and placement), and `class="match-date"`
wrapping the score. So it is published with `kickoff_utc: null` and `kickoff_source_kind:
'finished_row_no_clock'` - the result is known and the time is not, which is the honest pair.

A live row is a one-sided constraint, not a time. At match minute M read at T, the kickoff is at or before T - M,
plus the 15-minute break once M passes 45, because a second-half minute counts 15 minutes later than the same
minute in the first half. That is enough to prove a computed kickoff in the future wrong and it is not enough to
calibrate a zone, so it is published as `kickoff_upper_bound_utc` and never as `kickoff_utc`.

2026-12-10: eight parallel requests to the match pages got the whole domain refused with 403 for about two minutes,
day listings included. A path that fetches fast can take the lane that feeds everything down with it, so this one is
sequential, waits PACE_SECONDS between reads, and stops on the first 403 instead of retrying it.

    ys_past_days.py --days-past 3                    # yesterday back three days, write pipeline/ys_past_layer.json
    ys_past_days.py --page tests/fixtures/ys_day_2026-12-09_finished_excerpt.html --day 2026-12-09 --dry-run
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ys_day_fixtures import (DATE_URL, fetch, listing_zone, locale_date,  # noqa: E402 - path first
                             now_utc)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PAST = os.path.join(ROOT, 'pipeline', 'ys_past_layer.json')
CENTRE = os.path.join(ROOT, 'match_center.json')

# ysscores answers 429 below about two seconds between reads, and a 429 that becomes an empty page is a green run
# that read nothing. 2.5 is the interval the upcoming path measured, and a past-day path has no reason to be faster.
PACE_SECONDS = 2.5
PACE_WHY = ('ysscores 429s below about 2 seconds between day reads; 8 parallel match-page reads got the whole '
            'domain refused with 403 on 2026-12-10, so this path is sequential, paced, and stops on a refusal')

FINISHED = '4'
LIVE = '1'
STATUS_NAME = {FINISHED: 'finished', LIVE: 'live'}

WRAPPER = re.compile(r'<div class="matches-wrapper[^"]*"\s*id="\d+"\s*champ_title="')
WRAPPER_HEAD = re.compile(r'<div class="matches-wrapper[^"]*"\s*id="(\d+)"\s*champ_title="([^"]*)"')
SHELL = re.compile(r'<div class="mb-row-shell">')


def _score(block):
    """The two numbers the row prints as its result, home then away, or None when it prints none."""
    found = re.findall(r'class="(first|second)-team-result[^"]*"[^>]*>(\d+)<', block)
    out = {}
    for side, n in found:
        out.setdefault(side, int(n))
    if 'first' in out and 'second' in out:
        return {'home': out['first'], 'away': out['second']}
    return None


def _text(block, pattern):
    m = re.search(pattern, block, re.S)
    return m.group(1).strip() if m else None


def upper_bound(read_at, minutes):
    """The latest instant the kickoff can have been: a row at match minute M read at T started at or before T - M.

    The break is not match time, so a second-half minute counts 15 minutes later than the same minute in the first
    half and the break is added back before the start is derived - the same arithmetic build_match_center uses for
    kickoff_implied_utc. Stoppage time only makes the real start earlier, so the bound stays valid.
    """
    if minutes is None:
        return None
    t = dt.datetime.strptime(read_at[:19], '%Y-%m-%dT%H:%M:%S')
    return (t - dt.timedelta(minutes=minutes + (15 if minutes > 45 else 0))).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_past_day(html, read_at=None):
    """[dict] for every finished or live row in the listing, in page order. An upcoming row is not this path's.

    Each row carries the same identity `parse_day` reads - competition, round, match id, names, and the two team ids
    off the row's own links - so a row from here and a row from there describe the same fixture the same way.
    """
    read_at = read_at or now_utc()
    starts = [m.start() for m in WRAPPER.finditer(html)]
    heads = [WRAPPER_HEAD.match(html[s:]).groups() for s in starts]
    rows = []
    for n, s in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(html)
        body, (champ_id, comp) = html[s:end], heads[n]
        for block in SHELL.split(body)[1:]:
            mid = re.search(r'/ar/match/(\d+)/', block)
            names = re.search(r'home_name="([^"]*)"\s*away_name="([^"]*)"', block)
            ids = re.findall(r'/ar/team/(\d+)/', block)
            status = re.search(r'data-status="(\d+)"', block)
            if not (mid and names and len(ids) >= 2 and status):
                continue
            code = status.group(1)
            if code not in STATUS_NAME:
                continue
            rnd = re.search(r'title="([^"]*)"', block)
            row = {'comp': comp, 'champ_id': champ_id, 'match_id': mid.group(1),
                   'round': rnd.group(1) if rnd else None,
                   'home': names.group(1), 'away': names.group(2), 'ids': ids[:2],
                   'status_code': code, 'status': STATUS_NAME[code],
                   'score': _score(block),
                   'kickoff_utc': None,
                   'read_at_utc': read_at}
            if code == FINISHED:
                row['kickoff_source_kind'] = 'finished_row_no_clock'
                row['status_text'] = _text(block, r'class="result-status-text">([^<]*)<')
            else:
                m = re.search(r'data-minutes="(\d+)"', block)
                row['minutes_elapsed'] = int(m.group(1)) if m else None
                row['status_text'] = _text(block, r'class="result-status-text live-match-status"[^>]*>([^<]*)<')
                row['kickoff_source_kind'] = 'live_progress_upper_bound'
                row['kickoff_upper_bound_utc'] = upper_bound(read_at, row['minutes_elapsed'])
            rows.append(row)
    return rows


def absent_from_centre(rows, centre):
    """The rows whose team pair appears in no match_center row, matched on the ids the row carries, never on names.

    Two clubs can share a name and no two fixtures share a pair, so the pair is the only join here that cannot be
    right for the wrong reason.
    """
    pairs = set()
    for r in (centre.get('matches') or []):
        parts = str(r.get('match_key') or '').split('|')
        if len(parts) == 4:
            pairs.add((parts[2], parts[3]))
    missing = []
    for r in rows:
        a, b = 'ys:' + r['ids'][0], 'ys:' + r['ids'][1]
        if (a, b) not in pairs and (b, a) not in pairs:
            missing.append(r['match_id'])
    return {'count': len(missing), 'match_ids': missing}


def read_past_days(days, opener, pace=None, today=None, sleep=None):
    """(fetched, sources, stopped) for the `days` days before today, newest first.

    A refusal is not retried: 403 is the caller being told to stop, and repeating it is what turns one refused read
    into a domain-wide block. The run ends and `stopped` says which day and which code, so a short read is visible in
    the file instead of only in a log.
    """
    pace = PACE_SECONDS if pace is None else pace
    sleep = sleep or time.sleep
    today = today or dt.date.today()
    fetched, sources, stopped = [], {}, None
    for n in range(1, days + 1):
        day = today - dt.timedelta(days=n)
        try:
            html = fetch(DATE_URL, {'get_date': locale_date(day)}, opener)
        except urllib.error.HTTPError as e:
            stopped = {'day': str(day), 'http': e.code, 'why': 'http_%d' % e.code}
            break
        except Exception as e:  # noqa: BLE001 - any failure ends the read and is named in the file
            stopped = {'day': str(day), 'http': None, 'why': '%s: %s' % (type(e).__name__, e)}
            break
        read_at = now_utc()
        fetched.append((day, html, read_at))
        sources[str(day)] = {'url': DATE_URL, 'get_date': locale_date(day),
                             'sha256': hashlib.sha256(html.encode('utf-8')).hexdigest(),
                             'read_at': read_at, 'listing_zone': listing_zone(html)}
        if n < days and pace > 0:
            sleep(pace)
    return fetched, sources, stopped


def build_past(fetched, sources, stopped, days, centre=None):
    """The past-layer document: one row per finished or live fixture, and the count of what the centre does not have."""
    rows = []
    counts = {'finished': 0, 'live': 0}
    for day, html, read_at in fetched:
        for r in parse_past_day(html, read_at):
            r['day'] = str(day)
            rows.append(r)
            counts[r['status']] = counts.get(r['status'], 0) + 1
    return {
        'schema': 'fixture-past-layer/1',
        'generated_at': now_utc(),
        'days_requested': days,
        'window': [str(fetched[0][0]), str(fetched[-1][0])] if fetched else [],
        'days_read': len(fetched),
        'stopped': stopped,
        'pace_seconds': PACE_SECONDS,
        'pace_why': PACE_WHY,
        'rule': ('A finished row publishes kickoff_utc null with kickoff_source_kind finished_row_no_clock: the '
                 'listing prints the score where it prints the clock, and a time nobody printed is not a time. A '
                 'live row publishes kickoff_upper_bound_utc and never kickoff_utc: the minute it is in bounds the '
                 'start, it does not state it. Neither path ever writes a kickoff into the upcoming layer.'),
        'counts': counts,
        'absent_from_centre': absent_from_centre(rows, centre) if centre else None,
        'sources': sources,
        'rows': rows,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--days-past', type=int, default=3, help='how many days before today to read (default 3)')
    ap.add_argument('--out', default=OUT_PAST)
    ap.add_argument('--page', help='replay a saved listing instead of fetching')
    ap.add_argument('--day', help='the day a replayed listing is for, YYYY-MM-DD')
    ap.add_argument('--pace', type=float, default=PACE_SECONDS, help=PACE_WHY)
    ap.add_argument('--centre', default=CENTRE, help='the centre to count absences against (default match_center.json)')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)

    if args.page:
        if not args.day:
            print('--page needs --day')
            return 2
        html = open(args.page, encoding='utf-8', errors='replace').read()
        day = dt.date.fromisoformat(args.day)
        read_at = now_utc()
        fetched = [(day, html, read_at)]
        sources = {str(day): {'url': 'file://' + os.path.abspath(args.page),
                              'sha256': hashlib.sha256(html.encode('utf-8')).hexdigest(),
                              'read_at': read_at, 'listing_zone': listing_zone(html)}}
        stopped = None
    else:
        import http.cookiejar
        import urllib.request
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.addheaders = [('User-Agent', 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
                                            'Chrome/120.0 Safari/537.36')]
        fetched, sources, stopped = read_past_days(args.days_past, opener, pace=args.pace)

    centre = json.load(open(args.centre, encoding='utf-8')) if os.path.exists(args.centre) else None
    doc = build_past(fetched, sources, stopped, args.days_past, centre=centre)
    print('%d day(s) read, %d finished, %d live, stopped=%s, absent from centre=%s'
          % (doc['days_read'], doc['counts']['finished'], doc['counts']['live'], doc['stopped'],
             (doc['absent_from_centre'] or {}).get('count')))
    if args.dry_run:
        return 0
    with open(args.out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write('\n')
    print('wrote %s' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())

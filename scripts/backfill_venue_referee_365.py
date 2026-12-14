#!/usr/bin/env python3
"""Read the venue and the referee from 365scores' public game page, for the rows that have neither.

Owner 2026-12-13 (parent). Measured on origin/main: 111 rows carry `stadium_ar_absent` and 112 finished rows carry
`referee_ar_absent` with `no_source`. The same public endpoint the repo already reads for expected lineups
(`build_expected_lineups.py`) and for city names (`build_city_names_ar.py`) returns both, with no account and no
token:

    GET https://webws.365scores.com/web/game/?<C365>&gameId=<id>
      game.venue.name          the stadium, in Arabic
      game.venue.capacity      the capacity
      game.officials[].name    the referee, in Arabic or the source's own spelling

Measured before writing this, on a sample of 12 rows from each gap: the venue came back 12/12 and the referee 12/12
on the stadium-absent rows, and 12/12 and 11/12 on the finished referee-absent rows.

The upcoming rows were left alone on a measurement that no longer holds. The first version said 365 had a referee
for 1 of 10 upcoming rows, so the lane skipped them and the centre wrote `not_appointed_yet`. Measured again on
2026-12-14 12:18, on the four Egyptian league fixtures of that day: the page carried an official on 4 of 4, and the
same is true of the two Italian fixtures checked beside them. What 365 does not carry for those fixtures is an
ARABIC spelling - it answers `Mohamed Maarouf`, `Tarek Magdy`, `Matteo Marchetti` even on `langId=27` - so an
upcoming fixture now gets its page read and its name lands in `referee_latin`, never in `referee_ar`, and the absent
reason says `arabic_name_not_published` instead of claiming the appointment does not exist. The Arabic name comes
from the matchday crew record (scripts/apply_efa_referee_crews.py).

It writes a read record and never edits the centre. A guard that writes the file it guards is a guard that writes
the tree it guards; the lane that owns match_center.json applies this record in its own commit.

    python3 scripts/backfill_venue_referee_365.py            # read and record
    python3 scripts/backfill_venue_referee_365.py --limit 20 # a smaller pass
    python3 scripts/backfill_venue_referee_365.py --max-pages 500   # the cap this lane runs under (refresh-centre)

Owner 2026-12-13 (parent), later the same day: the lane runs in `refresh-centre.yml` before the build, under a page
cap, and every page it tried is recorded with the attempt itself - so a row that says "not known" and a row nobody
tried to know are told apart on the served file instead of both reading as null.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'venue_referee_365_reads.json')
C365 = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21'
GAME = 'https://webws.365scores.com/web/game/?' + C365 + '&gameId=%s'
PAUSE_S = 0.4


def load(name):
    with open(os.path.join(ROOT, name), encoding='utf-8') as fh:
        return json.load(fh)


def read_game(gid, timeout=25):
    req = urllib.request.Request(GAME % gid, headers={'User-Agent': 'Mozilla/5.0 (compatible; madrid-feed/1.0)'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return (json.load(r) or {}).get('game') or {}


def _within_48h(kickoff_utc, now=None):
    now = now or time.gmtime()
    try:
        t = time.strptime(str(kickoff_utc)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return False
    delta = (time.mktime(t) - time.mktime(now)) / 3600.0
    return -2.0 <= delta <= 48.0


def targets(centre, ids):
    """(key, game id, why) for every row this script has something to read for, the next 48 hours first.

    Owner 2026-12-13 (parent): the lane runs under a page cap in the centre's cycle, so the order is the priority -
    a fixture inside the next 48 hours is worth a page before a row from last week.
    """
    out = []
    for row in centre.get('matches') or []:
        key = str(row.get('match_key') or '')
        gid = (ids.get(key) or {}).get('game_365_id')
        if not gid:
            continue
        if row.get('stadium_ar_absent'):
            out.append((key, gid, 'venue'))
        elif row.get('referee_ar_absent') and str(row.get('status') or '') == 'finished':
            out.append((key, gid, 'referee'))
        elif (_within_48h(row.get('kickoff_utc'))
              and not str(row.get('referee_ar') or '').strip()
              and not str(row.get('referee_latin') or '').strip()):
            # 2026-12-14 (parent): an appointment lands the night before and 365 has it - measured 4 of 4 on the
            # day's Egyptian fixtures. The page states it in Latin, so this read can only ever fill
            # `referee_latin`; the point of the read is that the centre stops saying "not appointed" about a
            # fixture whose appointment is published. Only inside 48 hours, so the page cap is spent where the
            # answer exists rather than on a matchday a week away.
            out.append((key, gid, 'referee_upcoming'))
        elif (str(row.get('status') or '') in ('finished', 'live')
              and not str(row.get('referee_ar') or '').strip()
              and str(row.get('referee_latin') or '').strip()):
            # 2026-12-14 (parent): a row that publishes the referee in Latin and nothing in Arabic is a gap this
            # lane never visited - `referee_ar_absent` is not written when a Latin name is on the row, so the row
            # counted as "no gap" while the card had no Arabic name. Measured on the served centre: 106 started
            # rows, and the same page gave an Arabic spelling for 12 of them (عادل النقبي, ساشا ستيجمان, ...). The
            # name comes off the page, never from a transliteration this file makes up.
            out.append((key, gid, 'referee_arabic'))
        elif (isinstance(row.get('score_home'), int) and isinstance(row.get('score_away'), int)
              and not row.get('score_read_url') and not row.get('source_url')
              and not ((row.get('score') or {}).get('verified_url'))):
            # Owner 2026-12-13 (parent), (ج): a score the live lane folded from a tick names no page, so the centre
            # publishes the number as unproven. The same game page this script already reads carries the score of
            # that game, so the page is read here and the number is either proved by it or left unproven.
            out.append((key, gid, 'score'))
    by_key = {str(r.get('match_key') or ''): r for r in (centre.get('matches') or [])}
    out.sort(key=lambda t: (not _within_48h((by_key.get(t[0]) or {}).get('kickoff_utc')), t[0]))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--max-pages', type=int, default=500,
                    help='the page cap for one cycle; the rest are recorded as not_read with the reason')
    ap.add_argument('--pause', type=float, default=PAUSE_S)
    a = ap.parse_args(argv)

    centre = load('match_center.json')
    ids = (load(os.path.join('data', 'fixture_365_ids.json')) or {}).get('fixtures') or {}
    todo = targets(centre, ids)
    if a.limit:
        todo = todo[:a.limit]
    capped = todo[a.max_pages:]
    todo = todo[:a.max_pages]
    print('looked at %d row(s) with a 365 game id and a venue, referee or score gap (%d left for the next cycle by '
          'the %d-page cap)' % (len(todo), len(capped), a.max_pages))

    reads, failed = {}, []
    for key, gid, why in todo:
        try:
            game = read_game(gid)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, OSError) as e:
            failed.append({'match_key': key, 'game_365_id': gid, 'why': why, 'error': str(e)[:120],
                           'read_attempt': {'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                            'url': GAME % gid, 'outcome': 'failed'}})
            continue
        venue = game.get('venue') or {}
        officials = [o.get('name') for o in (game.get('officials') or []) if o.get('name')]
        _home = (game.get('homeCompetitor') or {}).get('score')
        _away = (game.get('awayCompetitor') or {}).get('score')
        rec = {'match_key': key, 'game_365_id': gid, 'why': why,
               'score_home': int(_home) if isinstance(_home, (int, float)) else None,
               'score_away': int(_away) if isinstance(_away, (int, float)) else None,
               'venue_ar': (venue.get('name') or None),
               'venue_capacity': venue.get('capacity'),
               'referee_raw': (officials[0] if officials else None),
               'officials_n': len(officials),
               'source': 'webws.365scores.com/web/game',
               'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
        # the attempt is recorded beside the value: a row that says "not known" and a row nobody tried to know are
        # two different facts, and only one of them is a lane that stopped reading.
        rec['read_attempt'] = {'at': rec['read_at_utc'], 'url': GAME % gid, 'outcome': 'read'}
        reads[key] = rec
        if a.pause:
            time.sleep(a.pause)

    venue_hits = sum(1 for r in reads.values() if r['venue_ar'])
    ref_hits = sum(1 for r in reads.values() if r['referee_raw'])
    want_venue = sum(1 for _k, _g, why in todo if why == 'venue')
    want_ref = sum(1 for _k, _g, why in todo if why in ('referee', 'referee_upcoming'))
    want_score = sum(1 for _k, _g, why in todo if why == 'score')
    score_hits = sum(1 for k, r in reads.items() if r['why'] == 'score' and r.get('score_home') is not None)
    doc = {
        'schema': 1,
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'note': ('venue and referee read from 365scores\' public game page for rows match_center.json marks absent. '
                 'The centre is not edited here: the lane that owns it applies this record. A row whose source read '
                 'failed is listed under `failed` with the error, not silently dropped.'),
        'counts': {'looked_at': len(todo), 'read': len(reads), 'failed': len(failed),
                   'venue_wanted': want_venue, 'venue_found': venue_hits,
                   'referee_wanted': want_ref, 'referee_found': ref_hits,
                   'score_wanted': want_score, 'score_found': score_hits,
                   'capped_out': len(capped), 'max_pages': a.max_pages},
        'reads': reads,
        'failed': failed,
        # the fixtures the cap left for the next cycle: recorded, so the centre can say "a read is due" instead of
        # publishing an empty cell with no reason.
        'capped': [{'match_key': k, 'game_365_id': g, 'why': w, 'read_attempt': None} for k, g, w in capped],
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('venue: %d of %d wanted · referee: %d of %d wanted · failed reads %d'
          % (venue_hits, want_venue, ref_hits, want_ref, len(failed)))
    print('wrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

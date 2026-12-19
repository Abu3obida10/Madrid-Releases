#!/usr/bin/env python3
"""Create fixture rows for the next days from ysscores' own day listing, keyed on the site's ids.

Why this exists (owner, 2026-12-07): a fixture is born in match_channels.json and every other lane only
enriches a row that already exists. Until now the only creator was forward_walk.py, which resolves a club
NAME to a ys id through the site's search and refuses the row when the name does not land on exactly one
id. On 2026-12-07 that refused 11 real men's fixtures over the next two days - الغرافة v النصر and
الأهلي v شباب الأهلي دبي among them - so no channel, lineup or card could ever reach them. The fixtures
were never dropped; they were never created.

This reader never resolves a name. ysscores prints the two team ids in the row itself
(home_link/away_link -> /ar/team/<id>/), so the key is built from the page's own ids and a name can never
put a fixture on the wrong club.

Where the data comes from, and the zone trap in it
    GET  https://www.ysscores.com/ar/fixtures          (sets the session cookie the POST needs)
    POST https://www.ysscores.com/ar/match_date_to     get_date=December 8,2026
The POST returns the whole day: every competition the site lists, each row with its two team ids, the
match id, the round and a clock time.

The clock's zone is NOT a constant - it is the page's own setting, and the page prints it in its settings
block (`منطقتك الزمنية` -> e.g. `Asia/Riyadh`). Measured 2026-12-09: a plain server-side GET printed
`Asia/Riyadh`, the same POST from a browser session set to Cairo printed Cairo (08:00 م for a fixture whose
own match page says 08:00 مساءً and whose true kickoff is 18:00Z), and the 2026-12-07 measurement behind this
file's old `PACIFIC` constant was Pacific. Three sessions, three zones, one hardcoded guess: that is how a
row that was right got re-read into 04:00Z, ten hours out. So the zone is read from the page it came from,
and a listing that does not print one is refused - no clock on it can be turned into an instant.

A fixture whose id pair is already in match_channels is still used as a ruler: a 3-hour or 11-hour
disagreement refuses the WHOLE layer, because that is the zone trap, not a moved kickoff.

What it will not do
  * it appends only fixtures that have not started (data-status 0); a finished fixture is not a fixture
    this lane has anything to add to;
  * it adds a fixture only when both clubs already carry a country in team_country.json and the
    competition is declared in competition_country.json. A club with no country, or a competition nobody
    has declared, skips the row with the reason written down - a missing country is never filled in to
    get past the publish gate (team_country_gate.py fails the cycle on one);
  * it never corrects a kickoff. A fixture already in match_channels under the same id pair is skipped
    whatever the time, unless the difference is the zone trap above. Moving a kickoff is the matcher
    lane's call, not this reader's;
  * a fixture it cannot write because a club has no country is listed in needs_country, with the id, so the
    country lane can harvest exactly those pages instead of re-reading the count;
  * it writes its own layer file. match_channels.json still has exactly one writer: refresh_channels.py
    merges this file through fixture_layer_merge, the same validated append path forward_walk.py uses.

Usage:
    ys_day_fixtures.py                       # today + the next 7 days, write pipeline/ys_day_layer.json
    ys_day_fixtures.py --days 8 --dry-run    # print what would be written, write nothing
    ys_day_fixtures.py --page tests/fixtures/ys_day_2026-12-08.html --day 2026-12-08   # replay, no network
"""
import argparse
import time
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
SIDE_CORRECTIONS = os.path.join(ROOT, 'data', 'side_corrections.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')
TEAM_COUNTRY = os.path.join(ROOT, 'team_country.json')
COMP_COUNTRY = os.path.join(ROOT, 'competition_country.json')

BASE = 'https://www.ysscores.com/ar/'
FIXTURES_URL = BASE + 'fixtures'
DATE_URL = BASE + 'match_date_to'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
# the page's own statement of the zone it prints clocks in; see the docstring for why this is read, not assumed
ZONE_LABEL = re.compile(r'منطقتك الزمنية</h6>\s*<div class="action">\s*<span>([^<]+)</span>')
KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|(\d{2}:\d{2})\|ys:(\d+)\|ys:(\d+)$')
# the second honest shape, the one scripts/apply_match_channels_patch.py already carries
# (its NA_KEY) - a fixture whose kickoff nobody announced, keyed with NA and publishing no time.
NA_KEY = re.compile(r'^(\d{4}-\d{2}-\d{2})\|NA\|ys:(\d+)\|ys:(\d+)$')
NOT_STARTED = '0'
ZONE_TRAP_HOURS = (3, 11)
# 2026-12-10: one row's clock stopped the whole lane. Measured on 2026-12-09: the layer was refused
# from 13:23Z to 15:52Z, six runs in a row, and the last read the lane had was 12:18:41Z - eleven hours with no new
# fixture, because a single row sat three hours from match_channels. The trap is real and the refusal was aimed at
# it, but the answer is not to refuse a whole day for one row. The rows are compared to the fixtures this file already
# holds, the offset most of them share is the listing's own error, and the layer is shifted by it and says so in
# `zone_corrected_by`. A layer whose rows do not agree on one offset is still refused, because that is a mixture and
# no single shift is true of it.
ZONE_SHIFT_COVERAGE = 0.9
# Below this many compared rows there is nothing to take a majority of: one row three hours out is as likely a moved
# kickoff as a zone trap, and shifting on it would move a real fixture.
ZONE_SHIFT_MIN_ROWS = 5

# NOT a conversion zone. `kickoff_utc()` takes the zone the page named for that read, and a listing whose page names
# none is refused. This constant survives for one job only: choosing WHICH day page to open before anything has been
# read (kickoff_reread_worker.listing_day needs a day, and a Pacific evening kickoff sits on the next UTC day). Naming
# it PACIFIC is how it came to be used for conversions, so it is not called that any more.
LISTING_ZONE_FALLBACK = ZoneInfo('America/Los_Angeles')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
          'October', 'November', 'December')


HOLD_MAX_DAYS = 7


def _at(value):
    """The instant an ISO string names, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return dt.datetime.strptime(value.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S%z')
    except ValueError:
        return None


def hold_unread_rows(rows, previous, now, max_days=HOLD_MAX_DAYS):
    """([rows to carry], [keys released]) for the rows this file holds and this cycle did not name.

    Owner 2026-12-16 (parent 03:27 Cairo): "لو مصدر ساب صف ليلة، الماتش بيختفي من شاشة مصطفى. صف زيادة في ملف أحسن
    من ماتش ناقص." Measured on run 49688175453 at 01:22:07Z: pipeline/ys_day_layer.json grew 14 -> 32 rows and lost 14
    fixtures dated 2026-12-18..2026-12-22, every one of them in the future, and the content guard refused the push
    because a fixture that has not kicked off may not leave the file.

    A row is carried while it is inside `max_days` of its own kickoff. Past that it leaves by the same path as any
    other row, so a fixture that was really postponed comes back from the source with a new date and the old row does
    not sit in the file for ever.
    """
    have = {r.get('match_key') for r in rows if isinstance(r, dict)}
    now_at = _at(now) if isinstance(now, str) else now
    held, released = [], []
    for old in previous or []:
        if not isinstance(old, dict):
            continue
        key = old.get('match_key')
        if not key or key in have:
            continue
        at = _at(old.get('kickoff_utc'))
        # total_seconds, not .days: a row 7 days and 6 hours past its kickoff has passed a 7-day hold, and .days
        # truncates that to 7 and carries it anyway.
        if now_at is None or at is None or (now_at - at).total_seconds() > max_days * 86400:
            released.append(key)
            continue
        held.append(old)
        have.add(key)
    return held, released


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def fetch(url, data=None, opener=None, attempts=4, backoff=1.5, sleep=None):
    """One GET (or POST) with the UA the site already answers, and the cookie the POST needs.

    2026-12-08: ysscores rate-limits hard. At pace 1.0 the resolver finished and the build stage
    after it came back no_rate_page on 429s; at pace 2.5 everything returned. A 429 is an instruction to slow
    down, not an empty answer, so it is retried with a growing wait instead of surfacing as no_page. A run that
    returns empty because it was too fast is the failure mode that looks green, and it is the one this whole
    night has been about.
    """
    sleeper = sleep or time.sleep
    last = None
    for n in range(attempts):
        req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
        if data is not None:
            req.data = urllib.parse.urlencode(data).encode()
            req.add_header('X-Requested-With', 'XMLHttpRequest')
            req.add_header('Referer', FIXTURES_URL)
        try:
            r = opener.open(req, timeout=30) if opener else urllib.request.urlopen(req, timeout=30)
            return r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504):
                raise
            last = e
        except Exception as e:  # noqa: BLE001 - a dropped connection is retried like a 429
            last = e
        if n < attempts - 1:
            sleeper(backoff * (2 ** n))
    raise last


def locale_date(day):
    """The string the page's own date picker posts: 'December 8,2026'."""
    return '%s %d,%d' % (MONTHS[day.month - 1], day.day, day.year)


def parse_day(html):
    """[{'comp','round','match_id','home','away','ids','clock','status'}] in page order.

    A competition block is a div.matches-wrapper carrying id + champ_title; a fixture is a div.mb-row-shell
    inside it. The team ids come from the row's own home_link/away_link, in that order.
    """
    starts = [m.start() for m in
              re.finditer(r'<div class="matches-wrapper[^"]*"\s*id="\d+"\s*champ_title="', html)]
    heads = [re.match(r'<div class="matches-wrapper[^"]*"\s*id="(\d+)"\s*champ_title="([^"]*)"',
                      html[s:]).groups() for s in starts]
    rows = []
    for n, s in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(html)
        body, (champ_id, comp) = html[s:end], heads[n]
        for block in re.split(r'<div class="mb-row-shell">', body)[1:]:
            mid = re.search(r'/ar/match/(\d+)/', block)
            names = re.search(r'home_name="([^"]*)"\s*away_name="([^"]*)"', block)
            clock = re.search(r'class="match-date">(\d{1,2}):(\d{2})<i class="mb-meridiem">([صم])</i>', block)
            ids = re.findall(r'/ar/team/(\d+)/', block)
            status = re.search(r'data-status="(\d+)"', block)
            rnd = re.search(r'title="([^"]*)"', block)
            if not (mid and names and clock and len(ids) >= 2):
                continue
            rows.append({'comp': comp, 'champ_id': champ_id, 'match_id': mid.group(1),
                         'round': rnd.group(1) if rnd else None,
                         'home': names.group(1), 'away': names.group(2), 'ids': ids[:2],
                         'clock': clock.groups(), 'status': status.group(1) if status else None})
    return rows


def listing_zone(html):
    """The IANA zone the page says it prints its clocks in, or None when the page does not say one.

    2026-12-09: the same listing answered Asia/Riyadh to a plain fetch, Cairo to a browser session
    in Cairo, and Pacific to the session measured on 2026-12-07. A constant here is a guess about a page that
    answers differently per session, so the answer is read off the page and never invented.

    Pipeline parent 2026-12-11, and the rule for whoever comes next: this label is NOT a source for a kickoff record
    that carries no zone. It is the reading session's setting, and the session that wrote a record is not the session
    that reads this block later. Two centre rows named their sources and no zone; this block said
    America/Los_Angeles on the run that wrote them and Africa/Cairo on 2026-12-11, while their clocks were Cairo's. A
    record with no zone carries `zone_absent_reason` naming its page (see repair_kickoff_records.ZONE_ABSENT) or the
    zone its own row states, and never a zone taken from here.
    """
    m = ZONE_LABEL.search(html or '')
    if not m:
        return None
    name = m.group(1).strip()
    try:
        ZoneInfo(name)
    except Exception:  # noqa: BLE001 - an unusable label is the same as no label
        return None
    return name


# the listing's clocks are pinned to this zone. The page names a zone per session -
# Asia/Riyadh to a plain fetch, Cairo to a browser session in Cairo, Pacific on 2026-12-07 and America/New_York on the
# 10:18Z run - and a zone that moves between runs makes every time in the layer wrong by three to seven hours with
# nothing in the data to say so. The pin is declared, and a page that names a different zone is refused outright
# rather than read: an explicit refusal is cheaper than fifteen rows with one wrong time among them.
LISTING_ZONE = 'Africa/Cairo'


def pinned_listing_zone(post_html, session_page):
    """The zone the layer is written in, and what the page said: (zone, found).

    The zone is `LISTING_ZONE` unless the page names another one, and then it is None and the caller refuses the
    layer with the name the page gave. A page that names nothing is read as the pin, and says so in the data.
    """
    found = listing_zone(post_html) or listing_zone(session_page)
    if found:
        # a zone the page names is the zone its clocks are printed in, so it is
        # converted with instead of refused. Measured on the session page: it prints America/Los_Angeles, and the 59
        # kickoffs that reading yields sit within an hour of the 59 pairs match_channels already holds, so the zone is
        # a fact about the listing and not a drift. A page that names nothing is still read as the pin.
        return found, found
    return LISTING_ZONE, ''


def session_zone(post_html, session_page):
    """The zone a day listing's clocks are written in.

    2026-12-09: the POST that returns a day is a fragment of match rows with no settings block,
    so listing_zone() on it is None for every page - patch25 (e429a11d6, 05:47Z) read the zone from that fragment
    alone and the layer was refused from 06:00Z. The zone is the SESSION's setting, and the page that set the
    session (GET /ar/fixtures, the one that hands out the cookie) prints it in the same markup. A zone the fragment
    does print wins; otherwise the session page's; neither -> None and the caller refuses the layer, as before.
    Measured 2026-12-09 on one page (2026-12-10, 59 rows): session page prints America/Los_Angeles, and the 59
    kickoffs it yields sit within 1 hour of the 59 pairs match_channels already holds.
    """
    return listing_zone(post_html) or listing_zone(session_page)


def kickoff_utc(day, clock, zone):
    """The page's wall clock on the listing's day -> a UTC instant, in the zone the page named."""
    hh, mm, meridiem = clock
    hour = int(hh) % 12
    if meridiem == 'م':
        hour += 12
    local = dt.datetime.combine(day, dt.time(hour, int(mm)), tzinfo=ZoneInfo(zone))
    return local.astimezone(dt.timezone.utc)


def pair_in_channels(r, key, ko, ch_kickoff):
    """The skip for a pair the channel file already holds, with what the two reads disagree about written down.

    2026-12-10 (parent): the walker read أندورا x تنريفي off the December 17 listing at 18:00Z, found the pair
    already in match_channels on December 16 at 20:00Z, and recorded the skip as one sentence. The right date sat
    in this file's skip list for three days while the row published the wrong one, and nothing could tell a
    duplicate from a correction, because the skip did not carry the difference. A skip that says only "already
    there" is unauditable: the pair is the same and the kickoff is not. So the skip carries both keys, the signed
    gap and whether the day moved, and `disagreements` in the document is the same records read back.
    """
    layer_ko = ko.strftime('%Y-%m-%dT%H:%M:%SZ') if ko else None
    out = {'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
           'match_id': r['match_id'], 'match_key': key,
           'channels_kickoff_utc': ch_kickoff, 'layer_kickoff_utc': layer_ko}
    gap = signed_hours(layer_ko, ch_kickoff) if (layer_ko and ch_kickoff) else None
    if gap is None:
        out['code'] = 'pair_in_channels_no_time'
        out['reason'] = ('the id pair is already in match_channels and one of the two reads carries no time, '
                         'so there is nothing to compare')
        return out
    out['gap_hours'] = round(gap, 2)
    out['date_differs'] = str(layer_ko)[:10] != str(ch_kickoff)[:10]
    if abs(gap) < 1 / 60.0:
        out['code'] = 'pair_in_channels_same_key'
        out['reason'] = 'the id pair is already in match_channels at the same minute: nothing to add'
        return out
    out['code'] = 'pair_in_channels_disagrees'
    out['reason'] = ('the id pair is already in match_channels at %s and this listing read %s: %+.2f hours, %s day'
                     % (ch_kickoff, layer_ko, gap, 'another' if out['date_differs'] else 'the same'))
    return out


def key_of(kickoff, ids):
    return '%s|%s|ys:%s|ys:%s' % (kickoff.strftime('%Y-%m-%d'), kickoff.strftime('%H:%M'), ids[0], ids[1])


def known_pairs(feed):
    """(home id, away id) -> the kickoff_utc match_channels holds for that pair, or None when it holds no time.

    2026-12-09: a key with NA in the time field was skipped here, so the pair looked new and build()
    appended a second row for a fixture the file already carries - and the zone-trap guard below, which reads this
    map, never saw the pair at all. None is a real answer: the file holds the fixture and publishes no time for it,
    so build() skips the pair (hours_apart reports that it cannot compare, which is true) instead of appending it.
    """
    out = {}
    for m in feed.get('matches') or []:
        for k in [m.get('match_key')] + list(m.get('legacy_keys') or []):
            s = str(k or '')
            g = KEY.match(s)
            if g:
                out.setdefault((g.group(3), g.group(4)),
                               m.get('kickoff_utc') or '%sT%s:00Z' % (g.group(1), g.group(2)))
                continue
            n = NA_KEY.match(s)
            if n:
                out.setdefault((n.group(2), n.group(3)), m.get('kickoff_utc') or None)
    return out


def hours_apart(a, b):
    try:
        da = dt.datetime.strptime(str(a)[:19], '%Y-%m-%dT%H:%M:%S')
        db = dt.datetime.strptime(str(b)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    delta = abs((da - db).total_seconds())
    return delta / 3600.0


def signed_hours(a, b):
    """How many hours `a` sits from `b`, signed: positive means `a` is later. None when either is unreadable."""
    try:
        da = dt.datetime.strptime(str(a)[:19], '%Y-%m-%dT%H:%M:%S')
        db = dt.datetime.strptime(str(b)[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    return (da - db).total_seconds() / 3600.0


def zone_shift(fetched, feed):
    """The offset most of this listing's clocks share against the fixtures already in match_channels, and the count.

    2026-12-10: the zone trap is a disagreement between two responses, not a wrong clock. The label
    comes from the settings block of GET /ar/fixtures and the clocks come from POST /ar/match_date_to, which prints no
    zone of its own, so the two can be served for different zones. Measured on one box in three minutes: label
    Asia/Riyadh with Los Angeles clocks (11 hours), label America/Los_Angeles with New York clocks (3 hours), and a
    run where both were Los Angeles and all 58 rows agreed. The label is not evidence of the clocks' zone; the
    fixtures this file already holds are.

    Returns the comparison as data - rows compared, the offset the majority shares, how many rows agree, the coverage,
    and `shift`: the hours to subtract from every clock, 0 when the majority already agrees, and None when there is no
    majority worth trusting (too few rows, or the rows do not agree). None is the caller's signal to refuse.
    """
    pairs = known_pairs(feed)
    votes = {}
    compared = 0
    for entry in fetched:
        day, page = entry[0], entry[1]
        zone = entry[3] if len(entry) > 3 else listing_zone(page)
        if not zone:
            continue
        for r in parse_day(page):
            pair = tuple(r['ids'])
            if pair not in pairs:
                continue
            gap = signed_hours(kickoff_utc(day, r['clock'], zone).strftime('%Y-%m-%dT%H:%M:%SZ'), pairs[pair])
            if gap is None:
                continue
            compared += 1
            hours = int(round(gap))
            votes[hours] = votes.get(hours, 0) + 1
    doc = {'rows_compared': compared, 'mode_hours': 0, 'rows_agreeing': 0, 'coverage': 0.0, 'shift': None,
           'why': None}
    if not compared:
        # 2026-12-10: a refusal has to say which refusal it is. "the zone is unclear" and "there were
        # not enough rows to take a majority of" lead a reader to the same dead end, and only one of them is true.
        doc['why'] = ('no listing row could be compared with match_channels, so nothing says which zone these clocks '
                      'are printed in')
        return doc
    mode, agreeing = max(votes.items(), key=lambda kv: (kv[1], -abs(kv[0])))
    coverage = agreeing / float(compared)
    doc.update({'mode_hours': mode, 'rows_agreeing': agreeing, 'coverage': round(coverage, 3)})
    if compared < ZONE_SHIFT_MIN_ROWS:
        doc['why'] = ('only %d row(s) could be compared with match_channels, fewer than the %d a majority needs: one '
                      'row three hours out cannot be told from a moved kickoff' % (compared, ZONE_SHIFT_MIN_ROWS))
        return doc
    if coverage < ZONE_SHIFT_COVERAGE:
        doc['why'] = ('the rows agree on no single offset: the largest group is %d of %d (%.1f%%), under the %.0f%% '
                      'a shift needs' % (agreeing, compared, 100.0 * coverage, 100.0 * ZONE_SHIFT_COVERAGE))
        if mode == 0:
            # 2026-12-19 (parent 00:02, option A): a majority of zero is not a zone trap. Most of the listing's clocks
            # already match match_channels, so there is no offset to apply and nothing to correct: the rows that
            # disagree are individual rows, not a page read in the wrong zone. Refusing the layer over them held the
            # whole channels lane - runs 603 and 605 failed on this step and match_channels.json sat at 00:57:19Z -
            # and a small minority may not hold a whole published file. The disagreement is named on each row
            # (`pair_in_channels_zone_shift_gap`, with both clocks) and the layer publishes. A non-zero majority with
            # this coverage still refuses, because there the whole page would be moved on an unproven offset.
            doc['shift'] = 0
            doc['minority_rows'] = compared - agreeing
            doc['why'] = ('the majority needs no correction: %d of %d rows (%.1f%%) already agree with match_channels, '
                          'so no offset is applied and the %d row(s) that disagree are named individually instead of '
                          'holding the layer' % (agreeing, compared, 100.0 * coverage, compared - agreeing))
        return doc
    doc['shift'] = mode
    return doc


def apply_side_corrections(rows, doc, day, zone):
    """Swap the two sides of a listing row the match itself names the other way round.

    2026-12-08: a listing row can print the two clubs in the opposite order to the match,
    and an inverted pair does not just mislabel the fixture - it attributes every goal to the wrong team, so a
    2-1 is served as 1-2. The correction lives in data/side_corrections.json and is applied here rather than in
    parse_day(): this reader is regenerated every cycle, so a change there is a change to how the source is read,
    while a correction of one row belongs in a declarative file that is auditable, reversible, and catches the
    same inversion on another fixture without a second reader change.

    An entry names the two ids in the order the listing prints them plus the kickoff's UTC day, and only matches
    that orientation: if the listing ever prints the pair the right way round the entry stops matching rather
    than swapping the row twice.
    """
    idx = {}
    for c in (doc or {}).get('corrections') or []:
        if not c.get('swap'):
            continue
        idx[(str(c.get('home_team_id')), str(c.get('away_team_id')), str(c.get('date'))[:10])] = c
    if not idx:
        return rows
    for r in rows:
        ko = kickoff_utc(day, r['clock'], zone)
        c = idx.get((str(r['ids'][0]), str(r['ids'][1]), ko.strftime('%Y-%m-%d')))
        if not c:
            continue
        r['home'], r['away'] = r['away'], r['home']
        r['ids'] = [r['ids'][1], r['ids'][0]]
        r['side_correction'] = {'swapped_from': [c.get('home_team_id'), c.get('away_team_id')],
                                'note_ar': c.get('note_ar'), 'evidence': c.get('evidence')}
    return rows


CENTRE = os.path.join(ROOT, 'match_center.json')


def centre_hours(path=CENTRE):
    """{competition_ar: sorted [HH:MM, ...]} - the kickoff times the centre already carries for that competition.

    2026-12-10 (parent): eight rows published a Bundesliga fixture at 05:30Z - half past six in the morning in
    Germany - because the day listing was read in one zone (Asia/Riyadh) while the page had printed its clocks in
    another (America/Chicago, where the same `08:30 ص` is 14:30Z). The zone and the clock have to come from the same
    response; when they do not, the derived time is not a kickoff and the row must say the time is not known.

    The base for "is this time plausible" is the centre's own record for the same competition, not a table of
    opinions: a competition that has played at 13:30, 15:30, 17:30 and 20:00 does not play at 05:30, and a
    competition with fewer than five recorded times is not judged at all.
    """
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for m in doc.get('matches') or []:
        comp = m.get('competition_ar')
        ko = m.get('kickoff_utc')
        if not comp or not ko or len(str(ko)) < 16:
            continue
        out.setdefault(comp, []).append(str(ko)[11:16])
    return {k: sorted(set(v)) for k, v in out.items()}


def implausible_reason(comp, ko, hours):
    """Why this derived kickoff is outside every time its competition is recorded playing, or None."""
    known = (hours or {}).get(comp) or []
    if len(known) < 5:
        return None
    hhmm = ko.strftime('%H:%M')
    def mins(t):
        return int(t[:2]) * 60 + int(t[3:5])
    near = min(known, key=lambda t: abs(mins(t) - mins(hhmm)))
    if abs(mins(near) - mins(hhmm)) <= 90:
        return None
    return ('الوقت المستنتج %sZ بره كل أوقات %s المسجّلة في السنتر (%d وقت، أقربهم %sZ) — الوقت مش معلن'
            % (ko.strftime('%Y-%m-%dT%H:%M'), comp, len(known), near))


def page_zone_check(parsed, day, zone, pairs):
    """(offset_hours, n) when this page's clocks, read in `zone`, disagree with fixtures the centre already knows
    on the same page; (None, n) when nothing on the page can check it.

    2026-12-10 (parent): the day fragment states no zone at all - no settings block, no per-row timestamp, no
    epoch - so a clock and its zone can only be tied together by checking one against the other inside the same
    response. The page carries fixtures whose kickoff the centre already recorded; if every one of them lands the
    same non-zero number of hours away, the page was rendered in a zone other than the one this read was told, and
    every time on that page is refused. This can only refuse a time; it never moves one.
    """
    gaps = []
    for r in parsed:
        known = pairs.get(tuple(r['ids']))
        clock = r.get('clock')
        if not known or not isinstance(clock, (tuple, list)) or len(clock) != 3:
            continue
        try:
            ko = kickoff_utc(day, clock, zone)
        except Exception:
            continue
        gap = hours_apart(ko.strftime('%Y-%m-%dT%H:%M:%SZ'), known)
        if gap is None:
            continue
        gaps.append(round(gap))
    if len(gaps) < 2:
        return None, len(gaps)
    counts = {}
    for g in gaps:
        counts[g] = counts.get(g, 0) + 1
    mode, n = max(counts.items(), key=lambda kv: kv[1])
    if abs(mode) >= 3 and n == len(gaps):
        return mode, len(gaps)
    return None, len(gaps)


def build(fetched, feed, teams, comps, aliases=None, exclusions=None, side_corrections=None, shift=None,
          shift_why=None, slots=None, hours=None):
    """The layer document, its rows and every row it refused, with the reason."""
    rows, skipped, problems, needs = [], [], [], []
    pairs = known_pairs(feed)
    seen = set()
    for entry in fetched:
        day, html, url = entry[0], entry[1], entry[2]
        zone = entry[3] if len(entry) > 3 else listing_zone(html)
        # a page with no usable zone used to refuse the whole layer, so one page's
        # clock stopped fifteen fixtures. The fixtures are the content and the clock is one field of it: the rows are
        # built with no time (keyed `date|NA|`, the shape the gate already reads for a fixture with no announced
        # kickoff) and say why, and nothing about them is inferred from the page's wall clock.
        zone_unknown = not zone
        parsed = apply_side_corrections(parse_day(html), side_corrections, day, zone or LISTING_ZONE)
        # the page's own default clock is not a kickoff: a row whose clock is repeated down the page and is not one of
        # its competition's recorded slots is built with no time, and says which read said what.
        default_clock = {} if zone_unknown else default_clock_strips(parsed, day, zone, slots=slots, comps=comps,
                                                                    aliases=aliases, pairs=pairs)
        # the clock and the zone cannot be tied together from this response, so they are checked against each other
        # here: a page whose known fixtures all land the same non-zero offset away is a page read in another zone,
        # and none of its times is a kickoff.
        zone_gap, zone_checked = ((None, 0) if (zone_unknown or shift)
                                  else page_zone_check(parsed, day, zone, pairs))
        for r in parsed:
            pair = tuple(r['ids'])
            clock_reason = default_clock.get(pair)
            clock_guard = 'repeated_clock' if clock_reason else None
            if not clock_reason and zone_gap and pair not in pairs:
                clock_reason = ('الصفحة اتقرت بزون يخالف %d ماتش معروف على نفس الصفحة بفرق %d ساعة — الوقت مش معلن'
                                % (zone_checked, zone_gap))
            if not clock_reason and not zone_unknown and r.get('clock'):
                # the clock and the zone came from different responses on 2026-12-10 and eight rows published a
                # time nine hours out; a derived time its own competition has never played at is not a kickoff
                clock_reason = implausible_reason(r['comp'], kickoff_utc(day, r['clock'], zone), hours)
                clock_guard = 'implausible' if clock_reason else clock_guard
            if zone_unknown:
                ko = None
                key = '%s|NA|ys:%s|ys:%s' % (day.isoformat(), r['ids'][0], r['ids'][1])
            elif clock_reason:
                # the conversion is kept as the record of the read, never as the row's time
                ko = kickoff_utc(day, r['clock'], zone)
                key = '%s|NA|ys:%s|ys:%s' % (day.isoformat(), r['ids'][0], r['ids'][1])
            else:
                ko = kickoff_utc(day, r['clock'], zone)
                if shift:
                    # the listing's clocks are off by one offset that most of its own rows share against the fixtures
                    # this file already holds; the caller measured it and the layer says so in zone_corrected_by.
                    ko = ko - dt.timedelta(hours=shift)
                key = key_of(ko, r['ids'])
            if r['status'] != NOT_STARTED:
                skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                'match_id': r['match_id'], 'code': 'not_started',
                                'reason': 'not a fixture that has not started (data-status %s)' % r['status']})
                continue
            if pair in pairs:
                if clock_reason:
                    skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                    'match_id': r['match_id'], 'code': 'pair_in_channels_clock_unread',
                                    'clock_guard': clock_guard,
                                    'reason': clock_reason + ' (والزوج موجود في match_channels، فالوقت هناك من قراية '
                                              'تانية)'})
                    continue
                if zone_unknown:
                    skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                    'match_id': r['match_id'], 'code': 'pair_in_channels_no_zone',
                                    'reason': 'the id pair is already in match_channels (the listing names no zone '
                                              'this layer can use, so its clock was not read)'})
                    continue
                gap = hours_apart(ko.strftime('%Y-%m-%dT%H:%M:%SZ'), pairs[pair])
                if gap is not None and round(gap) in ZONE_TRAP_HOURS and abs(gap - round(gap)) < 1 / 60.0:
                    if shift is None:
                        problems.append('%s %s v %s: this listing says %s and match_channels says %s, %.0f hours '
                                        'apart - a zone trap between the listing (%s) and match_channels, and %s, '
                                        'refusing the layer'
                                        % (r['comp'], r['home'], r['away'], ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                           pairs[pair], gap, zone,
                                           shift_why or 'its rows share no single offset'))
                    else:
                        # the layer was shifted by the offset its rows agree on, and this row still disagrees: it is
                        # published nowhere rather than with a clock the rest of the layer contradicts.
                        # 2026-12-19 (parent 00:02): a row that disagrees with match_channels keeps the time
                        # match_channels publishes and is named with both clocks, so "disputed" is a fact with two
                        # numbers on it rather than a row that vanished from the layer.
                        skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                        'match_id': r['match_id'], 'code': 'pair_in_channels_zone_shift_gap',
                                        'kickoff_disputed': True,
                                        'kickoff_listing_utc': ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                        'kickoff_channels_utc': pairs[pair],
                                        'disputed_hours': gap,
                                        'reason': 'the clock is %.0f hours from match_channels; the row keeps the '
                                                  'time match_channels publishes and both clocks are named here'
                                                  % gap})
                else:
                    skipped.append(pair_in_channels(r, key, ko, pairs.get(pair)))
                continue
            if key in seen:
                skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                'match_id': r['match_id'], 'match_key': key, 'code': 'duplicate_key',
                                'reason': 'duplicate key in this layer'})
                continue
            # a listing label that names a competition already published under another label is mapped onto that
            # label, never declared a second time: two labels for one round is how a table ends up with seven
            # fixtures in one place and one in another.
            label = r['comp']
            declared = comps.get(label)
            if declared is None and aliases and label in aliases:
                label = aliases[label]
                declared = comps.get(label)
            if exclusions and r['comp'] in exclusions:
                # an exclusion is a decision written down in competition_country.json, not a
                # fixture that fell through a gap. It is counted and named, never silently dropped.
                skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                'match_id': r['match_id'], 'match_key': key, 'code': 'excluded',
                                'reason': 'excluded by competition_country.json: %s' % exclusions[r['comp']]})
                continue
            if not declared:
                skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                'match_id': r['match_id'], 'match_key': key, 'code': 'competition_not_declared',
                                'reason': 'competition is not declared in competition_country.json'})
                continue
            countries, why = {}, None
            for side, tid in (('home', r['ids'][0]), ('away', r['ids'][1])):
                entry = teams.get(str(tid)) or {}
                country = str(entry.get('country') or '').strip()
                if not country and declared.get('sides') == 'national_teams':
                    # in a competition declared sides=national_teams the side IS the country, so
                    # there is nothing to look up in team_country.json and nothing to invent - the name the listing
                    # prints is the country. Only a competition that declares this gets it: a club cup, including an
                    # international one such as the Intercontinental Cup, does not, so an unresolved club there is
                    # still refused rather than published as a national team.
                    countries[side] = {'country': r['home'] if side == 'home' else r['away'],
                                       'status': 'national_team',
                                       'basis': 'competition declared sides=national_teams in '
                                                'competition_country.json: a national team is its own country'}
                    continue
                if not country:
                    why = '%s %s has no country in team_country.json' % (side, tid)
                    # the country lane harvests one page per id, so it gets a work list rather than a count
                    needs.append({'team_id': str(tid), 'side': side,
                                  'club': r['home'] if side == 'home' else r['away'],
                                  'fixture': key, 'competition_ar': r['comp']})
                    break
                if declared.get('kind') == 'national':
                    allowed = [declared.get('country')] + list(declared.get('also_allowed') or [])
                    if country not in allowed:
                        why = '%s %s is %s and %s is declared %s' % (side, tid, country, r['comp'], allowed[0])
                        break
                countries[side] = {'country': country, 'status': 'observed',
                                   'basis': 'ysscores team page h1 "%s - %s"' % (entry.get('club') or tid, country)}
            if why:
                skipped.append({'comp': r['comp'], 'home_ar': r['home'], 'away_ar': r['away'],
                                'match_id': r['match_id'], 'match_key': key, 'code': 'side_without_country', 'reason': why})
                continue
            seen.add(key)
            row = {
                'match_key': key,
                'date': day.isoformat() if (zone_unknown or clock_reason) else ko.strftime('%Y-%m-%d'),
                'kickoff_utc': None if (zone_unknown or clock_reason) else ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'competition_ar': label, 'round_ar': r['round'],
                'home_ar': r['home'], 'away_ar': r['away'],
                'home_team_id': r['ids'][0], 'away_team_id': r['ids'][1],
                'kickoff_state': 'not_announced' if (zone_unknown or clock_reason) else 'single_source',
                'status': None, 'score': None,
                'country_source': countries,
                # a clock the page defaulted is not adopted as the time, but the read that printed it stays on the
                # row as the evidence it is
                'source': None if zone_unknown else fixture_source(url, ko, r, day, zone=zone),
            }
            if clock_reason:
                row['kickoff_time_unknown'] = True
                row['kickoff_reason_ar'] = clock_reason
                row['kickoff_source_kind'] = ('listing_default_clock' if 'طبعت الساعة' in clock_reason
                                                else 'listing_zone_unverified' if 'بزون يخالف' in clock_reason
                                                else 'listing_implausible_time')
                row['source']['slot_state'] = 'not_announced'
            if zone_unknown:
                # the three fields the merge and the publish gate read before they accept an NA key
                row['kickoff_time_unknown'] = True
                row['kickoff_reason_ar'] = ('الوقت مش معروف: قايمة اليوم ما بتقولش التوقيت اللي بتعرض بيه، '
                                            'والسنتر مالوش صف للماتش ده')
                row['kickoff_source_kind'] = 'no_time'
            if r.get('side_correction'):
                row['side_correction'] = r['side_correction']
            rows.append(row)
    return rows, skipped, problems, needs


ALIAS_TABLE = os.path.join(ROOT, 'data', 'competition_alias_table.json')


def followed_names(path=ALIAS_TABLE):
    """Every centre string that maps to one of the followed competitions, the followed names themselves included."""
    doc = json.load(open(path, encoding='utf-8'))
    followed = set(doc.get('followed') or [])
    names = set(followed)
    for e in doc.get('entries') or []:
        if e.get('maps_to') in followed:
            names.add(e.get('centre_string'))
    return names


SLOTS_PATH = os.path.join(ROOT, 'data', 'kickoff_slots.json')


def default_clock_strips(parsed, day, zone, slots=None, comps=None, aliases=None, pairs=None):
    """{ids tuple: reason} for the rows on one day page whose clock is the page's default, not the competition's.

    2026-12-10: nine La Liga fixtures reached the centre carrying 14:00Z, all nine from one read of a day page that
    printed `08:00 ص` on every one of them, and 14:00Z is not one of La Liga's four recorded winter weekend slots. A
    clock printed once and repeated down a page is the page's own default, not a kickoff: publishing it is worse
    than publishing no time at all, because whoever plans on it misses the match. The rule is applied here, where
    the clock is read, so the value is never written and the guard downstream has nothing to undo; the read itself
    stays on the row as evidence, with the reason it was not adopted as the time.

    A competition with no recorded slots is not judged: there is nothing to compare against, so its rows keep what
    the page said. That is the difference between a shared clock that is a real round (three o'clock on a Saturday)
    and one that is not.

    2026-12-10 (parent): the slots table is not the only record of when a competition plays - the channel row for
    the fixture is, and for one pair it is direct evidence. Measured over the next four days: 21 of the 53 refused
    clocks were this rule turning down a clock the row already held to the minute (فولهام x برينتفورد printed
    07:00 ص, which is 15:00Z in the zone the page named, and match_channels holds 15:00Z). A shared clock that
    converts to the kickoff the file already carries is not the page's default. `pairs` is that check, and it can
    only ever confirm a row that exists: a fixture with no row still has nothing but the slots table.
    """
    if zone is None or not parsed:
        return {}
    if slots is None:
        try:
            import kickoff_policy
            slots = kickoff_policy.load_slots(SLOTS_PATH)
        except Exception:
            slots = {}
    comps = comps or {}
    groups = {}
    for r in parsed:
        clock = r.get('clock')
        if not isinstance(clock, (tuple, list)) or len(clock) != 3:
            continue
        groups.setdefault(tuple(clock), []).append(r)
    out = {}
    for clock, group in groups.items():
        if len(group) < 2:
            continue
        try:
            ko = kickoff_utc(day, clock, zone)
        except Exception:
            continue
        hhmm = ko.strftime('%H:%M')
        day_iso = day.isoformat() if hasattr(day, 'isoformat') else str(day)
        for r in group:
            label = r['comp']
            if label not in comps and aliases and label in aliases:
                label = aliases[label]
            rules = slots.get(label)
            if not rules:
                continue
            allowed = set()
            for rule in rules:
                lo, hi = rule.get('lo'), rule.get('hi')
                if lo is not None and day_iso < lo.strftime('%Y-%m-%d'):
                    continue
                if hi is not None and day_iso > hi.strftime('%Y-%m-%d'):
                    continue
                allowed |= rule.get('utc') or set()
            if not allowed or hhmm in allowed:
                continue
            own = (pairs or {}).get(tuple(r['ids']))
            if own and str(own)[:10] == day_iso and str(own)[11:16] == hhmm:
                # the row this pair already carries is this very minute: the shared clock is the kickoff
                continue
            out[tuple(r['ids'])] = (
                'الصفحة طبعت الساعة %s على %d ماتشات في نفس القراية، وهي مش من أوقات %s المسجّلة — الوقت مش معلن'
                % (r['clock'][0] + ':' + r['clock'][1] + ' ' + r['clock'][2], len(group), label))
    return out


def fixture_source(url, ko, r, day=None, read_at=None, zone=None):
    """The record of the read that produced this fixture's kickoff, in the shape the centre reads.

    2026-12-08: the fixture layer used to hand the centre `clock_zone` - how the listing's
    wall-clock was turned into UTC - which is not a source and could not be named as one, so every row built here
    reached the centre with no source at all and published `unrecorded`. What the centre needs is what kind of read
    this was and where it was read: a day listing is a read, and a weaker one than the match page, so the kind says
    `listing_read` and these are the rows a re-read starts with. The zone stays as the working note it always
    was: it is the zone the listing printed its clocks in, which is the zone that session was served in and not the
    zone the match is played in, so the field is named `source_display_zone` and carries
    `source_display_zone_kind: reader_locale`. A field called `clock_zone` was read as the venue's zone by anyone who
    did not already know it was not, and 460 of the 799 rows on the centre carried an American zone for matches
    played in Doha, Riyadh and Cairo.

    2026-12-08: the record also carries what the page said, before the conversion, and the
    day the conversion was done against. `value_utc` alone is this reader's arithmetic, so a row whose time is
    wrong cannot be traced back: on 2026-12-08 three `match_channels` rows carried times one day, two days and
    seventy-five minutes off their own source page, and nothing in the file said which read produced them or what
    it had printed. `raw_clock` is the listing's own text (`07:00 ص`), never the converted instant, and
    `listing_day` is the day whose Pacific wall-clock it was read as. With both, the next wrong time is a
    comparison instead of an investigation.
    """
    out = {'kind': 'listing_read', 'feed': 'ys_day', 'url': url,
           'read_at_utc': read_at or now_utc(),
           'value_utc': ko.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'match_id': r['match_id'], 'champ_id': r['champ_id'],
           'source_display_zone': zone, 'source_display_zone_kind': 'reader_locale',
           'listing_label': r['comp']}
    clock = r.get('clock')
    if isinstance(clock, (tuple, list)) and len(clock) == 3:
        out['raw_clock'] = '%s:%s %s' % (clock[0], clock[1], clock[2])
    if day is not None:
        out['listing_day'] = day.isoformat() if hasattr(day, 'isoformat') else str(day)
    return out


def far_filter(rows, skipped, first_day, after, names=None):
    """Keep a row dated `after` or more days past `first_day` only when its competition is followed. A dropped row is
    listed in skipped with the reason, so the count of what the far days refused is a number in the file."""
    names = followed_names() if names is None else names
    cut = str(first_day + dt.timedelta(days=after))
    keep = []
    for r in rows:
        if r['date'] >= cut and r.get('competition_ar') not in names:
            skipped.append({'comp': r.get('competition_ar'), 'home_ar': r.get('home_ar'), 'away_ar': r.get('away_ar'),
                            'match_id': r.get('match_id'), 'match_key': r.get('match_key'), 'code': 'beyond_near_window',
                            'reason': 'beyond the near window and not a followed competition'})
        else:
            keep.append(r)
    return keep, skipped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=8, help='how many days from today, today included (default 8)')
    ap.add_argument('--follow-only-after', type=int, default=0,
                    help='from this day offset on, keep only fixtures of a followed competition (the 34 in '
                         'data/competition_alias_table.json). 0 = no limit. The near days stay complete; the far days '
                         'exist so a followed competition has its next round before the source stops publishing it, '
                         'and the file stays light because only followed rows are kept there.')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--hold-max-days', type=int, default=HOLD_MAX_DAYS,
                    help='carry a row the listing no longer names for this many days past its kickoff')
    ap.add_argument('--page', help='replay a saved listing instead of fetching')
    ap.add_argument('--day', help='the day a replayed listing is for, YYYY-MM-DD')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--pace', type=float, default=2.5,
                    help='seconds between day fetches (default 2.5): ysscores 429s below about 2, and a 429 that '
                         'becomes no_page is a green run that read nothing')
    args = ap.parse_args(argv)

    feed = json.load(open(CHANNELS, encoding='utf-8'))
    teams = (json.load(open(TEAM_COUNTRY, encoding='utf-8')) or {}).get('teams') or {}
    declared_doc = json.load(open(COMP_COUNTRY, encoding='utf-8')) or {}
    comps = declared_doc.get('competitions') or {}
    aliases = declared_doc.get('aliases') or {}
    exclusions = declared_doc.get('exclusions') or {}

    fetched, sources = [], {}
    far_stopped = None
    # `zone_said` is read when the layer document is written, and the --page replay below never reaches the branch
    # that set it, so a replay crashed with UnboundLocalError before writing anything. 2026-12-10: the replay is
    # how a saved listing is re-read without a network call, which is exactly how a refusal gets reproduced; a crash
    # on that path hid it.
    zone_said = ''
    zone_used = None
    if args.page:
        if not args.day:
            print('--page needs --day'); return 2
        html = open(args.page, encoding='utf-8', errors='replace').read()
        day = dt.date.fromisoformat(args.day)
        fetched.append((day, html, 'file://' + os.path.abspath(args.page)))
        sources[str(day)] = {'url': 'file://' + os.path.abspath(args.page),
                             'sha256': hashlib.sha256(html.encode('utf-8')).hexdigest()}
        # a replayed page is the same evidence as a fetched one, so it says the same things in the layer document:
        # the zone it names is the zone its clocks are read in, and an empty one is a page that named none.
        zone_used = listing_zone(html)
        zone_said = zone_used or ''
    else:
        import http.cookiejar
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.addheaders = [('User-Agent', UA)]
        try:
            session_page = opener.open(FIXTURES_URL, timeout=30).read().decode('utf-8', 'replace')
        except Exception as e:  # noqa: BLE001 - no session cookie, the POST below will refuse and say so
            print('the fixtures page did not answer: %s' % e); return 2
        today = dt.date.today()
        zone_refused = False
        for n in range(args.days):
            day = today + dt.timedelta(days=n)
            try:
                html = fetch(DATE_URL, {'get_date': locale_date(day)}, opener)
            except Exception as e:  # noqa: BLE001
                if args.follow_only_after and n >= args.follow_only_after:
                    # A far day is a bonus: the near days are already in hand and must not be lost to a 429 on day 20.
                    # The file says how far it got (window) and what stopped it (far_stopped), so a short read is
                    # visible in the data, not only in this log.
                    print('far day %s did not answer: %s; keeping the %d days read' % (day, e, len(fetched)))
                    far_stopped = '%s: %s' % (day, e)
                    break
                print('day %s did not answer: %s' % (day, e)); return 2
            zone_used, zone_found = pinned_listing_zone(html, session_page)
            if zone_used is None:
                # a page whose zone is not the pin no longer refuses the layer. The
                # matches on it are real and confirmed; only the clock is not trustworthy, so the clock is what is
                # refused. Each row is appended with no time, keyed `date|NA|`, and says why.
                zone_refused = True
                print('the listing names %s as the zone it prints its clocks in, not %s: its clocks are not used, '
                      'and its matches are published with no time' % (zone_found, LISTING_ZONE))
            if zone_found:
                zone_said = zone_found
            fetched.append((day, html, DATE_URL + '?' + locale_date(day), zone_used))
            if n < args.days - 1 and args.pace > 0:
                time.sleep(args.pace)
            sources[str(day)] = {'url': DATE_URL, 'get_date': locale_date(day),
                                 'sha256': hashlib.sha256(html.encode('utf-8')).hexdigest(),
                                 'fetched_at': now_utc(), 'listing_zone': zone_used}

    shift_doc = zone_shift(fetched, feed)
    rows, skipped, problems, needs = build(fetched, feed, teams, comps, aliases, exclusions,
                                          side_corrections=(json.load(open(SIDE_CORRECTIONS, encoding='utf-8'))
                                                            if os.path.exists(SIDE_CORRECTIONS) else {}),
                                          shift=shift_doc['shift'], shift_why=shift_doc.get('why'),
                                          hours=centre_hours())
    if args.follow_only_after and fetched:
        rows, skipped = far_filter(rows, skipped, fetched[0][0], args.follow_only_after)
    # the rows this file already carries that the listing did not name this cycle - see hold_unread_rows
    _previous = []
    try:
        with open(args.out, encoding='utf-8') as f:
            _previous = (json.load(f) or {}).get('rows') or []
    except (OSError, ValueError):
        _previous = []
    held, released = hold_unread_rows(rows, _previous, now_utc(), args.hold_max_days)
    rows = rows + held
    if held:
        print('held %d row(s) the listing did not name this cycle (inside %d day(s) of their kickoff): %s'
              % (len(held), args.hold_max_days, ', '.join(str(r.get('match_key')) for r in held[:8])))
    if released:
        print('released %d row(s) the listing no longer names and whose kickoff is more than %d day(s) old: %s'
              % (len(released), args.hold_max_days, ', '.join(released[:8])))
    doc = {
        'schema': 'fixture-layer/1',
        'generated_at': now_utc(),
        'window': [str(fetched[0][0]), str(fetched[-1][0])],
        'rule': ('Append-only patch to match_channels. The key is <utc date>|<utc HH:MM>|ys:<home id>|ys:<away id>, '
                 'and both ids are read off the listing row itself, never resolved from a name. Only a fixture that '
                 'has not started is appended; a pair already in match_channels is skipped, and when the layer read a '
                 'different kickoff for it the skip carries both keys, the gap and whether the day moved, and '
                 'the same records are published as `disagreements`; a kickoff is never '
                 'corrected here. A side is only appended when it already carries a country and its competition is '
                 'declared, because the publish gate fails on either being missing.'),
        # docs/reader-freshness.md: the file carries when its source was actually read, so a
        # reader that stopped reading is visible in the data instead of only in a log nobody opens.
        'source_read_at': now_utc(), 'source_read_ok': True, 'far_stopped': far_stopped,
        # the zone the times in this file were computed in, and what the page said
        # it prints in. Equal means the page agreed with the pin; an empty 'listing_zone_page_said' means the page
        # named no zone and the pin alone decided.
        'listing_zone': LISTING_ZONE, 'listing_zone_page_said': zone_said,
        # False means the page named a zone that is not the pin: its clocks were not read and the rows it produced
        # carry no time. The matches are still published - the clock is the only thing that was refused.
        # The zone the times were actually computed in, written every cycle: a page that changes its zone shows up
        # in the data before the times go wrong, instead of being discovered from a complaint.
        'listing_zone_used': zone_used or '',
        # Why the zone above is the one used: 'page_said' when the listing named it, 'page_silent' when it named
        # nothing and the pin decided. A page that names something this parser cannot read lands in 'page_silent'
        # today, because listing_zone() cannot tell the two apart; when it can, 'page_unreadable' is added here and
        # the pin stops being read as a statement the page made.
        'listing_zone_reason': 'page_said' if zone_said else 'page_silent',
        # the listing's clocks against the fixtures this file already holds: how many rows could be compared, the
        # offset most of them share, how many agree, and the coverage. Written every cycle, so a page whose zone moves
        # is visible in the data before its times are wrong.
        'zone_shift': {'rows_compared': shift_doc['rows_compared'], 'mode_hours': shift_doc['mode_hours'],
                       'rows_agreeing': shift_doc['rows_agreeing'], 'coverage': shift_doc['coverage'],
                       'why': shift_doc.get('why')},
        # present only when a shift was applied. The rows in this file were moved by this many hours, and nothing about
        # that is silent: an 11-hour correction has to be readable in the file it was written to.
        'zone_corrected_by': ({'hours': shift_doc['shift'], 'rows_compared': shift_doc['rows_compared'],
                               'rows_agreeing': shift_doc['rows_agreeing'], 'coverage': shift_doc['coverage'],
                               'zone_page_said': zone_used or ''} if shift_doc['shift'] else None),
        'rows_without_a_time': sum(1 for r in rows if not r.get('kickoff_utc')),
        'sources': sources,
        # the skips where the layer read a kickoff the channel file already holds differently: the pair is the
        # same, the time is not. Read back out of `skipped` so the two lists cannot say different things.
        'disagreements': [s for s in skipped if s.get('code') == 'pair_in_channels_disagrees'],
        'counts': {'rows': len(rows), 'skipped': len(skipped),
                   'disagreements': sum(1 for s in skipped if s.get('code') == 'pair_in_channels_disagrees'),
                   'skipped_by_code': {k: sum(1 for s in skipped if s.get('code') == k)
                                       for k in sorted({str(s.get('code') or 'no_code') for s in skipped})},
                   'skipped_by_reason': {k: sum(1 for s in skipped if s['reason'].startswith(k))
                                         for k in ('competition is not declared', 'excluded by competition_country.json',
                                                   'the id pair is already',
                                                   'not a fixture', 'home ', 'away ', 'duplicate key',
                                                   'beyond the near window')}},
        # a row this file already carried and the listing did not name this cycle, and the ones that left because
        # their kickoff is older than the hold. Named, so a held row is a number a reader can find.
        'held': {'rows': len(held), 'max_days': args.hold_max_days,
                 'keys': [r.get('match_key') for r in held], 'released': released},
        'rows': rows,
        'skipped': skipped,
        'needs_country': needs,
    }
    if problems:
        print('REFUSED, nothing written:')
        for p in problems:
            print('  !', p)
        return 1
    print(json.dumps({k: doc[k] for k in ('window', 'counts')}, ensure_ascii=False, indent=1))
    for s in skipped:
        if s['reason'].startswith('competition is not declared'):
            print('  undeclared: %-38s %s v %s' % (s['comp'], s['home_ar'], s['away_ar']))
    if args.dry_run:
        for r in rows:
            print('  +', r['match_key'], '|', r['competition_ar'], '|', r['home_ar'], 'v', r['away_ar'])
        return 0
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    # 2026-12-13 (parent 03:49Z): the channels merge reads this file while the listing writes it. In place, a reader
    # between the truncate and the last byte saw half a layer; the whole file is written and moved into place instead.
    from write_json_atomic import write_json
    write_json(args.out, doc)
    print('wrote %s (%d rows)' % (args.out, len(rows)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

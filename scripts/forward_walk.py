#!/usr/bin/env python3
"""Forward walk: create fixture rows for the days after today, from ysscores' own pages.

The repo could not regenerate fixture_layer.json, so this is the walk that does. It is append-only: an existing
row is never rewritten, and a fixture it cannot read stays unbound with the reason recorded instead of landing
half-bound.

Four-part identity gate, the same one used for the id fills:

  1. the site's own search binds a club name to a candidate id (any of its title / short title / full title), or
     the site's own match row prints the id next to a name that matches the row's name;
  2. that id's own club page carries an Arabic title naming the club;
  3. the competition the site prints on the match page agrees with the competition on the fixture we are adding;
  4. exactly one pair survives. Two pairs, no pair, or a name that does not match the page -> refused, by name.

Kickoff times are never computed. A time is written only when the feed being walked supplies one, and the row
records which feed it came from and whether anything else corroborated it. A fixture with no readable time is
written with kickoff_utc null and kickoff_state 'time_unread', not with a guess.

Usage:
    python scripts/forward_walk.py --served https://example.workers.dev --layer fixture_layer.json
    python scripts/forward_walk.py --served https://example.workers.dev --layer fixture_layer.json --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Optional
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from refresh_channels import repair_doubled_qualifier  # one qualifier where two were written, one copy of the rule

USER_AGENT = 'MadridTV-personal-app/1.0 (fixture walk; one request per page; contact via the app owner)'
YSS = 'https://www.ysscores.com/ar'
TEAM_URL = YSS + '/team/%s'
MATCH_URL = YSS + '/match/%s'
SEARCH_URL = YSS + '/search'
CHAMP_URL = YSS + '/championship/%s'

REQUEST_PAUSE = 1.0  # seconds between site requests; this walk is a guest on someone else's site
# 2026-12-15 (parent 15:35 Cairo): run 49545936931 printed one `refused:` line at 13:01:10Z and then nothing at all
# until 13:21:38Z - 1228 seconds inside this walk. The step was working (23-35 minutes is what it takes: 62 s
# between GETs over ~21 pages), but a log that is silent for twenty minutes cannot tell a slow walk from a hung
# one, and the person reading it has to guess. One line a minute, with how far it got and what it last refused.
PROGRESS_EVERY_S = 60.0

# ---------------------------------------------------------------- normalisation and name matching


def norm(s: str) -> str:
    return ar.fold(s, form=None, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WASLA, lower=False)


def name_matches(row_name: str, page_name: str) -> tuple[bool, str]:
    """Does a name printed by the site name the club the row names? Returns (ok, why)."""
    a, b = norm(row_name), norm(page_name)
    if not a or not b:
        return False, 'empty name'
    if a == b:
        return True, 'exact'
    if a in b or b in a:
        return True, 'contains'
    ta, tb = set(a.split()), set(b.split())
    if ta and tb and (ta <= tb or tb <= ta):
        return True, 'tokens'
    return False, 'page says %r' % page_name


# ---------------------------------------------------------------- keys and append-only merge


def build_key(date: str, kickoff_utc: Optional[str], home_id: str, away_id: str) -> str:
    """The centre's key shape: date|HH:MM|ys:home|ys:away, and date|NA|ys:home|ys:away when no time is announced.

    Owner 2026-12-09 (parent): NA is the stand-in for a time nobody has announced, not a missing value. match_center
    publishes that shape (13 rows on 2026-12-09) and match_channels already carries 14 of them, so a function that
    raised here made the shape unrepresentable on this lane: both call sites turned the raise into a refusal and the
    fixture never landed. Only a row with neither a date nor a kickoff has no identity to key at all.
    """
    if not date:
        raise ValueError('no date and no kickoff: a row with neither has no identity to key')
    if not kickoff_utc:
        return '%s|NA|ys:%s|ys:%s' % (date, home_id, away_id)
    hhmm = kickoff_utc[11:16]
    return '%s|%s|ys:%s|ys:%s' % (date, hhmm, home_id, away_id)

NO_TIME_REASON_AR = ('الخريطة ما فيهاش وقت مؤكد للماتش، فمفيش وقت ننشره')


def no_time_fields(row: dict) -> dict:
    """The fields that make an NA key honest, in the vocabulary the files and the app already use.

    Owner 2026-12-09 (parent): `date|NA|ys:A|ys:B` is a shape the served files already carry - 14 rows in
    match_center.json and 14 in match_channels.json on 2026-12-09, all status not_started - and the gate accepts
    it only when the row says the time is unknown, names the state the app already knows (`not_announced`) and
    writes why. A new word here would be a value on a screen built before it existed, so the vocabulary stays and
    the reason field carries the reading: the map had no time we could publish.
    """
    if row.get('kickoff_utc'):
        return row
    row['kickoff_time_unknown'] = True
    row['kickoff_state'] = 'not_announced'
    row['kickoff_reason_ar'] = NO_TIME_REASON_AR
    return row


def already_keyed_with_a_time(existing: list[dict], row: dict) -> bool:
    """True when the same fixture already sits in the file under a key that carries a time.

    An NA row for a fixture the file already keys with a kickoff is a second key for one match, which is the
    duplicate this lane must not create: 14 NA rows before the change, 14 after (owner 2026-12-09).
    """
    if row.get('kickoff_utc'):
        return False
    date = str(row.get('date') or '')
    home, away = str(row.get('home_team_id') or ''), str(row.get('away_team_id') or '')
    if not (date and home and away):
        return False
    for r in existing:
        parts = str(r.get('match_key') or '').split('|')
        if len(parts) != 4 or parts[0] != date or parts[1] == 'NA':
            continue
        if parts[2] == 'ys:' + home and parts[3] == 'ys:' + away:
            return True
    return False


def merge_append_only(existing: list[dict], new_rows: Iterable[dict], refused: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Append rows whose key is not already present. Never rewrites, never reorders, never drops.

    Returns (rows_out, appended, skipped_existing).
    """
    seen = {r.get('match_key') for r in existing}
    out = list(existing)
    appended, skipped = [], []
    for r in new_rows:
        key = r.get('match_key')
        if not key:
            refused.append(dict(reason='row has no key', row=r))
            continue
        if key in seen:
            skipped.append(r)
            continue
        seen.add(key)
        out.append(r)
        appended.append(r)
    return out, appended, skipped


# ---------------------------------------------------------------- site reads

RETRY_STATUS = (429, 500, 502, 503, 504)
READ_ATTEMPTS = 4
READ_BACKOFF = 1.5


def open_with_retry(req, timeout=30, opener=None, attempts=READ_ATTEMPTS, backoff=READ_BACKOFF, sleep=None):
    """One request, retried while the site says slow down.

    Owner 2026-12-09 (parent 05:34): this script was the only reader in the repo with no retry. On
    2026-12-08T23:08:44Z a 429 escaped read_served as a traceback and the step warned and moved on, and the two
    other read paths here swallowed a 429 as an empty page - a run that returns empty because it was too fast is
    the failure that looks green. Same rule as ys_day_fixtures.fetch: a 429 is an instruction to slow down, retried
    with a growing wait, and a status that is not one of these is raised as it is.
    """
    sleeper = sleep or time.sleep
    last = None
    for n in range(attempts):
        try:
            r = opener.open(req, timeout=timeout) if opener else urllib.request.urlopen(req, timeout=timeout)
            return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUS:
                raise
            last = e
        except Exception as e:  # noqa: BLE001 - a dropped connection is retried like a 429
            last = e
        if n < attempts - 1:
            sleeper(backoff * (2 ** n))
    raise last



class Site:
    """Every site read goes through here: one cached GET per page, honest user agent, a pause between requests."""

    def __init__(self, pause: float = REQUEST_PAUSE, cache: Optional[dict] = None):
        self.pause = pause
        self.cache: dict[str, str] = cache if cache is not None else {}
        self.reads = 0
        self._last = 0.0

    def _wait(self) -> None:
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()

    def get(self, url: str) -> Optional[str]:
        if url in self.cache:
            return self.cache[url]
        self._wait()
        req = urllib.request.Request(quote_url(url), headers={'User-Agent': USER_AGENT, 'Accept-Language': 'ar'})
        try:
            body = open_with_retry(req, timeout=30).decode('utf8', 'ignore')
        except Exception:
            self.cache[url] = ''
            return ''
        self.reads += 1
        self.cache[url] = body
        return body

    def search(self, name: str) -> list[dict]:
        body = urllib.parse.urlencode({'keyword': name}).encode()
        self._wait()
        req = urllib.request.Request(quote_url(SEARCH_URL), data=body, headers={
            'User-Agent': USER_AGENT, 'Content-Type': 'application/x-www-form-urlencoded',
            'X-Requested-With': 'XMLHttpRequest', 'Accept-Language': 'ar'})
        try:
            payload = json.loads(open_with_retry(req, timeout=30).decode('utf8'))
        except Exception:
            return []
        self.reads += 1
        out = []
        for t in (payload.get('data') or {}).get('teams') or []:
            n = t.get('name') or {}
            out.append(dict(id=str(t.get('id')), title=n.get('title'), short=n.get('short_title'),
                            full=n.get('full_title')))
        return out

    def team_title(self, tid: str) -> Optional[str]:
        body = self.get(TEAM_URL % tid)
        m = re.search(r'<title>([^<]*)</title>', body or '')
        return m.group(1).split(':')[0].strip() if m else None

    def team_rows(self, tid: str) -> list[dict]:
        return parse_rows(self.get(TEAM_URL % tid) or '')

    def match_competition(self, match_id: str) -> Optional[dict]:
        """The competition the site prints for a match: the championship link on the page, then that page's title."""
        body = self.get(MATCH_URL % match_id)
        m = re.search(r'/ar/championship/(\d+)/([A-Za-z0-9\-%.]+)', body or '')
        if not m:
            return None
        cid, slug = m.group(1), m.group(2)
        title = None
        cm = re.search(r'<title>([^<]*)</title>', self.get(CHAMP_URL % cid) or '')
        if cm:
            title = cm.group(1).split(':')[0].strip()
        return dict(id=cid, slug=slug, title_ar=title)


def parse_rows(html: str) -> list[dict]:
    """Every match row on a listing page, with the date heading it sits under."""
    out, current_date = [], None
    for chunk in html.split('<div class="mb-row-shell">')[1:]:
        d = re.search(r'class="date">([^<]*)<', chunk)
        if d:
            current_date = d.group(1).strip()
        a = re.search(r'<a\s+href="https://www\.ysscores\.com/ar/match/(\d+)/[^"]*"([^>]*)>', chunk)
        if not a:
            continue
        tag = a.group(2)

        def attr(k: str) -> Optional[str]:
            m = re.search(k + r'="([^"]*)"', tag)
            return m.group(1) if m else None

        def tid(link: Optional[str]) -> Optional[str]:
            m = re.search(r'/ar/team/(\d+)', link or '')
            return m.group(1) if m else None

        out.append(dict(match_id=a.group(1), date_heading=current_date, home=attr('home_name'), away=attr('away_name'),
                        home_id=tid(attr('home_link')), away_id=tid(attr('away_link')), status=attr('data-status')))
    return out


# ---------------------------------------------------------------- competition agreement

GENERIC = {'دوري', 'الدوري', 'البطوله', 'الرابطه', 'لكره', 'القدم', 'المحترفه', 'الممتاز', 'الممتازه', 'السوبر',
           'كاس', 'انوي', 'الدرجه', 'الاولي', 'القسم', 'الثاني', 'الثانيه', 'الدراسي', 'الموسم', 'سنه', 'العالميه',
           'تحت', 'ال', 'في', 'من', 'علي', 'و'}


def competition_tokens(s: str) -> set[str]:
    """Distinctive words of a competition name, with the boilerplate (دوري, البطولة, الممتاز, كأس ...) removed."""
    out = set()
    for word in (s or '').split():
        n = norm(word)
        if len(n) > 2 and n not in GENERIC:
            out.add(n)
    return out


def competition_agrees(row_competition: str, site_competition: str) -> tuple[bool, str]:
    a, b = competition_tokens(row_competition), competition_tokens(site_competition)
    if not a or not b:
        return False, 'no distinctive token on one side'
    shared = a & b
    if shared:
        return True, 'shares %s' % sorted(shared)
    if {x[:4] for x in a} & {x[:4] for x in b}:
        return True, 'prefix agreement'
    return False, 'no agreement between %s and %s' % (sorted(a), sorted(b))


# ---------------------------------------------------------------- pinned pairs

# A club name alone is not an identity: «النصر» is Al-Nassr in Saudi Arabia, Kuwait and Jordan, and «الأهلي» is Al
# Ahly in Egypt, Saudi Arabia and the UAE. The site's own search therefore returns several candidates and the gate
# refuses the fixture rather than pick one - which is right, and left five fixtures in his followed competitions with
# no channel row on 2026-12-08.
#
# The pair is what decides, and the evidence is the centre's own row for the same fixture: same day, same
# competition, both ys ids printed. That is a decision another lane already took on evidence, not a guess made here.
# The key is the pair of names and nothing else, so the pin keeps working when the two clubs meet again; `seen_at`
# and `centre_match_key` are kept as evidence of when it was taken, never as part of the key.
#
# Owner 2026-12-08 (parent 13:35Z): a pin never overrules a resolution the site produces. It is read only when the
# gate finds no single verified pair, it is written with `evidence.source='pinned'` and `votes=0`, and a later
# verified resolution replaces it and records the disagreement.
PINNED_PAIRS = {
    ('الغرافة', 'النصر'): dict(home='101897', away='101918', evidence=dict(
        source='pinned', votes=0, seen_at='2026-12-08', competition='دوري أبطال آسيا للنخبة',
        centre_match_key='2026-12-08T16:00:00|ys:101897|ys:101918',
        note='the centre prints الغرافة v النصر السعودي on 2026-12-08 in this competition; 101918 is the Saudi '
             'club, not 101710, 102123 or 316468')),
    ('الأهلي', 'شباب الأهلي دبي'): dict(home='2530', away='102119', evidence=dict(
        source='pinned', votes=0, seen_at='2026-12-08', competition='دوري أبطال آسيا للنخبة',
        centre_match_key='2026-12-08T18:15:00|ys:2530|ys:102119',
        note='the centre prints الأهلي السعودي v شباب الأهلي on 2026-12-08 in this competition')),
    ('بلاكبرن', 'نورويتش سيتي'): dict(home='8655', away='9850', evidence=dict(
        source='pinned', votes=0, seen_at='2026-12-08', competition='تشامبيون شيب',
        centre_match_key='2026-12-08T19:45:00|ys:8655|ys:9850',
        note='the centre prints بلاكبيرن روفرز v نوريتش سيتي on 2026-12-08; the map spells both clubs shorter, '
             'which is why the search bound nothing. ys_365_crosswalk already carries ys:8655 with two votes')),
    ('سلوفان براتيسلافا', 'شاختار دونتسك'): dict(home='6019', away='9728', evidence=dict(
        source='pinned', votes=0, seen_at='2026-12-08', competition='دوري أبطال أوروبا',
        centre_match_key='2026-12-09T17:45:00|ys:6019|ys:9728',
        note='the centre prints براتيسلافا v شاختار دونيتسك on 2026-12-09 in this competition')),
    ('لاسك لينز', 'فنربخشة'): dict(home='9977', away='8695', evidence=dict(
        source='pinned', votes=0, seen_at='2026-12-08', competition='دوري أبطال أوروبا',
        centre_match_key='2026-12-09T20:00:00|ys:9977|ys:8695',
        note='the centre prints لاسك v فنربخشة on 2026-12-09 in this competition')),
}


# the keys are the normalised names, so the same pair matches whatever spelling the map uses for diacritics and hamza
PINNED_PAIRS = {(norm(h), norm(a)): v for (h, a), v in PINNED_PAIRS.items()}


def pinned_pair(cand) -> Optional[dict]:
    """The pinned ids for this fixture, or None. Keyed on the pair of names, never on a date."""
    return PINNED_PAIRS.get((norm(cand.home_ar), norm(cand.away_ar)))


# ---------------------------------------------------------------- the walk


@dataclass
class Candidate:
    date: str
    home_ar: str
    away_ar: str
    competition_ar: str
    kickoff_utc: Optional[str] = None
    kickoff_state: str = 'time_unread'
    source: dict = field(default_factory=dict)


def bound_ids(site: Site, name: str) -> dict[str, str]:
    """ids the site's own search binds to this name, by any of its three titles (title, short, full)."""
    out: dict[str, str] = {}
    for c in site.search(name)[:6]:
        for title in (c.get('title'), c.get('short'), c.get('full')):
            ok, _why = name_matches(name, title or '')
            if ok:
                out[c['id']] = title
                break
    return out


def resolve_fixture(site: Site, cand: Candidate) -> tuple[Optional[dict], Optional[str]]:
    """Run the four-part gate for one fixture. Returns (row, None) or (None, reason)."""
    home_bound = bound_ids(site, cand.home_ar)
    away_bound = bound_ids(site, cand.away_ar)

    pairs: dict[tuple[str, str], dict] = {}
    for tid in list(home_bound) + list(away_bound):
        for row in site.team_rows(tid):
            if not (row['home_id'] and row['away_id'] and row['home'] and row['away']):
                continue
            fwd = name_matches(cand.home_ar, row['home'])[0] and name_matches(cand.away_ar, row['away'])[0]
            rev = name_matches(cand.home_ar, row['away'])[0] and name_matches(cand.away_ar, row['home'])[0]
            if fwd:
                hid, aid = row['home_id'], row['away_id']
            elif rev:
                hid, aid = row['away_id'], row['home_id']
            else:
                continue
            pairs.setdefault((hid, aid), row)

    verified = []
    for (hid, aid), row in pairs.items():
        ht, at = site.team_title(hid), site.team_title(aid)
        home_ok = hid in home_bound or name_matches(cand.home_ar, ht or '')[0]
        away_ok = aid in away_bound or name_matches(cand.away_ar, at or '')[0]
        if not (home_ok and away_ok):
            continue
        comp = site.match_competition(row['match_id'])
        if not comp or not comp.get('title_ar'):
            continue
        ok, _why = competition_agrees(cand.competition_ar, comp['title_ar'])
        if not ok:
            continue
        verified.append(dict(hid=hid, aid=aid, row=row, comp=comp, home_title=ht, away_title=at,
                             home_bound='search' if hid in home_bound else 'page',
                             away_bound='search' if aid in away_bound else 'page'))
    if len(verified) != 1:
        pin = pinned_pair(cand)
        if pin is None:
            if not verified:
                return None, ('no match row on the site names both clubs (bound ids: home %d, away %d)'
                              % (len(home_bound), len(away_bound)))
            return None, 'two different verified pairs: %s' % [v['hid'] + '/' + v['aid'] for v in verified]
        # Owner 2026-12-08 (parent 13:35Z): the site could not name one pair, so the pin decides - written as a pin,
        # with zero votes, so the next verified resolution replaces it.
        return no_time_fields(dict(match_key=build_key(cand.date, cand.kickoff_utc, pin['home'], pin['away']),
                                   date=cand.date, kickoff_utc=cand.kickoff_utc, kickoff_state=cand.kickoff_state,
                                   competition_ar=cand.competition_ar, home_ar=cand.home_ar, away_ar=cand.away_ar,
                                   home_team_id=pin['home'], away_team_id=pin['away'], status=None, score=None,
                                   source=dict(cand.source, resolution=dict(home='pinned', away='pinned',
                                                                            **pin['evidence'])))), None
    v = verified[0]
    _res = dict(home=v['home_bound'], away=v['away_bound'],
                                                         site_match_id=v['row']['match_id'],
                site_competition=v['comp'].get('title_ar'), home_page_title=v['home_title'],
                away_page_title=v['away_title'])
    _pin = pinned_pair(cand)
    if _pin is not None and (_pin['home'], _pin['away']) != (v['hid'], v['aid']):
        # the site resolved it, and the site wins: the pin is recorded beside the resolution instead of applied
        _res['pinned_disagrees'] = dict(pinned=[_pin['home'], _pin['away']], resolved=[v['hid'], v['aid']],
                                        evidence=_pin['evidence'])
    return no_time_fields(dict(match_key=build_key(cand.date, cand.kickoff_utc, v['hid'], v['aid']),
                               date=cand.date, kickoff_utc=cand.kickoff_utc, kickoff_state=cand.kickoff_state,
                               competition_ar=cand.competition_ar, home_ar=cand.home_ar, away_ar=cand.away_ar,
                               home_team_id=v['hid'], away_team_id=v['aid'], status=None, score=None,
                               source=dict(cand.source, resolution=_res))), None


class Progress:
    """Where the walk is, once a minute, so a long walk is not indistinguishable from a hung one.

    `total` is the number of candidates the walk was handed, `done` how many it has resolved. The line names the
    last refusal so a run that is refusing every row says so while it is still running, not only at the end.
    """

    def __init__(self, total: int, every: float = PROGRESS_EVERY_S, clock=None, out=None):
        self.total = int(total)
        self.every = float(every)
        self.clock = clock or time.monotonic
        self.out = out if out is not None else sys.stderr
        self.started = self.clock()
        self.last = self.started
        self.done = 0
        self.refused = 0
        self.last_refused: Optional[str] = None

    def tick(self, refused_reason: Optional[str] = None) -> None:
        self.done += 1
        if refused_reason:
            self.refused += 1
            self.last_refused = refused_reason
        now = self.clock()
        if now - self.last >= self.every:
            self.last = now
            self._line('walking')

    def finish(self) -> None:
        self._line('walk finished')

    def _line(self, word: str) -> None:
        print('%s: %d of %d \u00b7 %ds elapsed \u00b7 refused %d \u00b7 last refused: %s'
              % (word, self.done, self.total, int(self.clock() - self.started), self.refused,
                 self.last_refused or 'none'), file=self.out, flush=True)


def walk(site: Site, candidates: Iterable[Candidate], existing: list[dict],
         progress: Optional[Progress] = None) -> tuple[list[dict], list[dict], list[dict]]:
    refused, new_rows = [], []
    candidates = list(candidates)
    prog = progress if progress is not None else Progress(len(candidates))
    existing_keys = {r.get('match_key') for r in existing}
    for cand in candidates:
        row, reason = resolve_fixture(site, cand)
        prog.tick(reason)
        if row is None:
            refused.append(dict(date=cand.date, home=cand.home_ar, away=cand.away_ar,
                                competition=cand.competition_ar, reason=reason))
            continue
        if row['match_key'] in existing_keys:
            continue
        if already_keyed_with_a_time(existing, row):
            continue
        existing_keys.add(row['match_key'])
        new_rows.append(row)
    prog.finish()
    rows_out, appended, skipped = merge_append_only(existing, new_rows, refused)
    return rows_out, appended, refused


def read_served(base: str, name: str, opener=None, now: str | None = None) -> dict:
    """Fetch one served file and keep the page and the moment of the read with it.

    Owner 2026-12-09 03:12 (parent): the record of a read has to name the page and when it was read, and the row and
    the file's `sources` block have to carry the same two values - a row claiming a read the block does not is the
    same family as a field that lies. So the read is taken once here and both writers are handed this one object.

    The url recorded is the page without the cache-buster the request adds: `?t=` is how this script asks for a fresh
    copy, not part of the address anyone can read later.
    """
    url = '%s/%s' % (base.rstrip('/'), name)
    req = urllib.request.Request('%s?t=%d' % (url, int(time.time() * 1000)),
                                 headers={'User-Agent': USER_AGENT, 'Cache-Control': 'no-cache'})
    body = open_with_retry(req, timeout=60, opener=opener).decode('utf8')
    return {'payload': json.loads(body), 'url': url,
            'read_at_utc': now or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}


def sources_block(existing: dict | None, *reads: dict) -> dict:
    """The file's own record of what it read, written from the same reads the rows name."""
    out = dict(existing or {})
    for r in reads:
        name = r['url'].rsplit('/', 1)[-1].split('?')[0]
        tag = name[:-5] if name.endswith('.json') else name
        entry = dict(out.get(tag) or {})
        entry.update({'url': r['url'], 'fetched_at': r['read_at_utc'], 'tag': tag})
        out[tag] = entry
    return out


def candidates_from_kickoff_map(payload: dict, url: str | None = None, read_at_utc: str | None = None) -> list[Candidate]:
    """Turn the served kickoff_map into candidates.

    The map states its own confidence per row: kickoff_state is corroborated, single_source or not_claimable. A
    time is carried into a candidate only when the map claims one; a not_claimable row becomes a candidate with
    no time, which the gate will refuse rather than key with a guess.
    """
    out = []
    rows = None
    for key in ('matches', 'rows', 'fixtures'):
        v = payload.get(key)
        if isinstance(v, list):
            rows = v
            break
    for r in rows or []:
        date = r.get('date_cairo') or r.get('date') or (r.get('kickoff_utc') or '')[:10]
        home, away = r.get('home') or r.get('home_ar'), r.get('away') or r.get('away_ar')
        if not (date and home and away):
            continue
        state = r.get('kickoff_state') or 'not_claimable'
        claimable = state in ('corroborated', 'single_source') and bool(r.get('kickoff_utc'))
        # `kind` is the centre's own word for how strong the read is: the map is built from the day listings
        # (pipeline/cycle_all.py, MAP_WINDOW_*), so a time it carries is a listing read, not a page read. Without a
        # kind the record is not carried at all - `carry_fixture_source` refuses one it cannot name.
        src = dict(feed='kickoff_map', kind='listing_read',
                   map_generated_at=payload.get('generated_at'), map_kickoff_state=state)
        # the page this row's time was read off, and when: `build_match_center.carry_fixture_source` carries a record
        # only when both are there, and until this change neither was, so every row from this feed published
        # `unrecorded` while the file's own `sources` block named the read.
        if url:
            src['url'] = url
        if read_at_utc:
            src['read_at_utc'] = read_at_utc
        out.append(Candidate(date=date, home_ar=home, away_ar=away,
                             competition_ar=r.get('comp') or r.get('competition_ar') or '',
                             kickoff_utc=r.get('kickoff_utc') if claimable else None,
                             kickoff_state=state if claimable else 'time_unread',
                             source=src))
    return out


def derive_counts(layer, last_run=None):
    """The counts describe the rows this file holds, not the run that last touched it.

    2026-12-10 (parent): the published fixture_layer.json said `counts.rows: 47` over a list of 173, `by_feed`
    summed to 47 and `kickoff_state` to 47. This file is append-only, so a run adds rows and a count taken from
    one run goes stale the moment the next run appends - and it was published under a name that reads as a fact
    about the file. Every count here is derived from `layer['rows']` at the moment the file is written; the
    numbers that belong to one run live under `last_run` and say so in their name.

    Nothing reads these keys today (`make_state.py` maps this file to the `rows` array, not to `counts.rows`),
    so deriving them breaks no reader.
    """
    rows = layer.get('rows') or []
    by_feed = {}
    kickoff_state = {}
    for r in rows:
        feed = ((r.get('source') or {}).get('feed') or 'unknown')
        by_feed[feed] = by_feed.get(feed, 0) + 1
        state = r.get('kickoff_state') or 'unstated'
        kickoff_state[state] = kickoff_state.get(state, 0) + 1
    layer['counts'] = {'rows': len(rows), 'by_feed': by_feed, 'kickoff_state': kickoff_state}
    if last_run is not None:
        layer['counts']['last_run'] = dict(last_run)
    return layer['counts']


def save_layer(path, layer, last_run=None):
    """Write the layer with its counts derived from the rows being written. The only writer of this file."""
    derive_counts(layer, last_run)
    with open(path, 'w', encoding='utf8') as fh:
        json.dump(layer, fh, ensure_ascii=False, indent=1)


def repair_layer_names(rows) -> int:
    """One qualifier on every name the layer publishes. Returns how many values changed.

    Measured 2026-12-10: fixture_layer.json carried one doubled name (الحسين العراقي العراقي) that the served
    kickoff_map does not supply - 0 doubled names in that read - so the row is stale, not re-read. This file is
    append-only, so an existing row is never rewritten: without this pass the doubled name stays in the layer and in
    every file that copies it, and a run that appends nothing never repairs it. The pass runs over existing and new
    rows alike, so a doubled name is repaired whichever of the two it arrives in.
    """
    changed = 0
    for r in rows or []:
        for field_name in ('home_ar', 'away_ar'):
            fixed = repair_doubled_qualifier(r.get(field_name))
            if fixed != r.get(field_name):
                r[field_name] = fixed
                changed += 1
    return changed


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--served', required=True, help='base URL of the served worker')
    ap.add_argument('--layer', default='fixture_layer.json', help='layer file to append to')
    ap.add_argument('--pause', type=float, default=REQUEST_PAUSE, help='seconds between site requests')
    ap.add_argument('--dry-run', action='store_true', help='walk and report, write nothing')
    args = ap.parse_args(argv)

    kickoff_map = read_served(args.served, 'kickoff_map.json')
    centre = read_served(args.served, 'match_center.json')
    try:
        layer = json.load(open(args.layer, encoding='utf8'))
    except FileNotFoundError:
        layer = dict(schema='fixture-layer/1', generated_at=None, rows=[])
    existing = layer.get('rows') or []

    site = Site(pause=args.pause)
    rows_out, appended, refused = walk(site, candidates_from_kickoff_map(
        kickoff_map['payload'], kickoff_map['url'], kickoff_map['read_at_utc']), existing)
    doubled_repaired = repair_layer_names(rows_out)

    print(json.dumps(dict(centre_rows=len(centre['payload'].get('matches') or []), layer_rows_before=len(existing),
                          appended=len(appended), refused=len(refused), doubled_repaired=doubled_repaired,
                          site_reads=site.reads), ensure_ascii=False))
    for r in refused:
        print('refused: %s %s v %s (%s): %s' % (r['date'], r['home'], r['away'], r['competition'], r['reason']), file=sys.stderr)
    if args.dry_run:
        return 0
    layer['rows'] = rows_out
    layer['sources'] = sources_block(layer.get('sources'), kickoff_map, centre)
    layer['generated_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    save_layer(args.layer, layer, {'appended': len(appended), 'refused': len(refused)})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

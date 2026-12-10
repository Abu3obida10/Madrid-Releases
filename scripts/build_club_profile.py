#!/usr/bin/env python3
"""Club profile per club: the things about the club, not about its numbers.

The details screen has one block about each club that is not a statistic: where the club is, the ground
it plays on, the league it plays in, its colours. None of that is on the fixture page (that is the
venue of this match, which is a different fact and often a different ground) and none of it is in any
file this repo publishes today.

Source: the FotMob team page - the same page `fetch_coach_photos.py` already reads, which carries the
team details block, the primary league, the team colour and a venue widget with city and statPairs
(Surface, Capacity, Opened).

Rules this builder keeps, because a wrong value on this screen is worse than an empty one:

* Nothing is invented. A field the page does not state is not written at all - no null, no "", no dash.
* Every field is covered by the read that produced it: each team carries one `read` record (source,
  source_url, read_at_utc) and `fields`, the exact list of fields that read supplied. A field absent
  from `fields` was not stated by the page, which is why it is not in the entry.
* The club's own ground lives in `stadium` and is never merged with, or derived from, the venue of any
  fixture. A cup tie at a neutral ground is a fact about the fixture, not about the club.
* No transliteration. A name is written as the source spells it; an Arabic spelling this builder
  invented would be worse than the Latin one the source actually publishes.
* A page that fails to read leaves the team out of the file and is counted in `counts.errors`, so a
  team missing from the file always has a reason in the counts.

Usage: build_club_profile.py [--write] [--limit N] [--refresh] [--only-team ID]
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.club_cache')
OUT = 'club_profile/index.json'
REPORT = 'data/club_pages.json'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')
SOURCE = 'FotMob team page'


class Redirect308(urllib.request.HTTPRedirectHandler):
    """Python 3.10 raises on 308 and FotMob answers 308 on team pages; it carries the same Location."""

    def http_error_308(self, req, fp, code, msg, headers):
        return self.http_error_302(req, fp, 301, msg, headers)


OPENER = urllib.request.build_opener(Redirect308)


def fetch(url, cache_key, refresh=False):
    """The page, or the parse of it that a previous run kept.

    The page is 1.8 MB and only one small block of it is used, so the cache holds the parse, not the
    bytes: 599 teams is a gigabyte of HTML for about 200 KB of facts.
    """
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, cache_key)
    if os.path.exists(p) and not refresh:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with OPENER.open(req, timeout=40) as r:
        body = r.read()
    return body.decode('utf-8', 'ignore')


def _balanced(s, start):
    """The JSON object or array starting at s[start], by bracket depth, string-aware."""
    open_ch = s[start]
    close_ch = {'{': '}', '[': ']'}[open_ch]
    depth = 0
    i = start
    in_str = False
    esc = False
    while i < len(s):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return s[start:i + 1]
        i += 1
    return None


def _after(html, marker, offset=0):
    """The balanced JSON value that starts `offset` characters after `marker`, or None."""
    i = html.find(marker)
    if i < 0:
        return None
    j = html.find('{', i + len(marker))
    if j < 0:
        return None
    raw = _balanced(html, j)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def parse_team_page(html, team_id):
    """Everything this builder publishes, straight off one team page. Nothing derived."""
    out = {}
    # The page carries more than one "details" object (players carry their own), so the team block is
    # found by the id it states rather than by being the first one on the page.
    m = re.search(r'"details":\{"id":%d,"type":"team"' % team_id, html)
    det = None
    if m:
        j = html.find('{', m.start() + len('"details":'))
        raw = _balanced(html, j) if j >= 0 else None
        try:
            det = json.loads(raw) if raw else None
        except ValueError:
            det = None
    if not isinstance(det, dict):
        # No details block for this id: FotMob answered a page that is not this club's. Everything else
        # on the page would then belong to somebody else, so nothing is read from it.
        return {}
    if isinstance(det, dict):
        if det.get('name'):
            out['name_latin'] = det['name']
        if det.get('country'):
            out['country_code'] = det['country']
        if det.get('latestSeason'):
            out['season'] = det['latestSeason']

    m = re.search(r'"primaryLeagueId":(\d+),"primaryLeagueName":"((?:[^"\\]|\\.)*)"', html)
    if m:
        league = {'id': int(m.group(1))}
        name = m.group(2).strip()
        if name:
            league['name_latin'] = name
        out['league'] = league

    m = re.search(r'"teamColor":"(#[0-9A-Fa-f]{6})"', html)
    if m:
        out['colour'] = m.group(1)

    # the venue widget: the club's own ground, with city and the statPairs the page prints
    i = html.find('"venue":{"widget"')
    if i >= 0:
        raw = _balanced(html, html.find('{', i))
        try:
            venue = json.loads(raw)
        except (TypeError, ValueError):
            venue = None
        if isinstance(venue, dict):
            widget = venue.get('widget') or {}
            stadium = {}
            if widget.get('name'):
                stadium['name_latin'] = widget['name']
            if widget.get('city'):
                out['city'] = widget['city']
            for pair in venue.get('statPairs') or []:
                if not isinstance(pair, list) or len(pair) != 2:
                    continue
                key, val = pair
                if key == 'Capacity' and isinstance(val, int):
                    stadium['capacity'] = val
                elif key == 'Surface' and isinstance(val, str) and val.strip():
                    stadium['surface'] = val.strip()
                elif key == 'Opened' and isinstance(val, int):
                    stadium['opened'] = val
            if stadium:
                out['stadium'] = stadium
    return out


def team_ids():
    """Every team the app can put on a details screen: both sides of every fixture the centre serves.

    Returns the page id for each team, and the set of teams whose page id came off a FotMob field. A team
    outside that set has no FotMob id in any file this builder reads: the id it carries is the one the
    fixture keys on, and asking fotmob.com for it asks for a team that id does not name. The caller says
    which of the two happened instead of leaving one word for both.
    """
    with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as f:
        centre = json.load(f)
    ids = {}
    from_fotmob = set()
    # The lineup index covers fixtures the centre has already dropped (the window runs ahead of it), so
    # a club that only ever appears there would otherwise have no profile while its XI renders fine.
    try:
        with open(os.path.join(ROOT, 'lineups_index.json'), encoding='utf-8') as f:
            for key, row in (json.load(f).get('matches') or {}).items():
                for side in ('home', 'away'):
                    tid = row.get('%s_team_id' % side)
                    if tid is not None and int(tid) not in ids:
                        ids[int(tid)] = int(tid)
    except (OSError, ValueError):
        pass
    for row in centre.get('matches') or []:
        for side in ('home', 'away'):
            tid = row.get('%s_team_id' % side)
            fid = row.get('%s_fotmob_id' % side)
            if tid is None:
                continue
            # the FotMob page is addressed by the FotMob id; it is the same number on every row measured
            # so far, and where it differs the FotMob id is the one the page answers on.
            page_id = int(fid) if str(fid or '').isdigit() else int(tid)
            ids[int(tid)] = page_id
            if str(fid or '').isdigit():
                from_fotmob.add(int(tid))
    return ids, from_fotmob


def build_one(team_id, page_id, refresh=False, from_fotmob=True):
    """Read one club's page. `from_fotmob` says whether the page id is a FotMob team id or the fixture's own.

    A page that carries no team is not the same failure as a page that carries a team and no profile. The
    first means the address was wrong - fotmob.com answers 200 with its own shell for an id that names no
    team - and the second means the source has nothing for this club. Both leave the team out of the file,
    and `counts.errors` counts them together, but the reason has to say which one happened or the next
    person reads the wrong one: `no_fotmob_id` sends them to fix the address, `page_carried_nothing` sends
    them to the source.
    """
    url = 'https://www.fotmob.com/teams/%d/overview' % page_id
    read_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    try:
        got = fetch(url, 'team-%d.json' % page_id, refresh)
    except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
        return team_id, None, 'read_failed: %s' % getattr(e, 'code', e)
    if isinstance(got, dict):
        parsed, read_at = got.get('parsed') or {}, got.get('read_at_utc') or read_at
    else:
        parsed = parse_team_page(got, page_id)
        with open(os.path.join(CACHE, 'team-%d.json' % page_id), 'w', encoding='utf-8') as f:
            json.dump({'parsed': parsed, 'read_at_utc': read_at}, f, ensure_ascii=False)
    if not parsed:
        return team_id, None, ('page_carried_nothing' if from_fotmob else 'no_fotmob_id')
    entry = {'team_id': team_id}
    if page_id != team_id:
        entry['fotmob_id'] = page_id
    entry.update(parsed)
    entry['read'] = {'source': SOURCE, 'source_url': url, 'read_at_utc': read_at}
    entry['fields'] = sorted(parsed)
    return team_id, entry, None


def main():
    write = '--write' in sys.argv
    limit = None
    refresh = '--refresh' in sys.argv
    only = None
    skip = 0
    workers = 8
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])
        if a == '--only-team':
            only = int(sys.argv[i + 1])
        if a == '--skip':
            skip = int(sys.argv[i + 1])
        if a == '--workers':
            workers = int(sys.argv[i + 1])
    ids, from_fotmob = team_ids()
    pairs = sorted(ids.items())
    if only is not None:
        pairs = [(t, p) for t, p in pairs if t == only]
    pairs = pairs[skip:]
    if limit:
        pairs = pairs[:limit]

    teams, errors = {}, {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(build_one, t, p, refresh, t in from_fotmob) for t, p in pairs]
        for fut in futs:
            tid, entry, err = fut.result()
            if entry:
                teams[str(tid)] = entry
            else:
                errors[str(tid)] = err

    counts = {
        'teams_in_fixtures': len(ids),
        'teams': len(teams),
        'errors': len(errors),
        'with_city': sum(1 for e in teams.values() if e.get('city')),
        'with_stadium': sum(1 for e in teams.values() if e.get('stadium')),
        'with_stadium_capacity': sum(1 for e in teams.values() if (e.get('stadium') or {}).get('capacity')),
        'with_league': sum(1 for e in teams.values() if e.get('league')),
        'with_country': sum(1 for e in teams.values() if e.get('country_code')),
        'with_colour': sum(1 for e in teams.values() if e.get('colour')),
    }
    doc = {
        'schema': 'club-profile/1',
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'note': ('One entry per club, keyed by team id, joined from a fixture by home_team_id/away_team_id. '
                 'These are facts about the club (city, its own ground, league, colours), never about this '
                 'fixture: the venue of a match is a different field on the details screen and can be a '
                 'different ground. Each entry carries one `read` record - source, source_url, read_at_utc - '
                 'and `fields`, the exact list of fields that read supplied; a field the page did not state '
                 'is absent from both the entry and `fields`, never written as null, an empty string or a '
                 'dash. Names are as the source spells them: no Arabic spelling is invented here. A club the '
                 'source has no page for is not in this file; data/club_pages.json carries the reason for '
                 'every one of them.'),
        'counts': counts,
        'teams': teams,
    }
    report = {
        'schema': 'club-pages/1',
        'generated_at': doc['updated_at'],
        'note': ('The read report behind club_profile/index.json: one line per club the builder tried, with '
                 'the page it read and what that read produced, or the reason it produced nothing. A club '
                 'absent from the served file is always named here.'),
        'counts': counts,
        'reads': {str(t): {'page_id': ids.get(t), 'fields': sorted(e['fields']),
                           'read': e['read']} for t, e in teams.items()},
        'errors': errors,
    }
    print(json.dumps(counts, sort_keys=True))
    if write:
        out = os.path.join(ROOT, OUT)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write('\n')
        rep = os.path.join(ROOT, REPORT)
        os.makedirs(os.path.dirname(rep), exist_ok=True)
        with open(rep, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write('\n')
        print('wrote %s (%d bytes) and %s (%d bytes)'
              % (OUT, os.path.getsize(out), REPORT, os.path.getsize(rep)))
    else:
        for tid in list(teams)[:3]:
            print(tid, json.dumps(teams[tid], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

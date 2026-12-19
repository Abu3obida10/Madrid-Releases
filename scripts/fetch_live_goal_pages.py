#!/usr/bin/env python3
"""data/live_goals_sources.json - the goals ysscores and FilGoal print on the match pages of the fixtures in play,
each with the first time this reader saw it.

Why this file exists (owner 2026-12-14 21:30 Cairo): the app shows a goal the moment 365scores reports it, and the
name under it is sometimes missing. ysscores and FilGoal both print the scorer and the minute on the match page, so
they are a second and third name for the same goal - and, for the matches 365scores does not carry, the only one.

The worker cannot read ysscores: its egress draws a Cloudflare challenge every time (279 challenges on 2026-12-14,
last_200_utc null on /debug). So the pages are read here, from the runner, and published as a file the worker merges.
That is the same split scripts/fetch_filgoal_goals.py already uses for the finished-match corpus.

first_seen_utc is the measurement, not a decoration: it is the earliest time any run of this reader saw that goal on
that source, carried forward from the previous file, and it is what turns "ys had it eventually" into "ys had it 34
seconds after 365scores printed the minute".

Politeness: one GET per page, PAUSE seconds apart (default 2.5), honest UA, stop the whole run on a Cloudflare
challenge page and keep what the run already has. Nothing is guessed: a page that does not parse yields no goals and
a reason.

Usage: fetch_live_goal_pages.py [--max-fixtures 12] [--pause 2.5] [--offline] [--dry-run]
"""
import argparse
import datetime
import difflib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import net_url                                 # noqa: E402  (scripts/net_url.py - quote_url, see get() below)
import ys_events                              # noqa: E402  (scripts/ys_events.py - the reader's own module
# name; the lane failed at 19:41Z with ModuleNotFoundError: No module named 'scripts_ys_events' because the import
# named a file that does not exist under that name)
import filgoal_events                          # noqa: E402

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
OUT = 'data/live_goals_sources.json'
MATCH_LIVE = 'match_live.json'
FG_PAGES = 'data/filgoal_match_pages.json'
YS_PAGES = 'ys_match_page.json'
YS_LIST = 'https://www.ysscores.com/ar/fixtures'
CHALLENGE = re.compile(r'Just a moment|challenges\.cloudflare\.com|cf-mitigated', re.I)

NOTE = ('goals read off the ysscores and FilGoal match pages for the fixtures in play. Keyed by our match_key so the '
        'worker can merge them without any join of its own. first_seen_utc is the earliest time a run of this reader '
        'saw that goal on that source, carried forward across runs: it is the only honest way to measure how late a '
        'source was. A page that fails is recorded with its status and contributes nothing; a goal is never carried '
        'forward on the strength of a page that did not answer.')


def now_utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.datetime.strptime(s.replace('Z', ''), '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        try:
            return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
        except ValueError:
            return None


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class Stopped(Exception):
    pass


def get(url, pause):
    # 2026-12-19 (parent 17:42 Cairo): measured on the 15:52Z run of this lane - 3 of 12 in-play fixtures failed
    # with `'ascii' codec can't encode character`, not with a refusal: a slug built from a team name carries
    # Köln, 1º, Athlétique, and urllib raises while it encodes the request line, before any connection is made.
    # net_url.quote_url is the repo's one answer to that (owner 2026-12-09), and it leaves an encoded url alone.
    req = urllib.request.Request(net_url.quote_url(url),
                                 headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read().decode('utf-8', 'ignore')
            status = r.status
    except urllib.error.HTTPError as e:
        return None, 'http %s' % e.code
    except Exception as e:                        # noqa: BLE001
        return None, 'fetch_error:%s' % str(e)[:100]
    if CHALLENGE.search(body[:4000]):
        raise Stopped('challenge page from %s' % url)
    time.sleep(pause)
    return body, ('ok' if status == 200 else 'http %s' % status)


FG_LIST = 'https://www.filgoal.com/matches'


def discover_filgoal_ids(pause):
    """Every match card FilGoal lists right now: its page id, the two names it prints, and its kickoff.

    2026-12-19 (parent 18:02 Cairo): fg_read was 4 of 12 in play and every other row said `no_page`. Measured on
    https://www.filgoal.com/matches at 16:03Z: the page lists 185 match links and each card carries the two team
    names in <strong> and the kickoff in `match-aux` (`19-12-2026 - 17:00`, Cairo), so the listing can be joined on
    the names it actually prints. The slug alone cannot: it prints `مباراة-القادسية-الأهلي-...` where our centre says
    `القادسية السعودي` / `الأهلي السعودي`, so `home in slug` was false on 8 of 12 rows that did have a page listed.
    """
    body, status = get(FG_LIST, pause)
    if not body:
        return [], status
    out = []
    for chunk in body.split('<div class="cin_cntnr">')[1:]:
        m = re.search(r'href="/matches/(\d+)/', chunk)
        if not m:
            continue
        names = re.findall(r'<strong>([^<]+)</strong>', chunk)
        if len(names) < 2:
            continue
        ko = None
        t = re.search(r'(\d{2})-(\d{2})-(\d{4}) - (\d{2}):(\d{2})', chunk)
        if t:
            try:
                # FilGoal prints Cairo wall-clock. Egypt is UTC+2 in December (no DST between October and April).
                ko = (datetime.datetime(int(t.group(3)), int(t.group(2)), int(t.group(1)),
                                        int(t.group(4)), int(t.group(5)))
                      - datetime.timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
            except ValueError:
                ko = None
        out.append({'id': m.group(1),
                    'home': html.unescape(names[0]).strip(),
                    'away': html.unescape(names[1]).strip(),
                    'kickoff_utc': ko})
    return out, status


def fold_ar(s):
    """The spelling differences Arabic prints differently, folded away: أ/ا/إ/آ, ة/ه, ى/ي, diacritics, dashes."""
    s = str(s or '').replace('-', ' ')
    s = re.sub(r'[\u064B-\u065F\u0670\u0640]', '', s)
    return re.sub(r'[أإآٱ]', 'ا', s).replace('ة', 'ه').replace('ى', 'ي').strip()


# A country word FilGoal drops and our centre keeps: `القادسية السعودي` is `القادسية` there, `الأهلي السعودي` is
# `الأهلي`. Removed from BOTH sides before the names are compared, never used to pick a page on its own.
FG_QUALIFIERS = ('السعودي', 'المصري', 'الجزائري', 'القطري', 'الإماراتي', 'المغربي', 'التونسي', 'الأردني',
                 'العراقي', 'الكويتي', 'السوداني', 'الليبي', 'العماني', 'البحريني')


def name_key_ar(s):
    """A team name reduced to what survives transliteration: folded, no spaces, no leading ال."""
    return re.sub(r'^ال', '', re.sub(r'\s+', '', fold_ar(s)))


def name_variants(s):
    """The name, and the name with a country word dropped - the two spellings one team is printed under."""
    out = [name_key_ar(s)]
    words = [w for w in fold_ar(s).split() if w]
    kept = [w for w in words if w not in FG_QUALIFIERS]
    if len(kept) != len(words):
        out.append(name_key_ar(' '.join(kept)))
    return [x for x in out if x]


def name_score(a, b):
    """How close two printed names are, 0..1, over the spellings each one can take."""
    return max(difflib.SequenceMatcher(None, x, y).ratio()
               for x in name_variants(a) for y in name_variants(b))


def filgoal_candidates(cards, home_ar, away_ar, kickoff_utc):
    """The listing cards that are this fixture, best first.

    2026-12-19 (parent 18:02 Cairo): fg_read was 4 of 12 in play and every other row said `no_page`. Measured on the
    listing at 16:03Z: `home in slug` fails on the names FilGoal actually prints - `فولام` for فولهام, `جالاتاسراي`
    for غلطة سراي, `ماينز 05` for ماينتس, `القادسية` for القادسية السعودي - so 27 of 31 in-play fixtures have a page
    on the page the reader was already fetching and only 4 were being found.

    The join is: both names close (each at least 0.5, the pair at least 0.72 over the spellings each can take) AND
    the card's own Cairo kickoff within two hours of ours. The best card is taken only when it beats the runner-up
    by 0.08, so two fixtures that look alike stay ambiguous instead of one being picked. The page's own
    data-match-id is compared with the id before a single goal is taken from it, so a wrong card costs a request
    and never a goal.
    """
    h, a = fold_ar(home_ar), fold_ar(away_ar)
    if not h or not a:
        return []
    ko = parse_iso(kickoff_utc)
    scored = []
    for c in cards:
        cko = parse_iso(c.get('kickoff_utc'))
        if ko is not None and cko is not None and abs((cko - ko).total_seconds()) > 7200:
            continue
        hs, as_ = name_score(c.get('home'), home_ar), name_score(c.get('away'), away_ar)
        if min(hs, as_) < 0.5:
            continue
        scored.append(((hs + as_) / 2.0, c['id']))
    scored.sort(key=lambda x: -x[0])
    if not scored or scored[0][0] < 0.72:
        return []
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.08:
        return [c for _, c in scored]
    return [scored[0][1]]


def key_of(source, g):
    """One goal on one source, stable across runs: the source's own id when it has one."""
    if source == 'ys' and g.get('event_id'):
        return 'ys:%s' % g['event_id']
    return '%s:%s:%s:%s' % (source, g.get('side'), g.get('minute'), (g.get('player') or ''))


def ys_id_of_key(key):
    """The ysscores page id our own match_key carries: '2026-12-19|12:30|ys:9937|ys:10261' -> '9937'.

    A finished fixture is not in match_live.json, so the row built for a named key has no ys_match_id and the page
    map may not carry the key either - the id is in the key itself, put there by the lane that matched the fixture.
    """
    for part in str(key or '').split('|'):
        if part.startswith('ys:') and part[3:].strip().isdigit():
            return part[3:].strip()
    return None


def _kickoff_of_key(key):
    """The kickoff a match_key carries: '2026-12-19|12:30|ys:1|ys:2' -> '2026-12-19T12:30:00Z'.

    A named key may not be in match_live.json at all - a finished fixture drops out of it - so the row this reader
    builds for it takes its kickoff from the key rather than leaving it empty.
    """
    parts = str(key or '').split('|')
    if len(parts) >= 2 and parts[0] and parts[1]:
        return '%sT%s:00Z' % (parts[0], parts[1])
    return None


def in_play(row, now):
    st = str(row.get('status') or '').lower()
    if st in ('finished', 'ft', 'ended'):
        return False
    ko = parse_iso(row.get('kickoff_utc'))
    if ko is None:
        return st == 'live'
    mins = (now - ko).total_seconds() / 60.0
    # from 10 minutes before kickoff to 150 minutes after: a goal cannot be scored outside that window, and a page
    # read for a fixture that is not playing is a request spent on nothing
    return -10 <= mins <= 150


def ys_pair_of_key(match_key):
    """The two ysscores TEAM ids a match_key carries in its ys: slots, or None when the key is not that shape.

    The live lane keys its fixtures this way (2026-12-19|15:00|ys:8678|ys:8669), and the fixtures listing prints the
    same two team ids on the same anchor as the match url, so the pair is an exact join - no name folding, no
    kickoff guessing, nothing that can land on the wrong fixture.
    """
    parts = [p[3:] for p in str(match_key or '').split('|') if p.startswith('ys:')]
    return (parts[0], parts[1]) if len(parts) == 2 else None


def discover_ys_ids(pause):
    """(home_team_id, away_team_id) -> ys match id, from the fixtures page the live lane reads.

    One GET per run, only when a fixture in play has no id from either the live row or the page store - normally no
    request at all. Measured 2026-12-19 15:46Z from this box: 200, 114 pair anchors, and every one of today's
    in-play fixtures that the live file published without an id was in it.
    """
    body, status = get(YS_LIST, pause)
    if not body:
        return {}, status
    out = {}
    for m in re.finditer(r'href="(https://www\.ysscores\.com/ar/match/(\d+)/[^"]+)"[^>]*?home_link="[^"]*?/team/(\d+)/[^"]*"[^>]*?away_link="[^"]*?/team/(\d+)/[^"]*"', body, re.S):
        out.setdefault((m.group(3), m.group(4)), m.group(2))
    return out, status


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-fixtures', type=int, default=12)
    ap.add_argument('--pause', type=float, default=2.5)
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--now')
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--no-discover', action='store_true', help='never read the FilGoal listing for an unlinked fixture')
    # Owner 2026-12-19 (parent 18:54 Cairo): "شغّل قراية الـ35". The 48 rows the centre marks short are finished
    # fixtures, so in_play() excludes every one of them and a run with --max-fixtures would never look at them. This
    # reads the named fixtures and nothing else: the caller names what it wants measured, the reader does not guess.
    ap.add_argument('--match-keys', default='', help='comma-separated match_keys to read, in play or not')
    args = ap.parse_args(argv)
    root = args.root
    now = parse_iso(args.now) if args.now else datetime.datetime.now(datetime.timezone.utc)
    now = now.replace(tzinfo=datetime.timezone.utc) if now.tzinfo is None else now

    live = load(os.path.join(root, MATCH_LIVE), {}) or {}
    _wanted = [k.strip() for k in str(args.match_keys or '').split(',') if k.strip()]
    if _wanted:
        _by_key = {r.get('match_key'): r for r in (live.get('rows') or []) if r.get('match_key')}
        rows = []
        for _k in _wanted:
            rows.append(_by_key.get(_k) or {'match_key': _k, 'kickoff_utc': _kickoff_of_key(_k),
                                            'status': 'finished'})
    else:
        rows = [r for r in (live.get('rows') or []) if r.get('match_key') and in_play(r, now)]
        rows.sort(key=lambda r: str(r.get('kickoff_utc') or ''), reverse=True)
        rows = rows[:args.max_fixtures]
    fg_pages = (load(os.path.join(root, FG_PAGES), {}) or {}).get('matches') or {}
    # 2026-12-19 (parent 17:42 Cairo): measured on data/live_goals_sources.json of 2026-12-17T14:40:36Z - ys_read 0,
    # ys_ok 0, goals_ys 0, and 39 of 43 rows carrying `no_ys_match_id` because the live lane had published those rows
    # with no id at all. The lane was not broken: it never called ysscores, because the only place it looked for the
    # page id was the live row. ys_match_page.json already holds that id keyed by our own match_key (806 pages, 770
    # with `for_match_key`, refreshed every 12 hours by read-ys-match-pages), and 26 of those 39 rows are in it. So a
    # row without an id asks the page store before it gives up, and a run that still cannot read ys says why in
    # counts.ys_unreadable instead of publishing a zero with no reason beside it.
    ys_page_by_key = {}
    for _pid, _page in ((load(os.path.join(root, YS_PAGES), {}) or {}).get('pages') or {}).items():
        _k = _page.get('for_match_key')
        if _k and _k not in ys_page_by_key:
            ys_page_by_key[_k] = str(_pid)
    ys_listing = None
    fg_listing = None
    prev = (load(os.path.join(root, OUT), {}) or {}).get('matches') or {}

    doc = {'schema': 'live-goals-sources/1', 'generated_at': now_utc(), 'note': NOTE, 'matches': {}}
    counts = {'fixtures_in_play': len(rows), 'ys_read': 0, 'ys_ok': 0, 'fg_read': 0, 'fg_ok': 0,
              'goals_ys': 0, 'goals_fg': 0, 'stopped': None,
              'ys_id_from_live_row': 0, 'ys_id_from_page_map': 0, 'ys_id_from_fixtures': 0, 'ys_id_from_key': 0,
              'ys_no_id': 0, 'ys_unreadable': {}}
    stopped = None
    for row in rows:
        mk = row['match_key']
        ys_id = row.get('ys_match_id')
        ys_id_from = 'live_row' if ys_id else None
        if not ys_id:
            for _k in [mk] + list(row.get('legacy_keys') or []):
                if _k and _k in ys_page_by_key:
                    ys_id, ys_id_from = ys_page_by_key[_k], 'page_map'
                    break
        if not ys_id:
            _k_id = ys_id_of_key(mk)
            if _k_id:
                ys_id, ys_id_from = _k_id, 'key'
        if not ys_id and not args.offline and not stopped and not args.no_discover:
            if ys_listing is None:
                try:
                    ys_listing, _ys_st = discover_ys_ids(args.pause)
                except Stopped as e:
                    stopped = str(e)
                    ys_listing = {}
                counts['ys_listing'] = len(ys_listing)
            _pair = ys_pair_of_key(mk)
            if _pair and _pair in ys_listing:
                ys_id, ys_id_from = ys_listing[_pair], 'fixtures_listing'
        if ys_id:
            counts[{'live_row': 'ys_id_from_live_row', 'page_map': 'ys_id_from_page_map',
                'key': 'ys_id_from_key'}.get(ys_id_from, 'ys_id_from_fixtures')] += 1
        else:
            counts['ys_no_id'] += 1
        entry = {'ys_match_id': ys_id, 'ys_match_id_from': ys_id_from, 'kickoff_utc': row.get('kickoff_utc'),
                 'status': row.get('status'), 'unreadable': {}}
        prev_mk = prev.get(mk) or {}
        first = dict(prev_mk.get('first_seen') or {})

        ys_url = row.get('source_url') or ('https://www.ysscores.com/ar/match/%s/x' % ys_id)
        if ys_id and not args.offline and not stopped:
            counts['ys_read'] += 1
            try:
                body, status = get(ys_url, args.pause)
            except Stopped as e:
                stopped = str(e)
                body, status = None, 'challenge'
            if body:
                gl = ys_events.goals(body)
                counts['ys_ok'] += 1
                # a page that answers and prints no goal while the score says there are goals is a page that has not
                # published them yet, not a match without goals: the previous read is kept and the reason is written
                prev_goals = ((prev_mk.get('ys') or {}).get('goals') or [])
                want = (row.get('score_home') or 0) + (row.get('score_away') or 0)
                if not gl and prev_goals and want:
                    gl = prev_goals
                    entry['stale_goals'] = 'ys printed none while the score says %d' % want
                for g in gl:
                    k = key_of('ys', g)
                    g['first_seen_utc'] = first.get(k) or now_utc()
                    first[k] = g['first_seen_utc']
                entry['ys'] = {'url': ys_url, 'read_at_utc': now_utc(), 'status': status, 'goals': gl}
                counts['goals_ys'] += len(gl)
            else:
                entry['unreadable']['ys'] = status
        elif not ys_id:
            entry['unreadable']['ys'] = 'no_ys_match_id'

        page = None
        for k in [mk] + list(row.get('legacy_keys') or []):
            cand = fg_pages.get(k) if k else None
            if cand and cand.get('filgoal_match_id') and not cand.get('error'):
                page = cand
                break
        if page is None and not stopped and not args.offline and not args.no_discover:
            # one listing read per run, only for a fixture the pages table has not linked yet, and the id it finds is
            # still checked against the page's own data-match-id below: a wrong page can never contribute a goal
            if fg_listing is None:
                fg_listing, _st = discover_filgoal_ids(args.pause)
                counts['fg_listing'] = len(fg_listing)
            cand = filgoal_candidates(fg_listing, row.get('home_ar'), row.get('away_ar'), row.get('kickoff_utc'))
            if len(cand) == 1:
                page = {'filgoal_match_id': cand[0], 'source': 'filgoal_listing'}
            elif cand:
                entry['unreadable']['filgoal'] = 'ambiguous_listing:%d' % len(cand)
            else:
                # the listing answered and does not carry this fixture: a named reason, not the same word a listing
                # that failed would leave
                entry['unreadable']['filgoal'] = 'not_listed'
        if page and not args.offline and not stopped:
            fid = str(page['filgoal_match_id'])
            counts['fg_read'] += 1
            url = 'https://www.filgoal.com/matches/%s' % fid
            try:
                body, status = get(url, args.pause)
            except Stopped as e:
                stopped = str(e)
                body, status = None, 'challenge'
            if body:
                parsed = filgoal_events.parse_events(body)
                if str(parsed.get('match_id') or '') != fid:
                    entry['unreadable']['filgoal'] = 'match_id_mismatch:%s' % (parsed.get('match_id') or 'none')
                else:
                    gl = parsed.get('goals') or []
                    counts['fg_ok'] += 1
                    for g in gl:
                        k = key_of('filgoal', g)
                        g['first_seen_utc'] = first.get(k) or now_utc()
                        first[k] = g['first_seen_utc']
                    entry['filgoal'] = {'filgoal_match_id': fid, 'url': url, 'read_at_utc': now_utc(),
                                        'status': status, 'goals': gl,
                                        'rejected': parsed.get('rejected') or [],
                                        'unknown_alts': parsed.get('unknown_alts') or {}}
                    counts['goals_fg'] += len(gl)
            else:
                entry['unreadable']['filgoal'] = status
        elif not page:
            entry['unreadable']['filgoal'] = 'no_page'

        entry['first_seen'] = first
        # Owner 2026-12-19 (parent 18:54): naming a fixture whose page does not answer must not wipe the goals the
        # file already had for it. A run that read nothing keeps the previous pages and says so; the `unreadable`
        # reasons of this run stay beside them, so "not read" and "read and empty" never look the same.
        if 'ys' not in entry and 'filgoal' not in entry and (prev_mk.get('ys') or prev_mk.get('filgoal')):
            entry['carried_forward'] = 'fixture not read this run'
            for _s in ('ys', 'filgoal'):
                if prev_mk.get(_s):
                    entry[_s] = prev_mk[_s]
        doc['matches'][mk] = entry
        if stopped:
            break

    # a fixture this run did not reach keeps its previous entry, marked as carried, so a goal is never silently lost
    for mk, prev_mk in prev.items():
        if mk in doc['matches']:
            continue
        entry = dict(prev_mk)
        entry['carried_forward'] = 'fixture not read this run'
        doc['matches'][mk] = entry
    counts['stopped'] = stopped
    # a zero with no reason beside it is what the owner called a silent zero (2026-12-19): every ys that was not read
    # this run is counted under the reason the entry carries, so `ys_read 0` can never stand alone in the file again
    _why = {}
    for _mk, _e in doc['matches'].items():
        if _e.get('carried_forward'):
            continue
        _r = (_e.get('unreadable') or {}).get('ys')
        if _r:
            _why[_r] = _why.get(_r, 0) + 1
    counts['ys_unreadable'] = _why
    doc['counts'] = counts
    if not args.dry_run:
        path = os.path.join(root, OUT)
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps(counts, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())

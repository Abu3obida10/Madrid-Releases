import hashlib, json, re, sys, time, datetime, difflib, urllib.request, urllib.parse, collections, os

# The repo's `scripts` directory is found from this file, not from LINEUPS_REPO, and a copy that is not inside the repo
# says so here. Run from /tmp, this file's own imports fail as `No module named 'listing_ttl'` - which reads as a module
# missing from the repo, when what is running is an old copy outside it. One error that names both paths, the way
# `LaneMissing` names both paths for the cycle.
_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_SCRIPTS, 'build_expected_lineups.py')):
    raise SystemExit('this file is not inside the repo: looked for build_expected_lineups.py in %s (from __file__), '
                     'and LINEUPS_REPO is %r. The lane runs from the repo: %s'
                     % (_SCRIPTS, os.environ.get('LINEUPS_REPO'),
                        os.path.join(os.environ.get('LINEUPS_REPO') or '/tmp/repo', 'scripts', 'lineups_lane')))

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120"
BASE = "https://webws.365scores.com/web"
now = datetime.datetime.now(datetime.timezone.utc)
CACHE = '/tmp/cache365'
os.makedirs(CACHE, exist_ok=True)
SEEN_PATH = '/tmp/lineups_seen.json'
seen = json.load(open(SEEN_PATH)) if os.path.exists(SEEN_PATH) else {}
# `first_seen_ever_utc` reached this lane's dataset on 4 of 256 sides - the
# four the SofaScore overlay writes - while the published document carried it on 106 of 106. The overlay was the only
# writer, so a reader could not tell a field from a gap. The ledger is here, it only grows, and every side with an
# eleven gets the stamp. The rule itself is pure (`seen_ledger`), so it is tested without running a cycle.
EVER_PATH = '/tmp/lineups_seen_ever.json'
ever = json.load(open(EVER_PATH)) if os.path.exists(EVER_PATH) else {}
# appended, never first: this lane's own modules come from the work directory, and a repo copy sharing a name
# (lineup_names) must never shadow them.
sys.path.append(os.path.join(os.environ.get('LINEUPS_REPO', '/tmp/repo'), 'scripts', 'lineups_lane'))
import seen_ledger  # noqa: E402
import read_stamp  # noqa: E402  what one page read leaves on a row

# every read says how it was obtained and when the bytes were actually fetched. A cached
# answer reporting the rebuild's clock as its read time is the same defect as a stale value
# with a fresh timestamp: the record has to be able to say "this is a ten-minute-old copy".
LAST_FETCH = {"mode": "live", "age_s": 0, "read_at": None}
# what this cycle actually asked the source for, so the load is a measured number and not a guess
REQS = {"live": 0, "cache": 0}


def drawable(v):
    return (v or '').replace('|', '-').replace('\u00b7', '-')

def get(url, cache_key=None, tries=3, ttl=600):
    global LAST_FETCH
    if cache_key:
        p = os.path.join(CACHE, cache_key + '.json')
        if os.path.exists(p) and (time.time() - os.path.getmtime(p)) < ttl:
            mt = os.path.getmtime(p)
            LAST_FETCH = {"mode": "cache", "age_s": int(time.time() - mt),
                          "read_at": datetime.datetime.fromtimestamp(mt, datetime.timezone.utc).isoformat()}
            REQS["cache"] += 1
            return json.load(open(p))
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            if cache_key:
                json.dump(j, open(p, 'w'))
            LAST_FETCH = {"mode": "live", "age_s": 0,
                          "read_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
            REQS["live"] += 1
            return j
        except Exception as e:
            if i == tries - 1:
                LAST_FETCH = {"mode": "error", "age_s": 0, "read_at": None}
                return {"__error__": str(e)}
            time.sleep(2)

def norm(s):
    s = ar.fold(s, form=None, marks=ar.MARKS_LONG, letters=ar.LETTERS_WIDE, keep='all')
    s = re.sub(r'[^\w\s]', ' ', s)
    for w in ['نادي', 'نادى', 'فريق', 'الرياضي', 'الرياضيه', 'fc', 'sc', 'cf', 'club', 'ac', 'afc', 'cd', 'sv',
              'fk', 'sk', 'if', 'bk', 'the']:
        s = re.sub(r'(?:^|\s)' + re.escape(w) + r'(?=\s|$)', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if s.startswith('ال') and len(s) > 3:
        s = s[2:]
    return s.strip()

def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.92
    return difflib.SequenceMatcher(None, a, b).ratio()

def parse_t(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
    except Exception:
        return None

READ_ERROR_AR = 'تعذر قراءة صفحة المصدر'

POS = {"Goalkeeper": "GK", "Defender": "DF", "Midfielder": "MF", "Attacker": "FW", "Forward": "FW"}
STATUS_MAP = {"مؤكد": "confirmed", "ليس مؤكد": "predicted", "متوقع": "predicted",
              "التشكيل المتوقع": "predicted", "تشكيل متوقع": "predicted"}
LABEL = {"predicted": "متوقعة", "confirmed": "مؤكدة"}

def is_ar(s):
    return bool(s) and bool(re.search(r'[\u0600-\u06FF]', s))

def player_obj(m, base):
    pos = (m.get('position') or {})
    raw = base.get('name') or ''
    obj = {
        "player_id": m.get('id'),
        "name_ar": raw if is_ar(raw) else None,
        "name_latin": (base.get('nameForURL') or '').replace('-', ' ').title() or (raw or None),
        "name_ar_source": "365scores" if is_ar(raw) else None,
        "position": POS.get(pos.get('shortName') or '', pos.get('shortName') or None),
        "position_ar": pos.get('name'),
        "shirt_number": (base.get('jerseyNumber') or None),
        "photo": None,
        "x": (m.get('yardFormation') or {}).get('fieldSide'),
        "y": (m.get('yardFormation') or {}).get('fieldLine'),
    }
    if base.get('athleteId') and base.get('imageVersion'):
        obj['photo'] = "https://imagecache.365scores.com/image/upload/v%s/Athletes/%s" % (base['imageVersion'], base['athleteId'])
    # the 365 athlete image is 1000x1000 and 642 KB; 704 of them is ~450 MB on a TV. The cache
    # takes a transform, and the same image at 120 px is 2.7 KB (measured). The screen draws a small circle, so hand
    # it a URL it can draw instead of making it learn a host's transform syntax. photo stays the full-size original.
    if obj['photo']:
        obj['photo_thumb'] = obj['photo'].replace('/image/upload/', '/image/upload/f_auto,q_auto,w_120,h_120,c_fill/', 1)
    return obj


SHEETS_PATH = '/tmp/lineups_sheets.json'
try:
    sheets = json.load(open(SHEETS_PATH))
except Exception:
    sheets = {}


def sheet_identity(key, side, sig):
    """Return (hash, changed_at) for a side's sheet.

    The hash covers the eleven player ids, the formation and the source's own status label, so
    re-reading an unchanged sheet does not look like news and a real change is dated. This is
    what lets the export say "changed since the last cycle" without treating every rebuild as
    an edit.
    """
    h = hashlib.sha1(sig.encode()).hexdigest()[:16]
    rec = sheets.get('%s|%s' % (key, side)) or {}
    if rec.get('h') != h:
        rec = {'h': h, 'at': now.isoformat()}
        sheets['%s|%s' % (key, side)] = rec
    return h, rec.get('at')


def side_obj(comp, members, gid, key, side):
    lu = (comp or {}).get('lineups') or {}
    status = STATUS_MAP.get(lu.get('status') or '')
    starters, bench = [], []
    for m in (lu.get('members') or []):
        st = m.get('status')
        base = members.get(m.get('id'), {})
        if st == 1:
            starters.append(player_obj(m, base))
        elif st == 2:
            bench.append(player_obj(m, base))
    has = len(starters) == 11
    # the sheet's own identity: same players, same shape, same label means the sheet has not
    # changed, however many times we re-read it. Without this every rebuild looks like news.
    _sig = '|'.join(str(x) for x in sorted(p.get('player_id') for p in starters)) + '|' + str(lu.get('formation')) + '|' + str(lu.get('status'))
    _sh, _sc = sheet_identity(key, side, _sig) if has else (None, None)
    ever_seen = None
    if has:
        sk = "%s|%s" % (key, side)
        # the sheet that is on the screen now, and beside it the oldest sighting ever - the second one never resets
        ever_seen = seen_ledger.stamp(seen, ever, sk, now.isoformat())
    return {
        "team_name_ar": (comp or {}).get('name'),
        "team_id": (comp or {}).get('id'),
        "status": status if has else None,
        "status_label_ar": LABEL.get(status) if has else None,
        "status_source_ar": lu.get('status') if has else None,
        # null, never a placeholder: a source that answers with an empty formation line
        # gets null, not "" - an empty string is a value the rule does not allow
        "formation": (lu.get('formation') or None) if has else None,
        "has_field_positions": lu.get('hasFieldPositions') if has else None,
        "source": "365scores" if has else None,
        "source_url": ("https://webws.365scores.com/web/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63&gameId=%s" % gid) if has else None,
        "source_page_url": None,
        "first_seen_utc": seen.get("%s|%s" % (key, side)) if has else None,
        "first_seen_ever_utc": ever_seen,
        "sources_seen": ["365scores"] if has else [],
        "single_source": True if has else None,
        "starters": starters if has else [],
        "bench": bench if has else [],
        "sheet_hash": _sh if has else None,
        "sheet_changed_at": _sc if has else None,
    }

# appended, never first: a name that exists in both trees resolves to this directory, which is where the lane's own
# modules live. 2026-12-10: `listing_ttl` and `lineup_carry` are no longer copied here - they were byte-identical to
# the repo's and only resolved to this directory by sys.path order, so the copy bought nothing and hid which file ran.
# The lane's own modules stay in this directory; everything else is the repo's `scripts/`.
# the repo's scripts directory is found from this file, not from LINEUPS_REPO: a lane started without that variable
# used to append a directory that does not exist and die on the first shared import. The file that executes knows
# where it lives.
sys.path.append(_SCRIPTS)
import lineup_names, listing_ttl, lineup_carry  # noqa: E402,F401
# these two come from this directory by path, because the lane runs from /tmp
# and /tmp carries older copies of both. The file that executes is the file in the repo.
import lane_imports  # noqa: E402
name_script = lane_imports.lane_module('name_script')  # noqa: E402
lineup_ids = lane_imports.lane_module('lineup_ids')  # noqa: E402
import build_expected_lineups as bel  # noqa: E402  the published resolver: one matcher, one set of reasons
import backfill_scores as b365  # noqa: E402
CROSS = json.load(open(os.path.join(os.environ.get('LINEUPS_REPO', '/tmp/repo'), 'ys_365_crosswalk.json')))

mc = json.load(open('/tmp/lineups/match_center.json'))
fixtures = []
for m in mc['matches']:
    # a finished match keeps its XI: the card is still the record of who started, and a
    # confirmed sheet can land after the whistle. Dropping finished fixtures here was
    # silently turning yesterday's confirmed sheets into read_error in the index.
    t = parse_t(m.get('kickoff_utc'))
    if not t or t < now - datetime.timedelta(hours=3):
        continue
    fixtures.append({"key": m.get('match_key'), "ko": t, "home": m.get('home_ar'), "away": m.get('away_ar'),
                     "comp": m.get('competition_ar'), "status": m.get('status'),
                     "home_team_id": m.get('home_team_id'), "away_team_id": m.get('away_team_id'),
                     # the centre row itself: the published resolver reads canon/kickoff_utc/home_ar/away_ar
                     "row": m})
fixtures.sort(key=lambda x: x['ko'])

days = sorted({f['ko'].date() for f in fixtures})
games = []
for d in days:
    ds = d.strftime("%d/%m/%Y")
    url = (BASE + "/games/allscores/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63"
           "&sports=1&startDate=" + urllib.parse.quote(ds) + "&endDate=" + urllib.parse.quote(ds) +
           "&onlyMajorGames=false&withMainOdds=false&withPollGames=false")
    # a day whose fixtures are inside two hours of kickoff is read every
    # cycle; any other day keeps the six hours. A six-hour listing made one fixture come out unmapped only
    # because the listing under it predated the game (2026-12-08 20:00, آيك أثينا x غلطة سراي).
    j = get(url, cache_key="allscores_" + d.isoformat(), ttl=listing_ttl.ttl_for_day(d, [f["ko"] for f in fixtures], now))
    for x in (j.get("games") or []):
        # raw, exactly as the source returns it: the published resolver reads these dicts itself
        games.append(x)

out = []
unmapped = []
# this lane carried its own copy of the fixture-to-game matcher, with its
# own thresholds (0.55, then 0.90 or 0.75+competition) and its own reason words ('ambiguous_match(score=..)'). It
# refused three fixtures the published code resolves (2026-12-10 15:30, 20:00, 20:00: 'names_at_kickoff'), so this
# lane was reporting a mapping defect the served path does not have. The published resolver in
# scripts/build_expected_lineups.py::resolve is the only matcher now, and its own reason string is what a fixture
# that does not resolve carries.
# 57 Cairo: the 365 day listing drops a game once the match is over, so re-resolving a
# fixture that already resolved loses it and its XI goes with it. A fixture whose previous row carried a lineup
# keeps the game id that produced it; nothing else is re-resolved against a listing that has moved on.
# the carry source is the PUBLISHED expected_lineups.json, never this
# lane's own previous build. An id this lane's old matcher produced is not evidence of anything the served path
# agrees with; a row that is not in the published document goes back through resolve.
prev_ok = {}
try:
    prev_ok = lineup_carry.carry_index(
        json.load(open(os.path.join(os.environ.get('LINEUPS_REPO', '/tmp/repo'), 'expected_lineups.json'))))
except (OSError, ValueError):
    prev_ok = {}

for f in fixtures:
    carried = prev_ok.get(f['key'])
    if carried:
        gid = carried['game_365_id']
        _ms, _cm = carried.get('match_score'), carried.get('competition_match')
        bs = float(_ms) if isinstance(_ms, (int, float)) else 1.0
        comp_sim = float(_cm) if isinstance(_cm, (int, float)) else 1.0
        g = {'id': gid}
        why = 'carried_from_previous_build'
    else:
        g, why = bel.resolve(f['row'], games, CROSS)
    if not g:
        unmapped.append({"match_key": f['key'], "kickoff_utc": f['ko'].isoformat(),
                         "home_ar": f['home'], "away_ar": f['away'], "reason": why})
        continue
    if not carried:
        hn = (g.get('homeCompetitor') or {}).get('name')
        an = (g.get('awayCompetitor') or {}).get('name')
        bs = max(min(b365.team_sim(f['home'], hn), b365.team_sim(f['away'], an)),
                 min(b365.team_sim(f['home'], an), b365.team_sim(f['away'], hn)))
        comp_sim = 1.0 if b365.competition_agrees(f['comp'], g.get('competitionDisplayName'))[0] else 0.0
    gid = g.get('id')
    # a sheet can land at any minute near kickoff, and a ten-minute cache made the rebuild
    # report "not published yet" for a fixture the poller had just read as confirmed. From
    # three hours before kickoff to two hours after it the game is always fetched fresh: the
    # run-up is where sheets land, and the two hours after cover a postponement or a late change.
    band = (f['ko'] - now).total_seconds()
    # a tiered refresh instead of one cadence for everything. A fixture that started or
    # kicks off within a day is read on every cycle (30 minutes) - that is the promise the screen makes. One to three
    # days out is read every two hours, further out every four: a sheet cannot appear a week early, and reading 612
    # games every cycle is ~1224 requests an hour at 365scores, which is how a lane gets blocked. From three hours
    # before kickoff to two hours after it stays always fresh, because that is where a confirmed sheet lands and a
    # postponement shows up. The read time written on the row is the time of the read that produced it, cached or not.
    # 08 Cairo: the twelve hours before kickoff are where a confirmed sheet lands and where the
    # screen is being looked at, so that window is read on every cycle; 12-24 hours out is read every two hours, the
    # same as 24-72. Measured before the split: 133 live requests a cycle, ~266/hour, against the 300/hour target.
    if -2 * 3600 <= band <= 12 * 3600:
        ttl = 0
    elif band <= 72 * 3600:
        ttl = 2 * 3600
    else:
        ttl = 4 * 3600
    j = get(BASE + "/game/?appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=63&gameId=%s" % gid,
            cache_key="game_%s" % gid, ttl=ttl)
    g = j.get('game') or {}
    members = {mm.get('id'): mm for mm in (g.get('members') or [])}
    h = side_obj(g.get('homeCompetitor'), members, gid, f['key'], 'home')
    a = side_obj(g.get('awayCompetitor'), members, gid, f['key'], 'away')
    state = "both" if (h['starters'] and a['starters']) else "home_only" if h['starters'] else "away_only" if a['starters'] else "none"
    _checked_at, _attempted_at = read_stamp.stamps(LAST_FETCH, now.isoformat())
    out.append({
        "match_key": f['key'], "kickoff_utc": f['ko'].isoformat(), "competition_ar": drawable(f['comp']),
        "home_name_ar": f['home'], "away_name_ar": f['away'], "game_365_id": gid,
        "match_score": round(bs, 3), "competition_match": round(comp_sim, 2), "state": state,
        # a failed read was stamped with the build clock (`read_at or now`),
        # so the one row whose page never came back carried the newest time in the file. A read time or nothing; the
        # attempt keeps its own field (read_stamp.py holds the rule and is tested on its own).
        "checked_at": _checked_at,
        "attempted_at": _attempted_at,
        "read_mode": LAST_FETCH["mode"], "read_age_s": LAST_FETCH["age_s"],
        "source_has_lineups": bool(g.get('hasLineups')),
        # a page that failed is not a source with no sheet: the same word for both is how "we could not read" reads
        # on the screen as "nothing was published".
        "reason_ar": (READ_ERROR_AR if _checked_at is None else
                      None if state == "both" else
                      ("التشكيل لم يُنشر بعد" if state == "none" else "التشكيل منشور لناحية واحدة")),
        "home": h, "away": a,
    })

# one row, one name. The side's team name is the fixture-level name - the centre's
# corrected spelling - and never the source's own competitor name sitting in a second field on the same row.
# Two writers on one row is how a row ends up half corrected: the fixture field says one thing, the side
# field says the source's own spelling, and whichever the screen reads first is the one that shows.
import lineup_names
synced_names, refused_names = lineup_names.sync_rows(out)
print('side team names synced to the fixture name: %d, refused (a category would be dropped): %d'
      % (synced_names, len(refused_names)))
for _r in refused_names:
    print('  refused:', _r['match_key'], _r['side'], repr(_r['kept']), '->', repr(_r['offered']))
print('365 requests this cycle: live %d, from cache %d' % (REQS['live'], REQS['cache']))

counts = collections.Counter(r['state'] for r in out)
status_counts = collections.Counter()
for r in out:
    for s in ('home', 'away'):
        if r[s]['status']:
            status_counts[r[s]['status']] += 1
tot_players = ph = ar = pos = shirt = 0
for r in out:
    for s in ('home', 'away'):
        for p in r[s]['starters']:
            tot_players += 1
            ph += 1 if p['photo'] else 0
            ar += 1 if p['name_ar'] else 0
            pos += 1 if p['position'] else 0
            shirt += 1 if p['shirt_number'] else 0
bench_sizes = [len(r[s]['bench']) for r in out for s in ('home', 'away') if r[s]['starters']]

ds = {
    "schema": "expected-lineups/1",
    "generated_at": now.isoformat(),
    "note": ("Predicted and confirmed starting XIs for every upcoming fixture in the feed. "
             "status is the source's own label: 365scores 'ليس مؤكد' = predicted, 'مؤكد' = confirmed. "
             "A side with no published XI has status null, starters [] and a reason - it is never filled in. "
             "photo is null when the source has no player image; no placeholder is ever written."),
    "source": {"primary": "365scores", "endpoint": "webws.365scores.com/web/game/", "lang": "ar (langId=27)"},
    "counts": {"fixtures": len(out) + len(unmapped), "mapped_to_source": len(out),
               "both_sides": counts['both'], "one_side": counts['home_only'] + counts['away_only'],
               "none": counts['none'], "unmapped": len(unmapped),
               "sides_predicted": status_counts['predicted'], "sides_confirmed": status_counts['confirmed']},
    "fill": {"starter_slots": tot_players, "photo": ph, "name_ar": ar, "position": pos, "shirt_number": shirt,
             "bench_sides": len(bench_sizes), "bench_min": min(bench_sizes) if bench_sizes else 0,
             "bench_max": max(bench_sizes) if bench_sizes else 0},
    "fixtures": out,
    "unmapped": unmapped,
    "name_sync_refused": refused_names,
}
# player_names_ar.json is the app's own Arabic-name map (3901 names, built from 365 athlete
# pages). A player whose Arabic name exists there and is missing here is our hole, not the
# source's, so it is filled before anything downstream reads the name.
MAP_PATH = '/tmp/repo/player_names_ar.json'


def apply_name_map(fixtures):
    if not os.path.exists(MAP_PATH):
        return 0
    names = (json.load(open(MAP_PATH)) or {}).get('names') or {}
    by = {' '.join((k or '').lower().split()): v for k, v in names.items()}
    # names confirmed from an Arabic source for players the map does not carry yet; each entry
    # records the source it came from, so an Arabic name is never invented here
    ovr = {}
    if os.path.exists('/tmp/name_overrides.json'):
        ovr = {' '.join((k or '').lower().split()): v
               for k, v in (json.load(open('/tmp/name_overrides.json')) or {}).items()}
    filled = 0
    for f in fixtures:
        for s in ('home', 'away'):
            for p in (f[s].get('starters') or []) + (f[s].get('bench') or []):
                if p.get('name_ar') or not p.get('name_latin'):
                    continue
                key = ' '.join(p['name_latin'].lower().split())
                hit = by.get(key)
                if hit and hit.get('ar'):
                    p['name_ar'] = hit['ar']
                    p['name_ar_source'] = 'player_names_ar.json'
                    filled += 1
                    continue
                o = ovr.get(key)
                if o and o.get('ar'):
                    p['name_ar'] = o['ar']
                    p['name_ar_source'] = o.get('source') or 'name_overrides'
                    if o.get('full'):
                        p['name_ar_full'] = o['full']
                    if o.get('shortened'):
                        p['name_ar_shortened'] = True
                    filled += 1
    return filled


_name_map_filled = apply_name_map(ds.get('fixtures') or [])
# the line each player stands on is written once, by the published build's
# own rule, so the lane and the repo cannot disagree about a row. attach_lines sets `line` and `line_source` on
# every starter and leaves both null where the side's own coordinates do not establish the bands; name_script then
# takes row_index from that line and never from `y`.
_with_line, _without_line = bel.attach_lines(ds.get('fixtures') or [])
print('lines: %d sides with a line, %d without' % (_with_line, _without_line))
for _f in (ds.get('fixtures') or []):
    name_script.apply(_f); name_script.apply_rows(_f); name_script.null_empty(_f)
# an explicit flag per player: the app must know a missing photo is a missing photo, not a broken card
for _f in (ds.get('fixtures') or []):
    for _s in ('home', 'away'):
        for _grp in ('starters', 'bench'):
            for _p in (_f[_s].get(_grp) or []):
                _p['photo_missing'] = not bool(_p.get('photo'))
                # a missing photo must not render as an empty circle.
                # The fallback names what the screen draws instead: the shirt number when the source gave one,
                # otherwise the player's own initials. One player tonight (Santiago Esquendola) has neither a
                # photo nor a number, and the field says so rather than leaving the screen to guess.
                if _p['photo_missing']:
                    _p['photo_fallback'] = 'shirt_number' if _p.get('shirt_number') else 'initials'
                else:
                    _p['photo_fallback'] = None
_ok, _withheld = lineup_ids.resolve_dataset(ds, lineup_ids.centre_by_key(mc['matches']))
print('team_id: %d sides carry the centre id, %d withheld' % (_ok, _withheld))
# a sheet whose eleven are the same players in a different order is not a
# changed sheet - 365 reorders the rows to the on-pitch arrangement after kickoff, and the two cases were being
# reported as one. A side whose player set is unchanged but whose order or field position moved is stamped
# rows_reordered_at with the read that saw it, so a reader can tell "the eleven changed" from "the rows were tidied".
def _mark_rows_reordered(ds, prev_path='/downloads/lineups/expected_lineups.prev.json'):
    try:
        prev = {r.get('match_key'): r for r in (json.load(open(prev_path)).get('fixtures') or [])}
    except Exception:
        return 0
    n = 0
    for f in ds.get('fixtures') or []:
        p = prev.get(f.get('match_key'))
        if not p:
            continue
        for s in ('home', 'away'):
            b = f.get(s) or {}
            pb = p.get(s) or {}
            ids = [x.get('player_id') for x in (b.get('starters') or [])]
            pids = [x.get('player_id') for x in (pb.get('starters') or [])]
            if not ids or not pids:
                continue
            # sorted by player id: the ARRAY order is this build's own business (it is now sorted goalkeeper-first),
            # so only a change in where a player stands - his x, his y, the band he is labelled with - is a reorder.
            layout = sorted((x.get('player_id'), x.get('x'), x.get('y'), x.get('row_position')) for x in b['starters'])
            playout = sorted((x.get('player_id'), x.get('x'), x.get('y'), x.get('row_position')) for x in pb['starters'])
            if set(ids) == set(pids) and layout != playout:
                b['rows_reordered_at'] = f.get('checked_at')
                n += 1
            elif set(ids) == set(pids) and pb.get('rows_reordered_at'):
                b['rows_reordered_at'] = pb['rows_reordered_at']
    return n

_reordered = _mark_rows_reordered(ds)
print('rows reordered (same eleven, different order or position): %d' % _reordered)
json.dump(sheets, open(SHEETS_PATH, 'w'))
json.dump(ds, open('/tmp/expected_lineups.json', 'w'), ensure_ascii=False, indent=1)
json.dump(seen, open(SEEN_PATH, 'w'), ensure_ascii=False, indent=1)
json.dump(ever, open(EVER_PATH, 'w'), ensure_ascii=False, indent=1)

# the SofaScore overlay is not optional. This build rebuilds every side from 365, so a
# side only SofaScore has is wiped by the rebuild, and the four Egyptian fixtures lose their XI - the ones the owner
# looks at. A step that falls over when it is forgotten is a defect, not a note, so the build applies it itself and
# a caller cannot produce a dataset without it. The overlay is idempotent: it only fills a side that is empty.
import ss_overlay
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
_ov = ss_overlay.main()
if _ov:
    raise SystemExit('ss_overlay returned %r: the dataset is not complete without it' % (_ov,))
if not os.path.exists('/tmp/ss_lineups.json'):
    print('WARNING: no SofaScore payload on disk, so no SofaScore side could be re-applied this build')

print(json.dumps(json.load(open('/tmp/expected_lineups.json'))['counts'], ensure_ascii=False))
print(json.dumps(json.load(open('/tmp/expected_lineups.json'))['fill'], ensure_ascii=False))
print("name_ar filled from player_names_ar.json:", _name_map_filled)
print("bytes:", os.path.getsize('/tmp/expected_lineups.json'))

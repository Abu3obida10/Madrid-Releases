#!/usr/bin/env python3
"""Give a centre fixture that has already kicked off a sheet from 365scores, or record that no source has one.

Why this exists (measured 2026-12-13 10:52 on the published tree, commit 186ec6f): 371 of the centre's 806
fixtures carry a shard with eleven starters a side, and of the 435 that do not, 425 have not kicked off yet -
they are waiting, not missing. The other nine were played and have no sheet at all: eight in the Egyptian League
Cup (كأس الرابطة المصرية), which ESPN does not carry at all (data/espn_coverage.json: 16 fixtures, 0 covered), and
one in the CAF Confederation Cup whose ESPN event (401912490) carries an empty roster. Nobody was going to write
those nine: the ESPN lane has no event to read, and the 365 lane that builds expected_lineups.json reads only the
fixtures inside its own window.

365scores does carry them. Read on 2026-12-13 10:56, the eight Egyptian League Cup games answer with eleven
`starting` members a side, the word مؤكد on both sides and field positions - the same shape the 365 shards under
lineups/ already carry.

The same read answers the second gap: 86 fixtures carry only a shard whose `lineup_source` is `source_unknown`,
because that sheet came from a host this repo refuses (scripts/strip_banned_source.py). A sheet the repo cannot
attribute is not a sheet it can show, and 365 is a source it can.

What it does, one fixture at a time:
  * scope: a centre fixture whose kickoff has passed, and that either has no sheet with both sides' starters or
    has one whose `lineup_source` is not attributable (`source_unknown`, or a banned host);
  * finds the fixture's own game in the 365 day listing of its Cairo date - both team names have to match after
    normalisation, the kickoff has to sit inside the tolerance, and the score has to agree in one orientation
    before a game is accepted. A name alone never picks a game, and two candidates that both fit are refused and
    recorded rather than guessed;
  * reads that game's page and writes lineups/<name>.json in the tree's own schema (match-lineup/1) with
    lineup_source "365scores", the game page as source_url, and the read time it was actually read at;
  * when the shard it replaces was unattributable, that shard is kept on disk as the record of the replacement,
    with `superseded_by` naming the source ("365scores") and `superseded_by_file` naming the file - the two
    different facts the old row wrote into one field;
  * merges its row into lineups_index.json through lineup_index_merge, so another lane's fields on the same row
    survive;
  * a fixture no source can serve is written to data/lineups_no_sheet.json with what was read and what each read
    answered, so the next cycle does not ask the same question again.

What it will not do:
  * touch a fixture that has not kicked off - before the whistle there is no team sheet to publish, and the lanes
    that predict one already run;
  * write a partial sheet: both sides must carry eleven starters;
  * overwrite an attributable sheet: a sheet with a real source stays, whatever this read says;
  * fill a venue or a referee - 365 has both, and both are another lane's fields, so they stay null here exactly
    as they are on the 365 shards already published;
  * invent an Arabic name or a photo: 365 sends the Arabic name and the photo id, and a member it does not name
    is written with name_ar null and `name_ar_source` "latin" rather than transliterated.

Usage: backfill_played_lineups_365.py [--write] [--only KEY ...] [--limit N] [--now ISO] [--cache DIR]
Exit 0 when every fixture in scope was decided (written, kept, or recorded), 2 when the centre or the index could
not be read (nothing written).
"""
import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)

import lineup_order  # noqa: E402  display order and the photo fallback, shared with the other shard writers
from lineup_index_merge import merge_entries  # noqa: E402  the one rule for writing the shared index

CENTRE = os.path.join(ROOT, 'match_center.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
LINEUP_DIR = os.path.join(ROOT, 'lineups')
NO_SHEET = os.path.join(ROOT, 'data', 'lineups_no_sheet.json')

C365 = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
DAY = 'https://webws.365scores.com/web/games/allscores/?' + C365 + '&startDate=%s&endDate=%s'
GAME = 'https://webws.365scores.com/web/game/?' + C365 + '&gameId=%s'
PHOTO = 'https://imagecache.365scores.com/image/upload/v%s/Athletes/%s'
POSITION = {1: 'GK', 2: 'DF', 3: 'MF', 4: 'FW'}
MIN_STARTERS = 11
KICKOFF_TOLERANCE_MIN = 90
NAME_RATIO = 0.75
CONFIRMED_WORD = 'مؤكد'
# Owner 2026-12-15 11:38 Cairo (parent): no host is banned.
BANNED_HOSTS = ()


def now_utc(explicit=None):
    if explicit:
        return dt.datetime.fromisoformat(explicit.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_iso(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None


def cairo_day(value):
    t = parse_iso(value)
    return (t + dt.timedelta(hours=2)).strftime('%d/%m/%Y') if t else None


def normalise_name(name):
    """Letters only, in the one spelling this comparison uses.

    The two sources spell the same club differently: «البنك الأهلي» against «البنك الاهلي», «السويس بتروجيت»
    against «منتخب السويس بتروجت». Diacritics, the alef forms, ta marbuta and the definite article are the
    differences that carry no identity, so they go; what is left is compared with a ratio rather than for
    equality, because a source may also drop a letter or add its own word for the team.
    """
    s = str(name or '')
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ٱ', 'ا'), ('ة', 'ه'), ('ى', 'ي'), ('ؤ', 'و'), ('ئ', 'ي')):
        s = s.replace(a, b)
    words = [w for w in re.split(r'[^0-9A-Za-z\u0621-\u064a]+', s) if w]
    words = [w[2:] if w.startswith('ال') and len(w) > 3 else w for w in words]
    return ''.join(words).lower()


def name_ratio(a, b):
    a, b = normalise_name(a), normalise_name(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def get_json(url, cache_dir=None, cache_name=None):
    if cache_dir and cache_name:
        path = os.path.join(cache_dir, cache_name)
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                return json.load(f)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; madrid-data/1)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    if cache_dir and cache_name:
        os.makedirs(cache_dir, exist_ok=True)
        with open(os.path.join(cache_dir, cache_name), 'w', encoding='utf-8') as f:
            json.dump(data, f)
    return data


def day_listing(day, cache_dir=None):
    return get_json(DAY % (day, day), cache_dir, 'day_%s.json' % day.replace('/', '_'))


def game_page(game_id, cache_dir=None):
    return get_json(GAME % game_id, cache_dir, 'game_%s.json' % game_id)


def match_orientation(row):
    """Which way round the 365 game sits against our row: ('same'|'swapped'|None).

    The centre's home is the fixture's home, and the app joins on the ids, so a sheet whose sides are the wrong
    way round is a wrong result rather than a formatting detail. The score is the strongest thing both files
    carry, so it decides; a row with no score on either side leaves the orientation to the team names.
    """
    ours_h, ours_a = row.get('score_home'), row.get('score_away')
    theirs_h, theirs_a = row.get('_home_score'), row.get('_away_score')
    if ours_h is not None and ours_a is not None and theirs_h is not None and theirs_a is not None:
        if (ours_h, ours_a) == (theirs_h, theirs_a):
            return 'same'
        if (ours_h, ours_a) == (theirs_a, theirs_h):
            return 'swapped'
        return None
    home_same = name_ratio(row.get('home_ar'), row.get('_home_name'))
    away_same = name_ratio(row.get('away_ar'), row.get('_away_name'))
    if home_same >= NAME_RATIO and away_same >= NAME_RATIO:
        return 'same'
    return None


def find_game(row, games, relaxed=False):
    """The one 365 game this fixture is, or (None, why).

    A game is a candidate when both team names match, the kickoff is inside the tolerance and the score agrees.
    More than one candidate is not a choice to make here: two games that fit the same fixture mean the read
    cannot say which one it is, and a sheet under the wrong ids is worse than no sheet.

    `relaxed` (owner 2026-12-13 11:15): in a cup the two sources spell one club's name differently enough that
    neither name matches, and the fixture is still the fixture. The rule there is one name plus the kickoff plus
    the score, which is three independent facts agreeing - never a name alone, and never two candidates. A fixture
    that does not clear that bar stays `not_matched`: a sheet on the wrong match is worse than no sheet, because
    somebody sees a team sheet that is not their team's.
    """
    kickoff = parse_iso(row.get('kickoff_utc'))
    found = []
    for g in games:
        h, a = g.get('homeCompetitor') or {}, g.get('awayCompetitor') or {}
        cand = dict(row, _home_name=h.get('name'), _away_name=a.get('name'),
                    _home_score=h.get('score'), _away_score=a.get('score'))
        if relaxed:
            names = (name_ratio(row.get('home_ar'), h.get('name')),
                     name_ratio(row.get('away_ar'), a.get('name')),
                     name_ratio(row.get('home_ar'), a.get('name')),
                     name_ratio(row.get('away_ar'), h.get('name')))
            if max(names) < NAME_RATIO:
                continue
            if kickoff:
                start = parse_iso(g.get('startTime'))
                if not start or abs((start - kickoff).total_seconds()) > KICKOFF_TOLERANCE_MIN * 60:
                    continue
            if match_orientation(cand) is None:
                continue
            found.append((g, match_orientation(cand)))
            continue
        if name_ratio(row.get('home_ar'), h.get('name')) < NAME_RATIO:
            if name_ratio(row.get('home_ar'), a.get('name')) < NAME_RATIO:
                continue
        if name_ratio(row.get('away_ar'), a.get('name')) < NAME_RATIO:
            if name_ratio(row.get('away_ar'), h.get('name')) < NAME_RATIO:
                continue
        if kickoff:
            start = parse_iso(g.get('startTime'))
            if not start:
                continue
            if abs((start - kickoff).total_seconds()) > KICKOFF_TOLERANCE_MIN * 60:
                continue
        orientation = match_orientation(cand)
        if orientation is None:
            continue
        found.append((g, orientation))
    if not found:
        return None, 'no_game_in_the_day_listing'
    if len(found) > 1:
        return None, 'ambiguous_%d_games_fit' % len(found)
    return found[0], None


def member_index(game):
    return {m.get('id'): m for m in game.get('members') or [] if m.get('id') is not None}


def player_row(member, by_id):
    """One starter in the shard's own shape, from a 365 lineup member."""
    info = by_id.get(member.get('id')) or {}
    pos = POSITION.get(((member.get('position') or {}).get('id')))
    if not pos:
        return None
    yf = member.get('yardFormation') or {}

    def on_pitch(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 100

    x = yf.get('fieldSide') if on_pitch(yf.get('fieldSide')) else None
    y = yf.get('fieldLine') if on_pitch(yf.get('fieldLine')) else None
    name = (info.get('name') or '').strip() or None
    name_ar = name if name and re.search(r'[\u0621-\u064a]', name) else None
    photo = None
    if info.get('athleteId'):
        photo = PHOTO % (info.get('imageVersion'), info.get('athleteId'))
    return {
        'player_id': member.get('id'),
        'shirt_number': info.get('jerseyNumber') or None,
        'position_id': None,
        'x': x,
        'y': y,
        'name_latin': None if name_ar else name,
        'name_ar': name_ar,
        'name_ar_source': '365scores' if name_ar else 'latin',
        'source_url': None,
        'position': pos,
        'country': None,
        'photo': photo,
        'row_index': None,
        'row_label_ar': None,
    }


def side_block(competitor, by_id, team_id):
    """One side of the sheet, or (None, why) when the page does not carry a full announced eleven."""
    lu = (competitor or {}).get('lineups') or {}
    members = lu.get('members') or []
    starters, bench = [], []
    for m in members:
        label = str(m.get('statusText') or '').strip().lower()
        p = player_row(m, by_id)
        if not p:
            continue
        if label == 'starting':
            starters.append(p)
        elif label == 'substitute':
            bench.append(p)
    if len(starters) < MIN_STARTERS:
        return None, 'starters_%d' % len(starters)
    if str(lu.get('status') or '').strip() != CONFIRMED_WORD:
        return None, 'not_confirmed_by_the_source'
    side = {
        'team_id': team_id,
        'team_name_latin': None,
        'formation': (lu.get('formation') or None) or None,
        'coach': None,
        'starters': starters,
        'bench': bench,
        'source_team_id': (competitor or {}).get('id'),
    }
    return side, None


def sheet_for(row, game, orientation, read_at):
    """The shard document for one fixture, or (None, why)."""
    by_id = member_index(game)
    home_c, away_c = game.get('homeCompetitor') or {}, game.get('awayCompetitor') or {}
    if orientation == 'swapped':
        home_c, away_c = away_c, home_c
    home, why_h = side_block(home_c, by_id, row.get('home_team_id'))
    away, why_a = side_block(away_c, by_id, row.get('away_team_id'))
    if not home or not away:
        return None, 'partial_sheet(%s,%s)' % (why_h or 'ok', why_a or 'ok')
    doc = {
        'schema': 'match-lineup/1',
        'match_key': row.get('match_key'),
        'fotmob_match_id': None,
        'lineup_type': 'standard',
        'lineup_source': '365scores',
        'venue': None,
        'referee': None,
        'source_url': GAME % game.get('id'),
        'read_at_utc': read_at,
        'home': home,
        'away': away,
    }
    lineup_order.normalise(doc)
    return doc, None


def attributable(doc):
    """Whether the repo may show this sheet: it names a source, and not a refused host."""
    source = str((doc or {}).get('lineup_source') or '')
    if not source or source == 'source_unknown':
        return False
    low = source.lower()
    if any(b in low for b in BANNED_HOSTS):
        return False
    url = str((doc or {}).get('source_url') or '').lower()
    if any(b in url for b in BANNED_HOSTS):
        return False
    return True


def has_sheet(doc):
    if not doc:
        return False
    h = len(((doc.get('home') or {}).get('starters')) or [])
    a = len(((doc.get('away') or {}).get('starters')) or [])
    return h >= MIN_STARTERS and a >= MIN_STARTERS


def existing_shards():
    """match_key -> (name, doc) for every shard on disk that carries both sides' starters."""
    out = {}
    if not os.path.isdir(LINEUP_DIR):
        return out
    for fn in sorted(os.listdir(LINEUP_DIR)):
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(LINEUP_DIR, fn), encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        key = (doc or {}).get('match_key')
        if not key or (doc or {}).get('superseded_by') or (doc or {}).get('withdrawn'):
            continue
        if not has_sheet(doc):
            continue
        prev = out.get(key)
        if prev is None or str(doc.get('read_at_utc') or '') > str(prev[1].get('read_at_utc') or ''):
            out[key] = (fn, doc)
    return out


def shard_name(key, taken, current=None):
    """The name this sheet is written under.

    A sheet this run replaces keeps its own file as the record of the replacement, so the new sheet cannot be
    written over it: the replacing sheet takes the key's own name with `_365` on the end, the way the ESPN lane
    writes `_espn`, and the index points at that. A key the tree has not named yet gets the plain slug.
    """
    if current is not None:
        base = re.sub(r'[^A-Za-z0-9]+', '_', key).strip('_')
        name = base + '_365.json'
        n = 2
        while name in taken and taken[name] != key:
            name = '%s_365_%d.json' % (base, n)
            n += 1
        return name
    if key in taken:
        return taken[key]
    return re.sub(r'[^A-Za-z0-9]+', '_', key).strip('_') + '.json'


def in_scope(row, now, shards):
    """A fixture this lane may write: kicked off, and either no sheet or no attributable one."""
    kickoff = parse_iso(row.get('kickoff_utc'))
    if not kickoff or kickoff > now:
        return None
    current = shards.get(row.get('match_key'))
    if current is None:
        return 'no_sheet'
    if attributable(current[1]):
        return None
    return 'unattributable_sheet'


def live_shards():
    """Every shard on disk that carries both sides' starters and that nothing has superseded or withdrawn."""
    out = []
    if not os.path.isdir(LINEUP_DIR):
        return out
    for fn in sorted(os.listdir(LINEUP_DIR)):
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(LINEUP_DIR, fn), encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if (doc or {}).get('superseded_by') or (doc or {}).get('withdrawn') or not has_sheet(doc):
            continue
        out.append((fn, doc))
    return out


def all_sheets():
    """Every shard on disk that carries both sides' starters, marked or not.

    The reconcile below has to see the marked ones too: a mark can name a file that is itself marked, and that pair
    is two sheets nobody can reach. Measured on the published tree at 2026-12-13T10:09Z: 29 fixtures carried a pair
    where each file named the other as its replacement, the index pointed at one of them, and both were excluded - so
    the centre fell from 379 sheets with eleven a side to 348, and 32 played fixtures lost their sheet.
    """
    out = []
    if not os.path.isdir(LINEUP_DIR):
        return out
    for fn in sorted(os.listdir(LINEUP_DIR)):
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(LINEUP_DIR, fn), encoding='utf-8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if not has_sheet(doc):
            continue
        out.append((fn, doc))
    return out


def reconcile(write, read_at):
    """One live sheet per fixture: the newest attributable one, and no mark that points at a dead file.

    Measured on the published tree at 2026-12-13 11:06: three fixtures carried two live files each under the two
    naming conventions lineups/ has used, and one of them carried a third. The lineups-index guard refuses that
    shape ("second copy") because the index can only name one of them, and the other is a sheet nobody can reach.
    Marking the loser superseded keeps it as the record and leaves one sheet the index can point at.

    Owner 2026-12-13 12:10: the first version only looked at live files, so a pair that had already been marked
    against each other was invisible to it - each file named the other, both were excluded, and the fixture showed
    no sheet at all. This version looks at every sheet a fixture has, picks the newest attributable one as the
    keeper, clears the keeper's own mark when it points at a dead file, and marks every other sheet against the
    keeper. One direction per fixture, decided the same way every run, so a cycle cannot form.
    """
    by_key = {}
    for fn, doc in all_sheets():
        by_key.setdefault(doc.get('match_key'), []).append((fn, doc))
    fixed = []
    for key, group in by_key.items():
        if len(group) < 2:
            continue
        usable = [g for g in group if attributable(g[1]) and not g[1].get('withdrawn')]
        if not usable:
            continue  # nothing here may be shown; choosing between two sheets nobody may read is not a fix
        keep = max(usable, key=lambda g: str(g[1].get('read_at_utc') or ''))
        keeper = keep[1]
        # the keeper is the sheet: a mark on it that names a file which is itself marked or gone is a cycle, and the
        # keeper is what breaks it.
        target = keeper.get('superseded_by_file')
        if keeper.get('superseded_by') or keeper.get('withdrawn'):
            target_doc = None
            if target:
                tpath = os.path.join(LINEUP_DIR, os.path.basename(target))
                if os.path.exists(tpath):
                    try:
                        with open(tpath, encoding='utf-8') as f:
                            target_doc = json.load(f)
                    except (OSError, ValueError):
                        target_doc = None
            if target_doc is None or target_doc.get('superseded_by') or target_doc.get('withdrawn'):
                for field in ('superseded_by', 'superseded_by_file', 'superseded_at_utc', 'superseded_reason'):
                    keeper.pop(field, None)
                keeper['reinstated_at_utc'] = read_at
                keeper['reinstated_reason'] = ('its own replacement named a file that is itself superseded or gone; '
                                               'this is the sheet for the fixture')
                fixed.append(keep[0])
        for fn, doc in group:
            if fn == keep[0]:
                continue
            if (doc.get('superseded_by') == (keeper.get('lineup_source') or '365scores')
                    and doc.get('superseded_by_file') == keep[0]):
                continue
            doc['superseded_by'] = keeper.get('lineup_source') or '365scores'
            doc['superseded_by_file'] = keep[0]
            doc['superseded_at_utc'] = read_at
            doc['superseded_reason'] = ('a second sheet for this fixture; %s is the one the index names'
                                        % keep[0])
            fixed.append(fn)
            if write:
                with open(os.path.join(LINEUP_DIR, fn), 'w', encoding='utf-8') as f:
                    json.dump(doc, f, ensure_ascii=False, indent=1)
                    f.write('\n')
        if write and keep[0] in fixed:
            with open(os.path.join(LINEUP_DIR, keep[0]), 'w', encoding='utf-8') as f:
                json.dump(keeper, f, ensure_ascii=False, indent=1)
                f.write('\n')
    return fixed


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only', nargs='*', default=None, help='match keys to consider, instead of every fixture in scope')
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--now', default=None)
    ap.add_argument('--cache', default=None, help='directory to keep day listings and game pages between runs')
    ap.add_argument('--retry-no-source', action='store_true',
                    help='ask again for a fixture data/lineups_no_sheet.json already recorded as unservable')
    args = ap.parse_args(argv)
    now = now_utc(args.now)
    read_at = iso(now)
    try:
        with open(CENTRE, encoding='utf-8') as f:
            centre = json.load(f)
        with open(INDEX, encoding='utf-8') as f:
            index = json.load(f)
    except (OSError, ValueError) as e:
        print('::error::could not read the centre or the index (%s, %s): %s' % (CENTRE, INDEX, e))
        return 2
    recorded = {}
    if os.path.exists(NO_SHEET) and not args.retry_no_source:
        try:
            with open(NO_SHEET, encoding='utf-8') as f:
                recorded = {r.get('match_key'): r for r in (json.load(f).get('fixtures') or [])
                            if r.get('state') == 'source_has_match_no_lineup'}
        except (OSError, ValueError):
            recorded = {}
    reconciled = reconcile(args.write, read_at)
    if reconciled:
        print('reconciled: %d second copy(ies) marked as replaced by the sheet the index names' % len(reconciled))
    shards = existing_shards()
    rows = []
    for m in centre.get('matches') or []:
        key = m.get('match_key')
        if not key:
            continue
        if args.only and key not in args.only:
            continue
        why = in_scope(m, now, shards)
        if not why:
            continue
        if key in recorded:
            continue
        rows.append((m, why))
    if args.limit:
        rows = rows[:args.limit]
    print('scope: %d fixture(s) kicked off with no attributable sheet (%d no sheet, %d unattributable)'
          % (len(rows), sum(1 for r in rows if r[1] == 'no_sheet'),
             sum(1 for r in rows if r[1] == 'unattributable_sheet')))
    written = kept = recorded_now = not_matched = 0
    written_keys = []
    index_updates = {}
    no_source_rows = []
    listings = {}
    for row, why in rows:
        key = row['match_key']
        day = cairo_day(row.get('kickoff_utc'))
        if not day:
            no_source_rows.append({'match_key': key, 'state': 'source_has_match_no_lineup',
                                   'why': 'no_kickoff_on_the_centre',
                                   'checked_at': read_at, 'sources': {}})
            recorded_now += 1
            continue
        if day not in listings:
            try:
                listings[day] = day_listing(day, args.cache).get('games') or []
            except Exception as e:  # noqa: BLE001 - a failed read is recorded, never a verdict on the fixture
                listings[day] = None
                print('::error::day listing %s could not be read: %s' % (day, e))
        games = listings[day]
        sources = {}
        if games is None:
            no_source_rows.append({'match_key': key, 'state': 'not_read', 'why': 'day_listing_unreadable',
                                   'checked_at': read_at, 'sources': {'365scores': 'read_failed'}})
            continue
        found, why_not = find_game(row, games)
        matched_by = 'both_names+kickoff+score'
        if not found:
            found, why_not = find_game(row, games, relaxed=True)
            matched_by = 'one_name+kickoff+score'
        sources['365scores_day_listing'] = 'no_game' if not found else 'game_%s (%s)' % (found[0].get('id'), matched_by)
        if not found:
            # No game in the listing that fits this fixture is a gap in OUR binding, not a fact about the source:
            # it is recorded as not_matched and asked again, never filed as "no source has a sheet".
            no_source_rows.append({'match_key': key, 'state': 'not_matched', 'why': why_not,
                                   'checked_at': read_at, 'sources': sources,
                                   'retry_hint': 'next_cycle'})
            not_matched += 1
            continue
        game, orientation = found
        try:
            page = game_page(game.get('id'), args.cache).get('game') or {}
        except Exception as e:  # noqa: BLE001
            print('::error::game %s could not be read: %s' % (game.get('id'), e))
            no_source_rows.append({'match_key': key, 'state': 'not_read', 'why': 'game_page_unreadable',
                                   'checked_at': read_at, 'sources': sources})
            continue
        sources['365scores_game'] = 'hasLineups=%s' % bool(page.get('hasLineups'))
        doc, why_partial = sheet_for(row, page, orientation, read_at)
        if not doc:
            # the source has this fixture and does not carry both elevens: for a fixture that has been played,
            # that is the answer, and the row says which source was asked and what it carried.
            no_source_rows.append({'match_key': key, 'state': 'source_has_match_no_lineup', 'why': why_partial,
                                   'checked_at': read_at, 'sources': sources,
                                   'retry_hint': 'never'})
            recorded_now += 1
            continue
        current = shards.get(key)
        taken = {v[0]: k for k, v in shards.items()}
        name = shard_name(key, taken, current=current if (current and not attributable(current[1])) else None)
        path = os.path.join(LINEUP_DIR, name)
        if current and current[0] != name and has_sheet(current[1]):
            old = current[1]
            old['superseded_by'] = '365scores'
            old['superseded_by_file'] = name
            old['superseded_at_utc'] = read_at
            old['superseded_reason'] = ('the sheet this file carried named no source the repo may show (%s); '
                                        '365scores carries both elevens for the same fixture'
                                        % (old.get('lineup_source') or 'none'))
            if args.write:
                with open(os.path.join(LINEUP_DIR, current[0]), 'w', encoding='utf-8') as f:
                    json.dump(old, f, ensure_ascii=False, indent=1)
                    f.write('\n')
        print('%s %s -> %s (%s)' % ('write' if args.write else 'would write', key, name, why))
        if args.write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
                f.write('\n')
        written += 1
        written_keys.append(key)
        index_updates[key] = {
            'file': 'lineups/' + name,
            'lineup_type': 'standard',
            'source': '365scores',
            'home_team_id': row.get('home_team_id'),
            'away_team_id': row.get('away_team_id'),
            'bytes': len(json.dumps(doc, ensure_ascii=False, indent=1).encode('utf-8')) + 1,
            'checked_at': read_at,
            'error': None,
        }
    if args.write and index_updates:
        merged = merge_entries(index.get('matches') or {}, index_updates)
        index['matches'] = merged
        index['counts'] = dict(index.get('counts') or {})
        index['counts'].update({
            'matches': len(merged),
            'lineup_standard': sum(1 for e in merged.values() if (e or {}).get('lineup_type') == 'standard'),
        })
        index['updated_at'] = read_at
        with open(INDEX, 'w', encoding='utf-8') as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
            f.write('\n')
    if args.write and no_source_rows:
        doc = {}
        if os.path.exists(NO_SHEET):
            try:
                with open(NO_SHEET, encoding='utf-8') as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                doc = {}
        rows_out = {r.get('match_key'): r for r in (doc.get('fixtures') or []) if r.get('match_key')}
        for r in no_source_rows:
            rows_out[r['match_key']] = r
        # a fixture that got a sheet this run is no longer unserved: its old row goes, so the file never keeps a
        # verdict about a fixture the tree now answers for.
        for k in list(rows_out):
            current = shards.get(k)
            if k in written_keys or (current is not None and attributable(current[1])):
                rows_out.pop(k, None)
        doc = {
            'schema': 'lineups-no-sheet/1',
            'note': ('A centre fixture that has kicked off and that no source this repo may read carries a sheet '
                     'for. The row says which sources were asked and what each answered, so a lane can tell "nobody '
                     'has it" from "we have not looked". A fixture here is not asked again unless the run says '
                     '--retry-no-source.'),
            'built_at': read_at,
            'counts': {'rows': len(rows_out),
                       'source_has_match_no_lineup': sum(1 for r in rows_out.values() if r.get('state') == 'source_has_match_no_lineup'),
                       'not_matched': sum(1 for r in rows_out.values() if r.get('state') == 'not_matched'),
                       'not_read': sum(1 for r in rows_out.values() if r.get('state') == 'not_read')},
            'fixtures': [rows_out[k] for k in sorted(rows_out)],
        }
        with open(NO_SHEET, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
    print('%s: written=%d no_source=%d not_matched=%d kept=%d'
          % ('wrote' if args.write else 'would write', written, recorded_now, not_matched, kept))
    return 0


if __name__ == '__main__':
    sys.exit(main())

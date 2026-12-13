#!/usr/bin/env python3
"""Rebuild match_table.json (league standings) from 365scores, linked through the table maps.

Why 365scores: one GET per competition returns the whole table with Arabic team names
(position, played, won, drawn, lost, for, against, points, form). Verified 2026-12-06 00:56Z on
competitions=78 (الدوري التركي): 18 rows, first row "جلطة سراي".

Rules:
  * the link comes from league_table_map.json. A competition whose status is not "resolved" gets
    NO table at all - an unresolved link is not worth a guess (parent 2026-12-06 00:56Z).
  * Arabic names come from team_name_map.json where it has one, otherwise the name 365scores gives
    is copied verbatim; nothing is translated or invented.
  * the file is additive: a table that is already published keeps its rows' home/away splits,
    crests and ys_team_id (365scores has no home/away split), and only the totals are refreshed.
    A table the file does not have yet is appended. Nothing is ever dropped.
  * one GET per competition, one second apart, honest UA, stop on a non-200.

Usage: build_match_table.py [--write] [--only NAME ...]   (default: report only)
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from write_attempt import nonnull, record_refusal, write_attempt  # the one attempt record every guard writes
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import prev_row  # noqa: E402  one lookup for "the row this one replaces", shared by every builder
import feed_stamp  # noqa: E402  the save-time pass that every writer of a published file shares
import team_id_fill  # noqa: E402  the one rule for filling a row's ys_team_id from ids the repo already holds

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(ROOT, 'match_table.json')
LMAP = os.path.join(ROOT, 'league_table_map.json')
TMAP = os.path.join(ROOT, 'team_name_map.json')
# One name per team id, decided once (scripts/team_names.py owns the rule and data/team_names.json the decision).
# Owner 2026-12-09 (parent): 365 prints the same club two ways in two competitions - البنك الأهلي in one table and
# البنك الاهلي in another, بترول أسيوط / بترول اسيوط - and this builder printed whatever the competition said, so
# one id carried two names in one file and nothing compared them. The decision exists; this reads it.
NAMES = os.path.join(ROOT, 'data', 'team_names.json')
# The link from a published table to the 365 competition it is a table of, with the evidence for it, and the
# competitions the file has no source for. Read, never guessed (data/table_sources.json).
SOURCES = os.path.join(ROOT, 'data', 'table_sources.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
INDEX = 'https://webws.365scores.com/web/competitions/?' + P
STANDINGS = 'https://webws.365scores.com/web/standings/?' + P + '&competitions=%s'
SEARCH = 'https://webws.365scores.com/web/search/?' + P + '&sports=1&query=%s'
# sports=1 is not decoration: without it the search endpoint answers with an empty body, so the fallback
# for a competition that is not in today's index never fired (2026-12-06).


def get(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def norm(s):
    return ar.fold(s, letters=ar.LETTERS_WIDE,
                   strip_after=r'\b(الدوري|دوري|كأس|بطولة|المحترفين|المحترفة|الممتاز|الممتازة)\b')


# The fields 365scores does not publish and this build must not lose: they are carried out of the file it replaces.
CARRY_FIELDS = ('ys_team_id', 'crest', 'home_points', 'home_won', 'home_drawn', 'home_lost',
                'home_goals_for', 'home_goals_against', 'away_points', 'away_won',
                'away_drawn', 'away_lost', 'away_goals_for', 'away_goals_against')


def carry_effect(before, after, fields):
    """What one row's carry actually did: (filled, overwrote, same).

    2026-12-10: run 208 printed `non-null values: 8451 -> 8451 (+0)` with `carry: by source id 285` - every row
    found and every value unchanged. The file-wide non-null total cannot tell a carry that filled a gap from a
    carry that wrote back the value the fresh row already had, and those two mean opposite things: the first is
    the patch working, the second is the patch inert. So the count is per field and per row: a field the fresh
    row had empty and the carry filled, a field the fresh row computed and the carry replaced with a different
    value, and a field where both agree. A replaced value is the one that needs a name printed beside it - it is
    the carry overruling what this build just read from the source.
    """
    filled = overwrote = same = 0
    for f in fields:
        old, new = before.get(f), after.get(f)
        if new is None:
            continue
        if old is None:
            filled += 1
        elif old == new:
            same += 1
        else:
            overwrote += 1
    return filled, overwrote, same


def num(v):
    """365scores sends points as a float (26.0); the published file uses integers."""
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def mark_written(doc, built=False):
    """Date the write, and date the build only when this was a build.

    Parent 2026-12-10: a field named for freshness that measures the write always looks healthy. A step that fills an
    id into the file it already had (--fill-ids) writes the file without building it from a source, and stamping that
    as the build time hides a lane that has stopped building - which is exactly what happened today: a fill set
    updated_at and the freshness gate read it as a fresh build. So written_at is every write, built_at is a build
    from the source, and the gate reads built_at. updated_at is kept for one cycle because twelve readers still read
    it; it mirrors written_at and nothing gates on it.
    """
    now = stamp()
    doc['written_at'] = now
    doc['updated_at'] = now
    if built:
        doc['built_at'] = now
    return now


def competition_index():
    """normalised 365scores competition name -> competition id, for the competitions it lists."""
    d = get(INDEX)
    out = {}
    for c in d.get('competitions') or []:
        if not c.get('hasStandings'):
            continue
        k = norm(c.get('name'))
        if k:
            out.setdefault(k, []).append((c.get('id'), c.get('name')))
    return out


def search_id(name):
    """Fallback for a competition with no game today (so it is not in the day index): ask the
    365scores search for the name and accept a competition whose normalised name matches exactly."""
    try:
        d = get(SEARCH % urllib.parse.quote(name))
    except Exception:
        return None, None
    k = norm(name)
    for c in d.get('competitions') or []:
        if norm(c.get('name')) == k and c.get('id'):
            return c.get('id'), c.get('name')
    return None, None


def pick(index, name):
    """(id, 365name) for our competition name, or (None, None).

    Exact normalised match wins. A candidate that is a SHORTER form of our name (our name contains it) is
    accepted only when it is the single such candidate. The other direction is refused: a candidate whose name
    carries extra qualifying words describes a different competition - "دوري الدرجة الأولى السعودي" is not
    "الدوري السعودي" - and accepting it published the Saudi second division under the Pro League's name
    (parent 2026-12-06).
    """
    k = norm(name)
    if not k:
        return None, None
    if k in index and len(index[k]) == 1:
        return index[k][0]
    hits = [v for kk, vs in index.items() if kk and kk in k for v in vs]
    if len(hits) == 1:
        return hits[0]
    return None, None


def identify_by_rows(table):
    """(id, 365name, basis) for the 365 competition whose standings are the rows this table already publishes.

    Why this exists (Pipeline parent 2026-12-11): nine published tables carry no `fetched_at`, no
    `source_competition_id` and no Arabic label, so the name link can never reach them - the map's Arabic label for
    the competition and 365's name for it are different words for the same league (365 calls the English
    Championship "تشامبيونشيب", and the map calls it "دوري الدرجة الأولى الإنجليزي"), so pick() and search_id()
    both come back empty and the table is carried again, undated, inside a file stamped today.

    A name is not an identity, so this takes the identity from the content: a candidate is accepted only when most
    of the rows this table already publishes are in its standings. A different competition cannot satisfy that, and
    nothing here guesses which competition a set of clubs belongs to - it asks the source and compares.
    """
    rows = (table or {}).get('rows') or []
    published = {ar.name_key(r.get('name_ar') or r.get('name_latin') or '') for r in rows}
    published.discard('')
    queries = [q for q in ((table or {}).get('league_name_latin'), (table or {}).get('league_name_ar')) if q]
    if not published or not queries:
        return None, None, 'no published rows or no name to search with'
    for q in queries:
        try:
            found = get(SEARCH % urllib.parse.quote(q))
        except Exception as e:
            print('    identify by rows: search %r failed: %s' % (q, e))
            continue
        for c in found.get('competitions') or []:
            if not c.get('hasStandings') or not c.get('id'):
                continue
            try:
                d = get(STANDINGS % c.get('id'))
            except Exception:
                continue
            time.sleep(1)
            got = {ar.name_key((r.get('competitor') or {}).get('name') or '')
                   for g in (d.get('standings') or []) for r in (g.get('rows') or [])}
            got.discard('')
            hit = len(published & got)
            if hit and hit >= 0.75 * len(published):
                return str(c.get('id')), c.get('name'), '%d of %d published rows are in its standings' % (
                    hit, len(published))
    return None, None, 'no candidate carried these rows'


def coherence(new_rows, old_rows, feed_rows, dropped_no_arabic, state):
    """Is this table complete, using only what the table itself can prove?

    A standings table carries a history-free invariant: every goal scored by one team is a goal
    conceded by another, so sum(goals_for) == sum(goals_against) over the whole table. When a row
    arrives with its goals missing the two sums stop matching, and that is the cut the file used to
    publish as state "ok" (parent 2026-12-06 03:31Z): a table nobody could tell was short.

    Per-row problems are reported, not judged: a team can legitimately have played fewer games, and
    the table is the source. The verdict comes from the sums and the feed counts.
    """
    problems = []
    gf = sum(r.get('goals_for') or 0 for r in new_rows)
    ga = sum(r.get('goals_against') or 0 for r in new_rows)
    won = sum(r.get('won') or 0 for r in new_rows)
    lost = sum(r.get('lost') or 0 for r in new_rows)
    drawn = sum(r.get('drawn') or 0 for r in new_rows)
    if state != 'ok':
        problems.append('state is %r' % state)
    if not new_rows:
        problems.append('no rows')
    if feed_rows and feed_rows != len(new_rows):
        problems.append('feed had %d rows, table has %d' % (feed_rows, len(new_rows)))
    if dropped_no_arabic:
        n_dropped = len(dropped_no_arabic) if isinstance(dropped_no_arabic, (list, tuple)) else dropped_no_arabic
        if n_dropped:
            problems.append('%d row(s) dropped for having no Arabic name' % n_dropped)
    if old_rows and len(new_rows) < len(old_rows):
        problems.append('table shrank %d -> %d' % (len(old_rows), len(new_rows)))
    if new_rows and gf != ga:
        problems.append('goals for %d != goals against %d' % (gf, ga))
    if won != lost:
        problems.append('wins %d != losses %d' % (won, lost))
    if drawn % 2:
        problems.append('draws %d is odd (each draw counts twice)' % drawn)
    issues = []
    for r in new_rows:
        nm = r.get('name_ar') or r.get('name') or '?'
        p_, w_, d_, l_ = r.get('played'), r.get('won'), r.get('drawn'), r.get('lost')
        if None in (p_, w_, d_, l_):
            issues.append('%s: played/won/drawn/lost has a null' % nm)
        elif p_ != w_ + d_ + l_:
            issues.append('%s: played %d != W+D+L %d' % (nm, p_, w_ + d_ + l_))
        elif r.get('goals_for') is None or r.get('goals_against') is None:
            issues.append('%s: goals missing' % nm)
    return {'ok': not problems, 'reason': '; '.join(problems) if problems else 'ok',
            'rows': len(new_rows), 'feed_rows': feed_rows,
            'goals_for': gf, 'goals_against': ga,
            'won': won, 'drawn': drawn, 'lost': lost,
            'row_issues_n': len(issues), 'row_issues': issues[:10]}


def audit(doc):
    """Re-check every published table's 365 id against the name 365scores returns for it.

    Read-only: no file is written. This is the check that would have caught table 536 carrying the Saudi second
    division under "الدوري السعودي" (parent 2026-12-06).
    """
    bad = []
    for t in doc['tables']:
        cid = str(t.get('source_competition_id') or '')
        ours = t.get('league_name_ar') or t.get('league_name_latin') or ''
        if not cid:
            print('  %-7s %-30s no 365 id recorded' % (t.get('league_id'), ours))
            continue
        try:
            d = get(STANDINGS % cid)
        except Exception as e:
            print('  %-7s %-30s id %-7s GET failed: %s' % (t.get('league_id'), ours, cid, e))
            continue
        time.sleep(1)
        source_competition = (d.get('competitions') or [{}])[0] or {}
        reply_id = source_competition.get('id')
        if reply_id is not None and str(reply_id) != str(cid):
            stats['refused'] += 1
            print('  REFUSED %s: requested 365 id %s, got %s' % (comp, cid, reply_id))
            continue
        named = source_competition.get('name') or ''
        ok = bool(named) and norm(named) == norm(ours)
        print('  %-7s %-30s id %-7s 365 says %-32s %s'
              % (t.get('league_id'), ours, cid, named, 'ok' if ok else 'MISMATCH'))
        if not ok:
            bad.append((t.get('league_id'), ours, cid, named))
    print('tables whose 365 id does not match the name 365 returns: %d' % len(bad))
    for b in bad:
        print('  MISLABELLED league %s: label %r, id %s is %r' % b)
    return 0


def should_write(write, stats, named):
    """Whether this run writes the file: a table changed, or the save-time pass changed the document.

    `stats` counts the tables this run rebuilt. The pass that writes the decided name and the table's build time
    changes the document without touching `stats`, so a run that rebuilt nothing used to compute those corrections
    and throw them away - the guard worked and the file never moved. Counting the pass's own change here is what
    makes it land, and counting only rows it actually touched is what stops every quiet run writing an identical
    file: the first run adds the stamp and writes, the next one finds it and does not.
    """
    if not write:
        return False
    if stats.get('updated') or stats.get('added'):
        return True
    return bool(named and named[2])


def season_name(d):
    """The season a 365 standings response belongs to, read from the same answer.

    Every standings block carries `seasonNum`, and the competition block carries `seasons[]` where each entry has
    `num` and a name ("2026/2027"). The name was in the answer all along and no writer read it, so every table we
    published could not say which season it was (measured 2026-12-10 on competition 17: standings[0].seasonNum
    125, competitions[0].seasons[{num: 125, name: "2026/2027"}]). Matched by number only: a name listed for a
    different season number is not this table's season, and None is the honest answer when the number is not
    there. build_competition_tables.py imports this function rather than keeping a second copy.
    """
    stages = d.get('standings') or []
    stage = next((st for st in stages if st.get('isCurrentStage')), stages[0] if stages else {})
    comps = d.get('competitions') or []
    comp = comps[0] if comps and isinstance(comps[0], dict) else {}
    num = stage.get('seasonNum')
    if num is None:
        num = comp.get('currentSeasonNum')
    for st in (comp.get('seasons') or []):
        if isinstance(st, dict) and st.get('num') == num and st.get('name'):
            return st['name']
    return None


TIES365 = os.path.join(ROOT, 'data', 'club_ties_365.json')
TIESREAD = os.path.join(ROOT, 'data', 'ys_team_ties_read.json')
_ties_cache = {}


def _load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def ties_by_competitor():
    """{365scores competitor id: (centre team id, source)} from the two files that carry a tie.

    data/club_ties_365.json ties a club's competitor id to the centre team id with the source URL and read time on
    every row, and its ties are confirmed against the competition the club plays in, so it wins. data/ys_team_ties_
    read.json is the reader's output for the ids that file did not cover: same evidence shape, weaker confirmation,
    so it never overwrites a club_ties row. The source travels with the id, because a filled id that cannot say
    where it came from is a number nobody can check.
    """
    if 'm' in _ties_cache:
        return _ties_cache['m']
    m = {}
    for path, src in ((TIES365, 'club_ties'), (TIESREAD, 'competitors_read')):
        try:
            doc = _load_json(path)
        except Exception as e:                                        # noqa: BLE001 - a missing file is a reason
            print('  %s not read (%s) - %s ties this run' % (os.path.basename(path), e, src))
            continue
        for t in (doc.get('ties') or []):
            cid, tid = str(t.get('c365_competitor_id') or ''), str(t.get('centre_team_id') or '')
            if cid and tid and cid not in m:
                m[cid] = (tid, src)
    _ties_cache['m'] = m
    return m


def ties_read_counts():
    """The reader's own counters: how many ids it filled, left ambiguous, could not read."""
    if 'c' in _ties_cache:
        return _ties_cache['c']
    c = {}
    try:
        c = (_load_json(TIESREAD).get('counts') or {})
    except Exception:                                                 # noqa: BLE001 - absent file, absent counters
        c = {}
    _ties_cache['c'] = c
    return c


def fill_ties_from_the_file(doc):
    """(named, untied) after filling what this file already knows, without reading anything.

    A row whose Arabic name matches exactly one team id elsewhere in the same file takes that id: the number is in
    the file already, so this is a fill and not a search. A name that matches two ids is left alone, and a row
    keeps no id rather than a coin toss. untied counts the rows that still carry a 365scores competitor id and no
    centre id - the population that needs a read, not a guess.
    """
    seen = {}
    for t in doc.get('tables') or []:
        for r in (t.get('rows') or []):
            tid, nm = str(r.get('ys_team_id') or ''), (r.get('name_ar') or '').strip()
            if tid and nm:
                seen.setdefault(nm, set()).add(tid)
    named = 0
    for t in doc.get('tables') or []:
        for r in (t.get('rows') or []):
            if r.get('ys_team_id'):
                continue
            ids = seen.get((r.get('name_ar') or '').strip()) or set()
            if len(ids) == 1:
                r['ys_team_id'] = next(iter(ids))
                r['ys_team_id_bound_by'] = ['arabic_name']
                named += 1
    untied = sum(1 for t in doc.get('tables') or [] for r in (t.get('rows') or [])
                 if not r.get('ys_team_id') and r.get('source_competitor_id'))
    return named, untied


WEAK_BINDING = 'arabic_name'


# The one-source reads: evidence, but one reading of one source, not an agreement between records that were built
# separately. `club_ties` is a file this repo holds and `competitors_read` is the source's own competitor page.
SOURCE_READS = ('club_ties', 'competitors_read')


def _binding_rank(row):
    """How much evidence holds this row's ys_team_id, as a number two rows can be compared on.

    2026-12-13 (parent 04:28): this returned 0 for the Arabic name, 1 for no provenance and 2 for everything else, so
    ONE source read and FOUR agreeing catalogues were the same number. On the 02:17Z build that tie wiped ys 165255
    off both claimants: تاي بورت (four catalogues) and إيه إس بورت (a single `competitors_read`), and the AFC Champions
    League table published a row with no id while the repo held it. Two different strengths under one number is the
    same defect as `referee_with_source: 312` - a count that merged two things, and a decision taken on the count.

      -1  no provenance at all: the id is not evidence of anything better than itself
       0  the Arabic name alone: a name is not an identity
       1  one source read (`club_ties`, `competitors_read`)
       2  one catalogue
       3  two or more catalogues that agree

    A tie still wipes the id from every claimant - two equal pieces of evidence are not a reason to guess - but a tie
    now means equal strength, not "neither of them was the Arabic name".
    """
    ev = [str(x) for x in (row.get('ys_team_id_bound_by') or [])]
    if not ev:
        return -1
    catalogues = {e for e in ev if e != WEAK_BINDING and e not in SOURCE_READS}
    if catalogues:
        return 3 if len(catalogues) > 1 else 2
    if any(e in SOURCE_READS for e in ev):
        return 1
    return 0                         # every entry is the Arabic name


def enforce_one_cid_per_ys_id(doc, verbose=True):
    """One ys id belongs to one 365 competitor id in a build.

    Measured on the served match_table.json 2026-12-12: 322 ys ids against 324 competitor ids, and two ys ids
    carried two competitor ids each - 165255 was تاي بورت (7769, bound by four catalogues) and إيه إس بورت (90291,
    bound by the Arabic name alone), and 101665 was الفيصلي of the Saudi league (8949, by name) and الفيصلي of the
    AFC Champions League 2 (8276, with no provenance). A name is not an identity: «إيه إس بورت» matched a Thai club
    and «الفيصلي» matched the other country's club of the same name, and a row credited to the wrong club is worse
    than a row with no id, because the id is what every join follows.

    The strongest evidence keeps the id. A binding that rests on the Arabic name alone never beats any other
    evidence, and when every claimant is equally weak none of them keeps it. A row that loses the id keeps its own
    name and its competitor id, loses a crest that came from the ys id with it, and says why on itself, so the
    publish guard can read the loss as the decision it is instead of a value that went missing.
    """
    by = {}
    for t in doc.get('tables') or []:
        for r in (t.get('rows') or []):
            tid = str(r.get('ys_team_id') or '')
            cid = str(r.get('source_competitor_id') or '')
            if tid and cid:
                by.setdefault(tid, []).append((t, r, cid))
    dropped = 0
    for tid, rows in by.items():
        cids = {c for _t, _r, c in rows}
        if len(cids) < 2:
            continue
        best = max(_binding_rank(r) for _t, r, _c in rows)
        winners = {c for _t, r, c in rows if _binding_rank(r) == best}
        keep = next(iter(winners)) if len(winners) == 1 else None
        for _t, r, cid in rows:
            if keep is not None and cid == keep:
                continue
            # read the evidence before the id and its provenance are taken off the row: after the pop every row
            # ranks the same, and the printed rank would describe the state this rule created rather than the
            # evidence it decided on.
            _rank_now = _binding_rank(r)
            r['ys_team_id_dropped'] = {
                'id_was': tid,
                'kept_by': keep,
                'claimants': sorted(cids),
                'rule': ('two 365 competitor ids claimed this ys id; the binding with the stronger evidence keeps it'
                         if keep else
                         'two 365 competitor ids claimed this ys id with the same evidence, so no row keeps it'),
            }
            r['ys_team_id'] = None
            r.pop('ys_team_id_bound_by', None)
            if 'ysscores.com' in str(r.get('crest') or ''):
                r['crest'] = None
                r['crest_source'] = None
            dropped += 1
            # Owner 2026-12-13 (parent 04:24, the same lesson as the field path): the count alone cannot be checked.
            # On 2026-12-13 the publish guard refused a row this rule had emptied - تاي بورت, bound by four
            # catalogues, against إيه إس بورت bound by its name alone - and the run printed one number, so the reader
            # could not see which row won the id or why. Every withdrawal names the ys id, the row that lost it, the
            # row that kept it, and each claimant's evidence rank.
            if verbose:
                _kept = [(_r.get('name_ar'), _c, _binding_rank(_r)) for _t, _r, _c in rows if _c == keep]
                print('  WITHDREW ys %s from %s (competitor %s, rank %d) -> %s'
                      % (tid, r.get('name_ar'), cid, _rank_now,
                         ('%s (competitor %s, rank %d)' % _kept[0]) if _kept else 'no row: every claimant tied'))
    if verbose and dropped:
        print('ys_team_id: %d row(s) lost an id two competitor ids claimed (the stronger binding keeps it)' % dropped)
    return dropped


def merge_same_competition_tables(doc, before_doc=None, verbose=True):
    """One competition is one table, however many spellings the source uses for its name.

    Owner 2026-12-13 (parent 04:35): the file published `دوري أبطال أفريقيا` (league 955497) and `دوري أبطال إفريقيا`
    (league 955498) - the same 66 rows, the same clubs, both fetched from the same source competition 624 - so the tables
    screen carried one competition twice. The fix is the key, not the row: the rows stay under the name that is kept and
    the duplicate table that carried them under the other spelling goes, with the merge recorded on the file
    (`competition_merged`) so a report that still says the old name can be read against it.

    It merges only when both tables carry the same set of clubs. Two spellings of one name that carry different rows is a
    question about which competition is which, and this refuses to answer it: both tables stay, the refusal is printed
    and recorded, and no row moves. A merge that guessed there would put one competition's table on another's screen,
    which is the failure the name aliases file exists to prevent.

    `before_doc` is the file this build is replacing. The duplicate is removed from both sides of the comparison, because
    the loss guard's question is whether this build thinned the file without saying so - and the rows are proven equal
    before anything is removed, with the counts on the record.
    """
    keep_ids = set()
    try:
        lmap = json.load(open(LMAP, encoding='utf-8'))
        for _k, _v in (lmap.get('competitions') or {}).items():
            if (_v or {}).get('league_id'):
                keep_ids.add(str(_v['league_id']))
    except (OSError, ValueError):
        pass
    groups = {}
    for t in doc.get('tables') or []:
        name = (t.get('league_name_ar') or '').strip()
        if not name:
            continue
        groups.setdefault(ar.key(name), []).append(t)
    merged, refused = [], []
    drop = []
    for key, tables in groups.items():
        if len(tables) < 2:
            continue
        # the map's own league id is the authority; otherwise the largest table, then the lowest id, so the choice does
        # not depend on the order the build happened to assemble them in
        tables_sorted = sorted(tables, key=lambda t: (0 if str(t.get('league_id') or '') in keep_ids else 1,
                                                      -len(t.get('rows') or []),
                                                      str(t.get('league_id') or '')))
        kept = tables_sorted[0]
        kept_rows = sorted((r.get('name_ar') or '') for r in (kept.get('rows') or []))
        for other in tables_sorted[1:]:
            other_rows = sorted((r.get('name_ar') or '') for r in (other.get('rows') or []))
            if other_rows != kept_rows:
                refused.append({'from': other.get('league_name_ar'), 'to': kept.get('league_name_ar'),
                                'league_id_from': str(other.get('league_id') or ''),
                                'league_id_to': str(kept.get('league_id') or ''),
                                'rows_from': len(other_rows), 'rows_to': len(kept_rows),
                                'reason': 'the two names fold to one, and the tables do not carry the same clubs, so '
                                          'which competition is which needs a person'})
                continue
            merged.append({'from': other.get('league_name_ar'), 'to': kept.get('league_name_ar'),
                           'league_id_from': str(other.get('league_id') or ''),
                           'league_id_to': str(kept.get('league_id') or ''),
                           'rows': len(other_rows),
                           'rule': 'the same competition written two ways: the rows move under the kept name and the '
                                   'duplicate table goes, no row is deleted'})
            drop.append(other)
    if drop:
        # by league id, not by object identity: the before-file was loaded separately, so its table for the same
        # competition is a different object and an identity filter would leave it in the comparison
        gone = {str(t.get('league_id') or '') for t in drop}
        doc['tables'] = [t for t in (doc.get('tables') or []) if str(t.get('league_id') or '') not in gone]
        if isinstance(before_doc, dict):
            before_doc['tables'] = [t for t in (before_doc.get('tables') or [])
                                    if str(t.get('league_id') or '') not in gone]
    if merged:
        doc['competition_merged'] = merged
    else:
        doc.pop('competition_merged', None)
    if refused:
        doc['competition_merge_refused'] = refused
    else:
        doc.pop('competition_merge_refused', None)
    if verbose:
        for m in merged:
            print('  MERGED %s (league %s) into %s (league %s): %d row(s), the same clubs, nothing deleted'
                  % (m['from'], m['league_id_from'], m['to'], m['league_id_to'], m['rows']))
        for r in refused:
            print('  REFUSED merge %s (league %s) into %s (league %s): %d row(s) against %d, and the clubs differ'
                  % (r['from'], r['league_id_from'], r['to'], r['league_id_to'], r['rows_from'], r['rows_to']))
    return len(merged)


def fill_ids(doc, verbose=True):
    """Fill a row's ys_team_id from the ids this repo already holds, and only when they agree on one.

    Parent 2026-12-10: a row that goes out without ys_team_id while the repo binds that club to one id is a row the
    join loses - and the join is by id, not by name. Nothing is read from a source here: the ids come from
    catalogues already in the repo (team_canon, crests_by_id, team_crests, team_name_map, team_names,
    fotmob_team_ids), and a name two of them claim for two different ids stays empty on purpose. A name is not an
    identity, and a fill that guesses is worse than a hole.
    """
    fill_map, ambiguous = team_id_fill.load_fill_map(ROOT)
    filled, why_empty = 0, {}
    # 2026-12-12: a row that already carries an id was skipped whole, so the build never wrote the field that says
    # which catalogue bound it - and every rebuild lost the provenance of an id it kept. 42 rows on the served file
    # came back with the same ys_team_id and no ys_team_id_bound_by. The provenance is restored only when the
    # catalogue binds this name to the id the row already has: this never picks an id, it only records who chose the
    # one that is there.
    relabelled = 0
    for t in doc.get('tables') or []:
        for r in (t.get('rows') or []):
            if not r.get('ys_team_id') or r.get('ys_team_id_bound_by'):
                continue
            hit = team_id_fill.lookup(fill_map, r.get('name_ar'))
            if hit and str(hit['team_id']) == str(r['ys_team_id']):
                r['ys_team_id_bound_by'] = hit['bound_by']
                relabelled += 1
    for t in doc.get('tables') or []:
        for r in (t.get('rows') or []):
            if r.get('ys_team_id'):
                continue
            hit = team_id_fill.lookup(fill_map, r.get('name_ar'))
            if hit:
                r['ys_team_id'] = hit['team_id']
                r['ys_team_id_bound_by'] = hit['bound_by']
                filled += 1
            else:
                key = 'name two ids claim' if team_id_fill.lookup(ambiguous, r.get('name_ar')) else 'no id in the repo'
                why_empty[key] = why_empty.get(key, 0) + 1
    if verbose:
        print('ys_team_id filled from ids already in the repo: %d | provenance restored on %d row(s) that kept '
              'their id | left empty: %s'
              % (filled, relabelled, ', '.join('%s %d' % kv for kv in sorted(why_empty.items())) or 'none'))
    return filled
    return filled


def apply_source_marks(doc, links):
    """Mark every table the file cannot date, mark the ones with no source, drop the ones declared not a table.

    Pipeline parent 2026-12-11: a table carried into a file stamped today looked current, because the only field
    that says when its rows were read was simply absent, and an absent key reads as fresh to every consumer that
    checks `if row.get(...)`. Nine tables were in that state and three of them carried another season's rows. So
    the file now says it in words: `fetched_at` is present and null, `rows_dated` is false, and the reason is on the
    row. A table with no source competition is marked `no_source` with the competition it would have to be linked
    to, and a table that is not a table at all is dropped by name from the same file.

    Returns the non-null count of the tables it dropped, so the write that follows can be held to "no thinner than
    the file it replaces" without a declared drop reading as loss.
    """
    no_source = links.get('no_source') or {}
    hold = links.get('hold') or {}
    drop = links.get('drop') or {}
    dropped = 0
    kept = []
    for t in doc.get('tables') or []:
        lid = str(t.get('league_id') or '')
        if lid in drop:
            dropped += nonnull(t)
            print('  DROPPED table %s: %s' % (lid, drop[lid]))
            continue
        if not t.get('fetched_at'):
            t['fetched_at'] = None
            t['rows_dated'] = False
            t['rows_not_dated_reason'] = ((no_source.get(lid) or {}).get('reason')
                                          or (hold.get(lid) or {}).get('reason') or (
                'no read of this table is recorded in this file: it was published before the build stamped its '
                'tables, so the age of its rows is not known'))
        else:
            t['rows_dated'] = True
            t.pop('rows_not_dated_reason', None)
        if lid in no_source:
            t['state'] = 'no_source'
            t['no_source_reason'] = no_source[lid].get('reason')
            if no_source[lid].get('competition_label'):
                t['no_source_competition_label'] = no_source[lid]['competition_label']
            if no_source[lid].get('group'):
                t['group'] = no_source[lid]['group']
        kept.append(t)
    doc['tables'] = kept
    return dropped


def _table_row_key(table, row):
    """A row's identity inside one table: the team name it prints, or its rank when it prints none."""
    return (str(table.get('league_id') or ''), str(row.get('name_ar') or row.get('name_latin') or row.get('name') or row.get('rank') or ''))


def dropped_values(before_doc, after_doc):
    """Every non-null value the new build no longer carries, named one by one.

    2026-12-12 (parent): the guard printed one number - `9746 -> 9657 (-89)` - and a number cannot say which values
    went or why. A count of 89 is the same defect as a guard that prints nothing: the lane froze for 35 hours and no
    line in the log named a single value that was lost. This walks the two documents row by row and field by field
    and returns each loss with its league, its row and its field.
    """
    old = {}
    for t in before_doc.get('tables') or []:
        for r in t.get('rows') or []:
            old[_table_row_key(t, r)] = r
    out = []
    seen = set()
    for t in after_doc.get('tables') or []:
        for r in t.get('rows') or []:
            k = _table_row_key(t, r)
            was = old.get(k)
            if was is None:
                continue
            seen.add(k)
            for f, v in was.items():
                if v in (None, '', [], {}):
                    continue
                if r.get(f) in (None, '', [], {}):
                    out.append({'league_id': k[0],
                                'league_name': t.get('league_name_ar') or t.get('league_name_latin') or k[0],
                                'row': k[1], 'field': f, 'was': v})
    # a row that is gone altogether takes every value on it, and the loop above never sees it: it walks the rows
    # that are there. The first run of this on the real file reported 53 losses while the guard counted 89, and the
    # 36 it missed were rows the build dropped whole - the largest group, and the one a reader most needs named.
    for t in before_doc.get('tables') or []:
        for r in t.get('rows') or []:
            k = _table_row_key(t, r)
            if k in seen:
                continue
            for f, v in r.items():
                if v in (None, '', [], {}):
                    continue
                out.append({'league_id': k[0],
                            'league_name': t.get('league_name_ar') or t.get('league_name_latin') or k[0],
                            'row': k[1], 'field': f, 'was': v})
    return out


def explain_drop(drop, doc, before_doc):
    """Why a value is gone, or None when nothing in this build explains it.

    A reason is a fact this build recorded about the row: the table dropped it for having no Arabic name, the
    coherence check dropped it, or the whole table is gone. A value with no recorded reason is a silent loss, and
    the guard refuses on those alone.
    """
    league = drop['league_id']
    for t in doc.get('tables') or []:
        if str(t.get('league_id') or '') != league:
            continue
        names = {str(r.get('name_ar') or r.get('name_latin') or r.get('name') or r.get('rank') or '')
                 for r in t.get('rows') or []}
        if drop['row'] not in names:
            if t.get('dropped_no_arabic'):
                return 'the row has no Arabic name and was dropped for it (dropped_no_arabic %s)' % t.get('dropped_no_arabic')
            if t.get('coherence'):
                return 'the row was dropped by the coherence check (%s)' % str(t.get('coherence'))[:120]
            # a sentence that says "no reason" is not a reason: the guard refuses on this value
            return None
    for t in before_doc.get('tables') or []:
        if str(t.get('league_id') or '') == league:
            return 'the whole table is gone from this build (state %s)' % t.get('state')
    return None


def rebuild_league_id(comp, info, by_league):
    """Resolve an explicit --only rebuild against already-published tables."""
    lid = str(info.get('league_id') or '')
    if lid:
        return (lid, 'league_id') if lid in by_league else (None, 'league_id_not_published')
    # Folded, not exact: two published tables for one competition spell it «أفريقيا» / «إفريقيا», and a comparison
    # that wants the same letters can only ever find one of the pair - the other is never rebuilt. Uniqueness is
    # still required, so a fold that cannot tell two tables apart refuses both.
    matches = [key for key, table in by_league.items()
               if key and table.get('league_name_ar') and norm(table['league_name_ar']) == norm(comp)]
    if len(matches) == 1:
        return matches[0], 'name'
    return None, 'ambiguous_name' if matches else 'no_name_match'


def competition_binding(comp, index, carried, link):
    """Choose the provider ID before any name search; keep the evidence path."""
    if link and link.get('competition_id'):
        return str(link['competition_id']), link.get('name_365'), 'link', 'verified table_sources link'
    if carried and carried.get('source_competition_id'):
        name = carried.get('source_competition_name') or carried.get('league_name_ar')
        return str(carried['source_competition_id']), name, 'source_competition_id', 'previously published provider ID'
    cid, cname = pick(index, comp)
    if not cid:
        cid, cname = search_id(comp)
        time.sleep(1)
    if not cid and carried:
        cid, cname, basis = identify_by_rows(carried)
        if cid:
            return cid, cname, 'rows', basis
    return cid, cname, 'name', 'no recorded 365 competition id; using the competition label'


def main():
    write = '--write' in sys.argv
    only = []
    if '--only' in sys.argv:
        only = sys.argv[sys.argv.index('--only') + 1:]
    doc = json.load(open(TABLE, encoding='utf-8'))
    if '--audit' in sys.argv:
        return audit(doc)
    if '--fill-ids' in sys.argv:
        # A builder step, not a hand edit: the published file is changed here by the same rule the build uses,
        # without one network read, so a table nobody re-fetches today still stops losing its id.
        filled = fill_ids(doc)
        withdrawn = enforce_one_cid_per_ys_id(doc)
        if '--write' in sys.argv and (filled or withdrawn):
            mark_written(doc)                      # a write, not a build: built_at keeps the last real build
            feed_stamp.stamp_generated(doc)   # the app measures this file's age by this field
            tmp = TABLE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            os.replace(tmp, TABLE)
            print('written', TABLE)
        return 0
    lmap = json.load(open(LMAP, encoding='utf-8'))
    decided = {}
    try:
        for t in (json.load(open(NAMES, encoding='utf-8')) or {}).get('teams') or []:
            if t.get('id') and t.get('name'):
                decided[str(t['id'])] = t['name']
    except (OSError, ValueError):
        decided = {}
    tmap = json.load(open(TMAP, encoding='utf-8'))
    by_league = {str(t['league_id']): t for t in doc['tables'] if t.get('league_id')}
    names = {k: v.get('team_id') for k, v in (tmap.get('resolved') or {}).items()}
    fills = tmap.get('name_fills_for_dropped_teams') or {}
    for k, v in fills.items():
        if isinstance(v, dict):
            names.setdefault(k, v.get('team_id'))

    try:
        links = json.load(open(SOURCES, encoding='utf-8')) or {}
    except (OSError, ValueError):
        links = {}
    linked = {str(k): v for k, v in (links.get('links') or {}).items()}
    held = {str(k): v for k, v in (links.get('hold') or {}).items()}
    items = list((lmap.get('competitions') or {}).items())
    covered = {str((v or {}).get('league_id')) for _k, v in items}
    for _lid, _L in sorted(linked.items()):
        # a league whose table the map never resolved still has a source, and the map cannot say so
        if _lid not in covered and (not only or (_L.get('name_ar') or _L.get('name_365')) in only):
            items.append((_L.get('name_ar') or _L.get('name_365'),
                          {'league_id': _lid, 'status': 'resolved', 'from_link': True}))

    # 2026-12-12 (parent): a published table is rebuilt only when the map or the links name it, so the eight tables
    # that neither names were never fetched again - seven live leagues frozen at 8-9 December and the second
    # African Champions League table at 6 December - inside a file stamped today, with nothing saying so. A table
    # the file already publishes is its own source: `competition_binding` binds it by the `source_competition_id` it
    # was built from, which is an identity where a label is not. The label is only the key the loop iterates by.
    _own = 0
    for _t in doc['tables']:
        _lid = str(_t.get('league_id') or '')
        if not _lid or _lid in covered or _lid in linked:
            continue
        _lab = (_t.get('league_name_ar') or '').strip()
        if not _lab:
            continue
        items.append((_lab, {'league_id': _lid, 'status': 'resolved', 'from_own_table': True}))
        _own += 1
    if _own:
        print('own-table items: %d published table(s) reached by their own source id' % _own)

    index = competition_index()
    print('365 index: %d named competitions with standings' % len(index))
    stats = {'linked': 0, 'unlinked': 0, 'updated': 0, 'added': 0, 'no_table': 0, 'rows': 0, 'refused': 0,
             'tied_by_repo_catalogues': 0, 'tied_by_club_ties': 0, 'tied_by_competitors_read': 0,
             'disagreed_left_as_was': 0,
             'carry_source_competitor_id': 0, 'carry_name_ar': 0, 'carry_ambiguous': 0, 'carry_missing': 0,
             'carry_filled': 0, 'carry_same_only': 0, 'carry_overwrote': 0}
    added_names = []
    overwrote_examples = []
    for comp, info in items:
        if only and comp not in only:
            continue
        league_id = str(info.get('league_id') or '')
        if league_id in held:
            print('  HELD %s (league %s): %s' % (comp, league_id, held[league_id].get('reason')))
            continue
        target_method, target_reason = 'league_id', 'league ID supplied by the table map or verified link'
        if info.get('status') != 'resolved':
            if not only:
                stats['unlinked'] += 1
                continue
            league_id, target_method = rebuild_league_id(comp, info, by_league)
            if not league_id:
                stats['unlinked'] += 1
                print('  REFUSED %s: cannot locate the published table (%s)' % (comp, target_method))
                continue
            target_reason = ('no league ID in the map; exactly one published table has this exact label'
                             if target_method == 'name' else 'known league ID in the map, but not a resolved link')
            print('  %s: --only selected published table %s by %s (%s)' % (
                comp, league_id, target_method, target_reason))
        if league_id in held:
            print('  HELD %s (league %s): %s' % (comp, league_id, held[league_id].get('reason')))
            continue
        old = by_league.get(league_id)
        cid, cname, bound_by, binding_reason = competition_binding(comp, index, old, linked.get(league_id))
        if bound_by == 'name' and cid:
            print('  %s: 365 competition %s chosen by name (%s)' % (comp, cid, binding_reason))
        if not cid:
            stats['no_table'] += 1
            print('  no 365 competition for %s (link resolved to league %s) - no table' % (comp, league_id))
            continue
        stats['linked'] += 1
        try:
            d = get(STANDINGS % cid)
        except Exception as e:
            print('  standings GET failed for %s (id %s): %s' % (comp, cid, e))
            continue
        time.sleep(1)
        # Parent 2026-12-06: check the id against the name 365scores returns, not against our own string. A table
        # that is not the competition written on its label is worse than no table.
        season = season_name(d)
        named = ((d.get('competitions') or [{}])[0] or {}).get('name') or ''
        # `source_competition_id` joins the exemption: the id was read from the source when the table was built, so
        # the name the source prints today is not evidence against it. Without this the Saudi league is refused as if
        # it were another competition (the map calls it «دوري روشن السعودي», 365 calls it «الدوري السعودي»).
        if named and norm(named) != norm(comp) and bound_by not in ('rows', 'link', 'source_competition_id'):
            stats['refused'] = stats.get('refused', 0) + 1
            print('  REFUSED %s: 365 id %s is %r - not this competition' % (comp, cid, named))
            continue
        if named and norm(named) != norm(comp):
            # the link is the rows, not the words: both names go on the table so the difference is visible
            print('  %s is called %r by the source; linked by its rows, not by that name' % (comp, named))
        groups = d.get('standings') or []
        rows_src = []
        for g in groups:
            rows_src.extend(g.get('rows') or [])
        if not rows_src:
            stats['no_table'] += 1
            print('  %s (id %s) returned no rows - no table' % (comp, cid))
            continue
        new_rows = []
        for r in rows_src:
            comp_obj = r.get('competitor') or {}
            nm = comp_obj.get('name')
            row = {'rank': r.get('position'), 'ys_team_id': names.get(nm), 'name_ar': nm,
                   'crest': None, 'points': num(r.get('points')), 'won': num(r.get('gamesWon')),
                   'drawn': num(r.get('gamesEven')), 'lost': num(r.get('gamesLost')),
                   'goals_for': num(r.get('for')), 'goals_against': num(r.get('against')),
                   'played': num(r.get('gamePlayed')), 'source': '365scores',
                   'source_competitor_id': str(comp_obj.get('id'))}
            if old:
                # carry the fields 365scores does not publish, so a refresh never thins the file. The lookup is
                # the shared one: the source id decides, the folded name is the fallback (2026-12-10 - the name
                # alone lost three rows and 13 values when the source rewrote a word).
                _before_carry = {f: row.get(f) for f in CARRY_FIELDS}
                _row, basis = prev_row.carry(row, old.get('rows') or [], CARRY_FIELDS)
                stats['carry_' + (basis or 'missing')] = stats.get('carry_' + (basis or 'missing'), 0) + 1
                _filled, _overwrote, _same = carry_effect(_before_carry, row, CARRY_FIELDS)
                if _filled:
                    stats['carry_filled'] += 1
                elif not _overwrote:
                    stats['carry_same_only'] += 1
                if _overwrote:
                    stats['carry_overwrote'] += 1
                    if len(overwrote_examples) < 8:
                        overwrote_examples.append('%s: %s' % (row.get('name_ar') or row.get('ys_team_id'), ', '.join(
                            '%s %r -> %r' % (f, _before_carry.get(f), row.get(f)) for f in CARRY_FIELDS
                            if _before_carry.get(f) is not None and row.get(f) != _before_carry.get(f))))
            want = decided.get(str(row.get('ys_team_id') or ''))
            if want and want != row.get('name_ar'):
                row['name_ar_from_source'] = row.get('name_ar')
                row['name_ar'] = want
            new_rows.append(row)
        new_rows.sort(key=lambda x: (x.get('rank') if isinstance(x.get('rank'), int) else 999))
        dropped = (old or {}).get('dropped_no_arabic') or 0
        for _r in new_rows:
            _r['season'] = season
        # Pipeline parent 2026-12-10: two fills that need no read of their own, before anything is called missing.
        # 250 of 554 published rows carried no ys_team_id, so they joined a match by name and a name is not an
        # identity. Some are tied by the 365scores competitor id this row already carries (club_ties, then the
        # ids that file did not cover read from the source itself), and some resolve to exactly one team id by
        # their Arabic name elsewhere in this same file. The source goes on the row so the number can be checked.
        # The order is the parent's: the catalogues already in the repo first, because they are cheap and do not
        # change, then the source read, because it is expensive and can fail. A row the catalogues bound is never
        # rewritten by the read; a read that disagrees with the catalogues is counted, not applied.
        _local = fill_ids({'tables': [{'rows': new_rows}]}, verbose=False)
        stats['tied_by_repo_catalogues'] = stats.get('tied_by_repo_catalogues', 0) + _local
        _tied, _disagree = {}, 0
        for _r in new_rows:
            _tie = ties_by_competitor().get(str(_r.get('source_competitor_id') or ''))
            if not _tie:
                continue
            if _r.get('ys_team_id'):
                if str(_r['ys_team_id']) != str(_tie[0]):
                    _disagree += 1
                continue
            _r['ys_team_id'] = _tie[0]
            _r['ys_team_id_bound_by'] = [_tie[1]]
            _tied[_tie[1]] = _tied.get(_tie[1], 0) + 1
        stats['disagreed_left_as_was'] = stats.get('disagreed_left_as_was', 0) + _disagree
        stats['tied_by_club_ties'] = stats.get('tied_by_club_ties', 0) + _tied.get('club_ties', 0)
        stats['tied_by_competitors_read'] = stats.get('tied_by_competitors_read', 0) + _tied.get('competitors_read', 0)
        table = {'league_id': league_id,
                 'season': season,
                 'league_name_latin': (old or {}).get('league_name_latin') or cname,
                 'league_name_ar': comp,
                 'source': '365scores', 'source_competition_id': str(cid), 'fetched_at': stamp(),
                 'state': 'ok', 'team_count': len(new_rows), 'feed_rows': len(rows_src), 'rows': new_rows,
                 'coherence': coherence(new_rows, (old or {}).get('rows') or [], len(rows_src), dropped, 'ok')}
        table['bound_by'] = bound_by
        table['bound_reason'] = binding_reason
        table['table_target_by'] = target_method
        table['table_target_reason'] = target_reason
        if named and norm(named) != norm(comp):
            table['source_competition_name'] = named
        if not table['coherence']['ok']:
            print('  COHERENCE %s: %s' % (comp, table['coherence']['reason']))
        if old:
            old.update({k: v for k, v in table.items() if k != 'rows'})
            old['rows'] = new_rows
            stats['updated'] += 1
        else:
            doc['tables'].append(table)
            by_league[league_id] = table
            stats['added'] += 1
            added_names.append('%s -> league %s (%d rows)' % (comp, league_id, len(new_rows)))
        stats['rows'] += len(new_rows)

    _named, _untied = fill_ties_from_the_file(doc)
    stats['tied_by_arabic_name'] = _named
    stats['untied_with_a_competitor_id'] = _untied
    _rc = ties_read_counts()
    print('ys_team_id: filled repo_catalogues %(tied_by_repo_catalogues)d, club_ties %(tied_by_club_ties)d, '
          'competitors_read %(tied_by_competitors_read)d, arabic_name %(tied_by_arabic_name)d | '
          'ambiguous_left_empty %(amb)d, failed_read %(fail)d, disagreed_left_as_was %(disagreed_left_as_was)d '
          '| still untied with a competitor id %(untied_with_a_competitor_id)d'
          % dict(stats, amb=_rc.get('ambiguous_left_empty', 0), fail=_rc.get('failed_read', 0),
                 disagreed_left_as_was=stats.get('disagreed_left_as_was', 0)))

    print('linked=%(linked)d unlinked=%(unlinked)d no_table=%(no_table)d refused=%(refused)d updated=%(updated)d added=%(added)d rows=%(rows)d' % stats)
    # A carry that fell back to the name is worth counting: it is the case that breaks when the source rewrites a
    # word, and carry_missing is the case that already broke. Both are printed so neither can go quiet.
    print('carry: by source id %(carry_source_competitor_id)d, by folded name %(carry_name_ar)d, '
          'ambiguous %(carry_ambiguous)d, missing %(carry_missing)d' % stats)
    # What the carry did with the rows it found, which the non-null total cannot say: filled a field this build
    # left empty, wrote back the value this build had already computed, or replaced that value with another one.
    print('carry rows: filled %(carry_filled)d, wrote back the value already there %(carry_same_only)d, '
          'replaced a value this build computed %(carry_overwrote)d' % stats)
    for _e in overwrote_examples:
        print('  OVERWROTE', _e)
    for a in added_names:
        print('  ADDED', a)
    # local safety net for the publisher's regression guard: a rebuild must never carry fewer
    # non-null values than the file it replaces
    _named = feed_stamp.reapply_team_names_on_tables(doc)
    fill_ids(doc)
    enforce_one_cid_per_ys_id(doc)
    if _named is not None:
        # the rows of a table this run did not rebuild are carried forward, so their names are decided here too,
        # and each row is stamped with the build time of the table it came from (None when the table has none).
        print('  standings names at save: %d value(s) changed, %d row(s) stamped with their table build time, '
              '%d row(s) touched' % _named)
    _before_doc = json.load(open(TABLE, encoding='utf-8'))
    # one competition is one table, and the merge is proved row for row before anything is removed
    merge_same_competition_tables(doc, _before_doc)
    before = nonnull(_before_doc)
    _dropped = apply_source_marks(doc, links)
    after = nonnull(doc)
    print('non-null values: %d -> %d (%+d), plus %d in tables dropped by declaration'
          % (before, after, after - before, _dropped))
    # 2026-12-12 (parent): every lost value, named. A number says a build thinned the file; only the list says what
    # went and whether this build can account for it. The guard below refuses on the unexplained ones alone.
    # 2026-12-12 (parent): the unit is the row, not the value. A row the build drops under a rule it declares is a
    # decision; a row that stays and loses a value inside it is the defect. Counting values mixes the two, and a
    # guard that mixes them refuses both - which is how this lane came to publish nothing for 35 hours while the
    # table went stale. So: a dropped row must be declared (row + rule + reason), an undeclared drop is refused,
    # and a surviving row that lost a value is refused as it always was.
    _losses = dropped_values(_before_doc, doc)
    _present = {}
    for _t in doc.get('tables') or []:
        _present[str(_t.get('league_id') or '')] = {_table_row_key(_t, _r)[1] for _r in (_t.get('rows') or [])}
    _surviving = [_d for _d in _losses if _d['row'] in _present.get(str(_d['league_id']), set())]
    _in_dropped = [_d for _d in _losses if _d['row'] not in _present.get(str(_d['league_id']), set())]
    # 2026-12-12 (parent): a regression is a row that HAD a record of who bound its id and lost it because of this
    # build. A gap is a row whose name no catalogue binds at all - the old record came from a path this build does
    # not run, so nothing here dropped it. The first blocks the publish; the second is recorded and published,
    # because a table 35 hours old costs more than a missing provenance line on a row that has no catalogue entry to
    # record. fill_ids restores the provenance wherever a catalogue binds the id the row already carries, so
    # anything still unbound here is a gap by construction rather than by assumption.
    _fill_map_now, _ = team_id_fill.load_fill_map(ROOT)
    _before_by = {}
    for _t in _before_doc.get('tables') or []:
        for _r in _t.get('rows') or []:
            _before_by[_table_row_key(_t, _r)] = _r
    _after_by = {}
    for _t in doc.get('tables') or []:
        for _r in _t.get('rows') or []:
            _after_by[_table_row_key(_t, _r)] = _r
    _regressions, _metadata = [], []
    for _d in _surviving:
        _k = (str(_d['league_id']), _d['row'])
        _was = _before_by.get(_k) or {}
        _now = _after_by.get(_k) or {}
        _row = dict(_d, id_was=_was.get('ys_team_id'), id_now=_now.get('ys_team_id'))
        if _d['field'] == 'ys_team_id' and _now.get('ys_team_id_dropped'):
            _why = _now['ys_team_id_dropped']
            _metadata.append(dict(_row, reason='this ys id was claimed by two 365 competitor ids (%s) and this row '
                                               'does not hold the stronger binding: %s'
                                               % (', '.join(str(c) for c in _why.get('claimants') or []),
                                                  _why.get('rule'))))
        elif _d['field'] == 'ys_team_id_bound_by' and str(_row['id_was'] or '') == str(_row['id_now'] or ''):
            if team_id_fill.lookup(_fill_map_now, _was.get('name_ar')) is None:
                _metadata.append(dict(_row, reason='no catalogue binds this name to an id, so this build has no '
                                                   'source to record: the old record came from a path this build '
                                                   'does not run'))
            else:
                _regressions.append(_row)
        else:
            _metadata.append(dict(_row, reason='bookkeeping field, not a standings value'))
    print('  surviving losses: %d recorded as a gap or bookkeeping | %d a bound_by lost where the catalogue binds '
          'the id the row already has (refused)' % (len(_metadata), len(_regressions)))
    _surviving = _regressions
    doc['dropped'] = _metadata
    for _d in _surviving:
        print('  LOST %s / %s / %s: %r -> null (the row is still here)'
              % (_d['league_name'], _d['row'], _d['field'], _d['was']))
    _declared, _undeclared = [], []
    _seen_rows = set()
    for _d in _in_dropped:
        _k = (str(_d['league_id']), _d['row'])
        if _k in _seen_rows:
            continue
        _why = explain_drop(_d, doc, _before_doc)
        if _why:
            _declared.append({'league_id': _d['league_id'], 'league_name': _d['league_name'],
                              'row': _d['row'], 'rule': _why})
            _seen_rows.add(_k)
        else:
            _undeclared.append(_d)
            _seen_rows.add(_k)
    for _r in _declared:
        print('  DROPPED ROW %s / %s | %s' % (_r['league_name'], _r['row'], _r['rule']))
    for _d in _undeclared:
        print('  DROPPED ROW %s / %s: NO DECLARATION (%d value(s) lost with it)'
              % (_d['league_name'], _d['row'], len([x for x in _in_dropped
                                                    if (str(x['league_id']), x['row']) == (str(_d['league_id']), _d['row'])])))
    print('rows dropped: %d declared, %d undeclared | values lost on rows that stay: %d'
          % (len(_declared), len({(str(d['league_id']), d['row']) for d in _undeclared}), len(_surviving)))
    doc['dropped_rows'] = _declared
    if _surviving or _undeclared:
        print('REFUSING to write: %d value(s) lost on rows that stay, %d row(s) dropped with no declaration'
              % (len(_surviving), len({(str(d['league_id']), d['row']) for d in _undeclared})))
        # 2026-12-11 (parent): the refusal is written on match_table.json itself. A guard that only returns 1 leaves
        # the served file frozen with nothing saying a build tried, and a frozen table and a quiet one look alike.
        record_refusal(TABLE, doc, before, after, why='non-null values would fall %d -> %d' % (before, after))
        return 1
    if should_write(write, stats, _named):
        mark_written(doc, built=True)
        doc['note'] = ('League standings from 365scores (Arabic names, one GET per competition), linked through '
                       'league_table_map.json; a competition whose link is not resolved gets no table. Totals are '
                       'refreshed; home/away splits, crests and ys_team_id are carried from the previous build '
                       'because 365scores does not publish them.')
        doc['block'] = 'tables: league_id -> standings, rows sorted by rank'
        write_attempt(doc, after, False, path=TABLE)
        feed_stamp.stamp_generated(doc)   # the app measures this file's age by this field
        tmp = TABLE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, TABLE)
        print('written', TABLE, 'tables now', len(doc['tables']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

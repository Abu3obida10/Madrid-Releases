#!/usr/bin/env python3
"""Merge the lineups lane's export into the served files as data, never as a second producer.

Owner 2026-12-07 (parent): the lane that reads 365scores and SofaScore writes to a clone with no credentials, so
nothing it read ever reached the served index - the served shard said `predicted 4` for a day whose real build said
`predicted 10`. The lane exports its work in the index's own shape and this script merges it. Two builders against
one source would be the same defect in a new coat, so this one only merges: build_expected_lineups.py does not run.

The rules, in the order they decide:
  * ownership is the incoming entry's `source`. Only a lane entry (365scores, sofascore) is merged; an entry the
    bot itself read is never replaced by a lane entry that is older.
  * `checked_at` is per fixture and is never inherited. An entry keeps the time of the read that produced it. The
    document never claims to be fresher than the oldest entry it vouches for: it carries `oldest_checked_at` and
    the count of entries that have no read time at all.
  * a fixture the export does not carry keeps whatever the index already had. The merge adds and replaces by key,
    and it never blanks a sheet the bot read itself. It removes one thing only: a sheet this lane owns that the
    export now speaks against - a source the lane read in this cycle with no XI for that side, or a carried sheet
    the lane is retiring. Owner 2026-12-09 (parent): "a carried sheet must not stay attached as if it were read".
  * the per-match files the entries point at travel with them, and a predicted XI also lands in
    expected_lineups.json's `fixtures` (same per-fixture checked_at rule), which is what the shard builder reads.

usage: merge_lineups_export.py --export PATH [--files-dir DIR] [--write]
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_expected_lineups as bel  # noqa: E402  the one owner of `rows`
import feed_stamp  # noqa: E402
import formation_pitch  # noqa: E402

INDEX = os.path.join(ROOT, 'lineups_index.json')
PREDICTED = os.path.join(ROOT, 'expected_lineups.json')
LINEUPS = os.path.join(ROOT, 'lineups')

LANE_SOURCES = ('365scores', 'sofascore')
# The sources the repo's own builder reads. A `none` from one of these is a real read; a `none` from the
# builder about a source it never opens is not a newer word about that source's sheet.
BUILDER_SOURCES = {'365scores'}
INDEX_FIELDS = ('file', 'lineup_type', 'source', 'source_by_side', 'status_by_side', 'name_script',
                'checked_at', 'rows', 'kickoff_utc', 'competition_ar', 'home_name_ar', 'away_name_ar',
                # the lane records how it read and how old the read was, and this whitelist
                # is what survives into the index. A field that exists upstream and is dropped here is the same loss as
                # a field that stopped being true, so both travel with the entry.
                'read_mode', 'read_age_s')


# The counters the builder computes and this function has no way to recompute. They are carried across the rewrite
# instead of being dropped: a counter computed and then overwritten is a number that never arrives.
CARRY_COUNTERS = ('read_zero', 'zero_yield', 'sofascore', 'by_source', 'competition_gate', 'unmapped_by_coverage')


def drop_short_sides(doc):
    """A side that is not eleven named players is not a team sheet, whoever put it there.

    Owner 2026-12-15 (parent, this lane): `build_expected_lineups.py` refuses to publish a short side, and this merge
    runs after it and can put one back from the lane's export - a side the source confirmed with three starters went
    out as `both`. It also rewrote `counts` from the file without the builder's own counters, so `partial_sheets`
    and `by_xi_state` were written by the builder every cycle and never reached the published file. Both halves are
    fixed here, at the last writer, because this is the file the app reads.
    """
    dropped = []
    for f in doc.get('fixtures') or []:
        if not isinstance(f, dict):
            continue
        short = dict(f.get('partial_sides') or {})
        for s in ('home', 'away'):
            side = f.get(s)
            if not isinstance(side, dict):
                continue
            starters = side.get('starters') or []
            named = [p for p in starters
                     if isinstance(p, dict) and (p.get('name_ar') or p.get('name_latin'))]
            if len(named) != len(starters):
                side['starters'] = named
            n = len(side.get('starters') or [])
            if 0 < n < 11:
                f[s] = None
                short[s] = n
                dropped.append((f.get('match_key'), s, n))
        if short:
            f['partial_sides'] = short
            n = short.get('home', short.get('away'))
            f['reason_ar'] = (bel.ONE_SIDE_PARTIAL_AR % n) if (f.get('home') or f.get('away')) else (bel.PARTIAL_AR % n)
        # the state is restated only for a row this function changed. A fixture's state is the builder's word about
        # what it read, and a merge that rewrites it for every row is a second opinion nobody asked for.
        # restated from what the row carries, not from whether a side is truthy: a side with one starter is not a
        # sheet, and a side with eleven is (owner 18:49: a state is generated from the row, never written beside it).
        if short:
            f['state'] = shape_of(f)
            if f['state'] == 'both':
                f['reason_ar'] = None
    return dropped


def shape_of(row):
    """What the row carries: 'both', 'one_side', 'none' or 'partial'. The rule both writers count by.

    The builder has the same function (`sides_shape`); it is written twice on purpose, because a lane script that
    imports a module the test trees do not carry is how the whole lane went red on 2026-12-16 (`ModuleNotFoundError:
    No module named 'prune_lineups_index'`). tests/test_a_row_says_what_it_carries.py holds the two to one answer.
    """
    def full(side):
        return len(((side or {}).get('starters')) or []) >= 11
    h, a = full((row or {}).get('home')), full((row or {}).get('away'))
    if h and a:
        return 'both'
    if h or a:
        return 'one_side'
    n = [len((((row or {}).get(s)) or {}).get('starters') or []) for s in ('home', 'away')]
    return 'none' if n == [0, 0] else 'partial'


# the states that assert a shape, and the shape each one asserts. The builder holds the same table
# (`SHAPE_STATES` in build_expected_lineups.py) and tests/test_a_row_says_what_it_carries.py holds the two to one
# answer, because a lane script that imports the builder is how this lane went red on 2026-12-16.
SHAPE_STATES = {'both': 'both', 'confirmed': 'both', 'one_side': 'one_side', 'none': 'none'}


def restate_states(doc):
    """A row's state is the shape it carries, never an opinion about a file the row does not hold.

    Owner 2026-12-16 (parent 18:49 Cairo): "state وreason_ar يتولّدوا من محتوى الصف، مش يتكتبوا جنبه." Measured on
    the 09:51Z run of 2026-12-17: the index upgrade below marked four fixtures from 2026-12-16 as `confirmed`
    because `lineups_index.json` said the source confirmed both sides, while the row in this file carried one side -
    the guard after this writer refused with "state 'confirmed' but the row carries 'one_side'", and the lane stopped
    publishing for two and a half hours. The index is a record of what the source confirmed; it is not a second side
    on a row that does not carry one.

    Returns [(match_key, was, now)] for the rows it corrected.
    """
    fixed = []
    for f in (doc or {}).get('fixtures') or []:
        if not isinstance(f, dict):
            continue
        shape = shape_of(f)
        if shape == 'partial':
            continue
        was = f.get('state')
        want = SHAPE_STATES.get(was)
        if want is None or want == shape:
            continue
        f['state'] = shape
        if shape == 'both':
            # 2026-12-18 (parent 08:54 Cairo): this cleared `reason_ar` and wrote nothing beside it, so a reader could
            # not tell "no reason" from "a reason was taken away". The value that was there is recorded first.
            f['reason_ar_cleared'] = f.get('reason_ar')
            f['reason_ar'] = None
        fixed.append((f.get('match_key'), was, shape))
    return fixed


def restate_positions(doc):
    """Every side's positions flag and count, taken from the coordinates that side carries.

    Owner 2026-12-16 (parent 20:52 Cairo): the 18:00Z run refused on two sides that said `has_field_positions: true`
    with 9 of 11 players carrying x/y. This is the last writer of `expected_lineups.json`, so the rule is applied
    here too: a writer that copies a side forward cannot leave a flag that describes a different side. The screen
    reads `field_positions_n` to choose a list of names over a pitch it cannot draw.

    Returns [(match_key, side, was, n, of)] for the sides it corrected.
    """
    def ok(p):
        return (isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool) and 0 <= p.get('x') <= 100
                and isinstance(p.get('y'), (int, float)) and not isinstance(p.get('y'), bool) and 0 <= p.get('y') <= 100)
    fixed = []
    for f in (doc or {}).get('fixtures') or []:
        for name in ('home', 'away'):
            side = f.get(name) or {}
            starters = side.get('starters') or []
            if not starters:
                continue
            n = sum(1 for p in starters if ok(p))
            spread = any((float(p.get('x')), float(p.get('y'))) != (0.0, 0.0) for p in starters if ok(p))
            want = (n == len(starters)) and spread
            if side.get('has_field_positions') != want or side.get('field_positions_n') != n:
                fixed.append((f.get('match_key'), name, side.get('has_field_positions'), n, len(starters)))
            side['has_field_positions'] = want
            side['field_positions_n'] = n
    return fixed


def recount_predicted(doc):
    """Every counter in the document is computed from the document, in the same write.

    Owner 2026-12-07 (parent): counts said `fixtures: 64` in a file that carried 101, because they were the old
    builder's numbers and the merge never recomputed them. A counter describing a file it is no longer is the same
    defect as a stamp that lies. `oldest_checked_at` is not a count and is left exactly as it stands.
    """
    restate_states(doc)      # the state describes the row, never the file the row was copied from
    restate_positions(doc)   # the flag describes this side, never the one it was copied from

    carried = {k: v for k, v in (doc.get('counts') or {}).items() if k in CARRY_COUNTERS}
    dropped = drop_short_sides(doc)
    if dropped:
        print('::warning::expected_lineups: %d short side(s) dropped from the merged document: %s'
              % (len(dropped), ', '.join('%s %s %d' % d for d in dropped)))
    fixtures = doc.get('fixtures') or []
    sides = [s for f in fixtures for s in (f.get('home'), f.get('away')) if isinstance(s, dict)]
    starters = [p for s in sides for p in (s.get('starters') or [])]
    benches = [len(s.get('bench') or []) for s in sides]
    by_state = {}
    for f in fixtures:
        state = f.get('state') or 'unknown'
        by_state[state] = by_state.get(state, 0) + 1
    unmapped = doc.get('unmapped') or []
    counts = {
        'fixtures': len(fixtures),
        'mapped_to_source': len(fixtures) - by_state.get('not_read', 0),
        # Owner 2026-12-16 (parent 18:49 Cairo): a counter that counts a free-text word lies the moment the
        # vocabulary grows - `confirmed` is a row with both sides at eleven, and counting `state == 'both'` said 98
        # for 99 on the file of 16:44:45Z. These three count the sides the row carries; `by_state` keeps the tally.
        'both_sides': sum(1 for f in fixtures if shape_of(f) == 'both'),
        'one_side': sum(1 for f in fixtures if shape_of(f) == 'one_side'),
        'none': sum(1 for f in fixtures if shape_of(f) == 'none'),
        # the state vocabulary is not three words: a lane entry says `predicted`, and a counter that leaves it out
        # is a counter that does not add up to the file it describes.
        'by_state': dict(sorted(by_state.items())),
        'unmapped': len(unmapped),
        'sides_predicted': sum(1 for s in sides if s.get('status') == 'predicted'),
        'sides_confirmed': sum(1 for s in sides if s.get('status') == 'confirmed'),
        # 2026-12-15 (parent, this lane): the two numbers that say a side was short. They are computed from the file
        # this write leaves behind, so a merge can never hide a short side by rewriting the counters.
        'partial_sheets': sum(len(f.get('partial_sides') or {}) for f in fixtures),
        'by_xi_state': dict(sorted({v: sum(1 for f in fixtures for w in (f.get('xi_state') or {}).values() if w == v)
                                    for v in {w for f in fixtures for w in (f.get('xi_state') or {}).values()}}.items())),
        'counted_from': 'the fixtures in this file, at this write',
    }
    for k, v in carried.items():
        counts.setdefault(k, v)
    # 2026-12-11: this function rewrote `counts` from the file and dropped the two counters the builder computes -
    # `none_waiting` and `competitions` - so they were written every cycle and never reached the published file. A
    # counter computed and then overwritten is a number that never arrives, the same family as a stamp that lies.
    # They are recomputed here from the file as this write leaves it, with the builder's own functions, so the
    # numbers describe the document that carries them.
    none_rows = [f for f in fixtures if (f.get('state') or '') == 'none']
    counts['none_waiting'] = {'waiting': sum(1 for f in none_rows if f.get('waiting') is True),
                              'not_waiting': sum(1 for f in none_rows if f.get('waiting') is False)}
    counts['competitions'] = bel.competition_counts(fixtures, unmapped)
    reasons = {}
    for u in unmapped:
        r = (u or {}).get('reason') or (u or {}).get('reason_ar') or 'unknown'
        reasons[r] = reasons.get(r, 0) + 1
    if reasons:
        counts['unmapped_by_reason'] = dict(sorted(reasons.items()))
    resolved = {}
    for f in fixtures:
        r = f.get('resolved_by')
        if r:
            resolved[r] = resolved.get(r, 0) + 1
    if resolved:
        counts['resolved_by'] = dict(sorted(resolved.items()))
    doc['counts'] = counts
    doc['fill'] = {
        'starter_slots': len(starters),
        'photo': sum(1 for p in starters if p.get('photo')),
        'name_ar': sum(1 for p in starters if p.get('name_ar')),
        'position': sum(1 for p in starters if p.get('position')),
        'shirt_number': sum(1 for p in starters if p.get('shirt_number') is not None),
        'bench_sides': sum(1 for n in benches if n),
        'bench_min': min(benches) if benches else 0,
        'bench_max': max(benches) if benches else 0,
    }
    return doc


def local_path(root, rel):
    """The index's `file` is `lineups/<name>`, and the export uses the same form: joining the two must not nest."""
    rel = str(rel or '').lstrip('/')
    if rel.startswith('lineups/'):
        rel = rel[len('lineups/'):]
    return os.path.join(root, rel)


def sheets_by_key(lineups_dir):
    """match_key -> the path the tree already carries for it. The name is not the identity; the key inside is.

    Owner 2026-12-08 (parent): the lane names its file from its own fixture key (`|HHMM|`) while the document it
    carries is keyed `|HH:MM|`, so one read landed under two names and the second copy was reachable only through
    the index's `file`. A name resolved by what the fixture is cannot drift that way.
    """
    out = {}
    if not lineups_dir or not os.path.isdir(lineups_dir):
        return out
    for fn in sorted(os.listdir(lineups_dir)):
        if not fn.endswith('.json'):
            continue
        try:
            doc = load(os.path.join(lineups_dir, fn))
        except (OSError, ValueError):
            continue
        key = doc.get('match_key') if isinstance(doc, dict) else None
        if key and key not in out:
            out[key] = 'lineups/' + fn
    return out


def slug(key):
    """The same rule build_match_details.py names its files with, so one key has one name under lineups/."""
    return re.sub(r'[^A-Za-z0-9]+', '_', str(key or '')).strip('_')


def name_for(key, wanted, by_key, current=None, lineups_dir=None):
    """Where this lane's sheet for `key` belongs, so a fixture never ends up with two names on disk.

    Owner 2026-12-08 (parent): the row keeps the file it already points at while that file is there - a pointer is
    never moved off a real sheet. Otherwise the name the tree already carries for this fixture wins, which is what
    stops a second copy appearing beside it. A fixture nothing has named yet keeps the lane's own name: renaming
    files that are already there would orphan them in the other direction.
    """
    cur = (current or {}).get('file')
    if cur and lineups_dir and os.path.exists(local_path(lineups_dir, cur)):
        return cur
    if by_key.get(key):
        return by_key[key]
    return wanted or ('lineups/%s.json' % slug(key) if key else None)


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def ts(value):
    """An ISO instant from either lane, or None. Never raises: a stamp that cannot be read is not a stamp."""
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None


def newer(incoming, current):
    """Is the incoming entry's own read newer than what the target already holds?

    An incoming entry with no read time never wins: it cannot say it is newer, and assuming it is would be the
    carried-forward stamp this merge exists to stop.
    """
    a, b = ts(incoming), ts(current)
    if a is None:
        return False
    if b is None:
        return True
    return a >= b


def withdrawal(e, cur):
    """The sheet this row withdraws from the index, as (source, why), or None.

    Owner 2026-12-09 (parent): "a carried sheet must not stay attached as if it were read". This merge only ever
    added and replaced, so a sheet the lane stopped carrying stayed on the screen for ever: two Egyptian fixtures
    were served as a SofaScore predicted XI read at 00:07Z while the source answered empty at 04:59 and again live
    at 07:27. Two words withdraw a sheet, and both are about a source this lane can speak for:
      read_no_sheet    the lane read that source for this fixture in this cycle and it carries no XI for that side;
      carried_expired  the lane is retiring a sheet it published itself, because the copy it was carrying is older
                       than the window in which a sheet can still be current.
    A cycle that did not read the source is neither, which is the whole reason `sources_read` travels on every row:
    before it, "the source has no sheet" and "nobody looked" were the same absent row, so a rule written to protect a
    sheet from a source nobody read also protected a sheet the source had stopped carrying.
    """
    if not cur:
        return None
    if cur.get('lineup_type') not in ('predicted', 'standard'):
        # there is no sheet here to withdraw: an entry that already says `none` is the same word this row would say
        return None
    if e.get('lineup_type') in ('predicted', 'standard'):
        # the row carries a sheet of its own: replacing the entry is what happens, not withdrawing it
        return None
    read = {str(x) for x in (e.get('sources_read') or [])}
    no_sheet = {str(x) for x in (e.get('sources_no_sheet') or [])}
    retired = {}
    for r in (e.get('sheets_retired') or []):
        if isinstance(r, dict) and r.get('source'):
            retired[str(r['source'])] = str(r.get('why') or 'carried_expired')
    sides = e.get('sides') or {}
    for side in ('home', 'away'):
        src = str((cur.get('source_by_side') or {}).get(side) or cur.get('source') or '')
        if src not in LANE_SOURCES:
            # a sheet this lane does not own: only the source that produced it may withdraw it
            continue
        if src in retired:
            return (src, retired[src])
        if src in no_sheet and src in read and not ((sides.get(side) or {}).get('starters')):
            return (src, 'read_no_sheet')
    return None


def index_entry(e, files_dir, lineups_dir=None):
    """The entry in the index's shape: the per-match file carries the sides, the index carries where it is."""
    out = {k: e.get(k) for k in INDEX_FIELDS if e.get(k) is not None}
    sides = e.get('sides') or {}
    for side in ('home', 'away'):
        tid = (sides.get(side) or {}).get('team_id')
        if tid is not None:
            out[side + '_team_id'] = tid
    # the published file is the one the index should measure: the repo's lineups/ first, because a document written
    # from the export lands there and nowhere else, then the export root. "set bytes from
    # what was written" - a size taken from a file that was never published describes nothing.
    cands = []
    if e.get('file'):
        if lineups_dir:
            cands.append(local_path(lineups_dir, e['file']))
        cands.append(local_path(files_dir, e['file']))
    for path in cands:
        if os.path.exists(path):
            out['bytes'] = os.path.getsize(path)
            break
    return out


def fixture_entry(e, state='predicted'):
    """The same read in expected_lineups.json's shape, which is what the day shard reads.

    Owner 2026-12-07 (parent): `standard` is a sheet the source published and confirmed, so it lands as `confirmed`
    and never as `none`. `none` says "no XI published", and saying it about a match with a confirmed sheet is a false
    statement on a served file, whoever draws it.
    """
    sides = e.get('sides') or {}
    out = {'match_key': e['match_key'], 'kickoff_utc': e.get('kickoff_utc'),
           'competition_ar': e.get('competition_ar'),
           'home_name_ar': e.get('home_name_ar'), 'away_name_ar': e.get('away_name_ar'),
           'state': state, 'checked_at': e.get('checked_at'),
           'source': e.get('source'), 'source_by_side': e.get('source_by_side'),
           'status_by_side': e.get('status_by_side'), 'name_script': e.get('name_script'),
           'read_mode': e.get('read_mode'), 'read_age_s': e.get('read_age_s'),
           'rows': e.get('rows'),
           # a `none` row has to say why it is empty, or the screen shows an empty box instead of a reason
           'reason_ar': e.get('reason_ar')}
    for side in ('home', 'away'):
        block = sides.get(side)
        if not block:
            continue
        if block.get('starters'):
            # the card draws from x/y alone, so a side that published a formation and
            # eleven names but no positions is placed on the pitch here instead of being served as a column.
            formation_pitch.place(block)
        out[side] = block
    # 2026-12-10: this function replaces the builder's row with the export's, sides and all - and the export carries
    # the `rows` of the cycle that wrote it. Measured on the served file of 2026-12-10T05:01Z: 2 sides of
    # `2026-12-09|19:00|ys:8370|ys:8315` came back every cycle as {position, label_ar, count, from, to}, which is not
    # a shape LineupsSection can draw; the builder had corrected those sides and this merge put the old shape back.
    # `rows` is not carried from the export: the two functions that print it for the builder print it here, so a row
    # in this file has one shape whoever wrote it, and a side whose pitch cannot be read gets null rather than a
    # partition nothing can re-derive.
    bel.attach_lines([out])
    bel.attach_rows([out])
    return out


def sheet_paths(entry, lineups_dir, files_dir):
    """Where this entry's per-match file could be: the repo's lineups/ first, then the export root."""
    rel = entry.get('file') or ''
    return [local_path(lineups_dir, rel), os.path.join(files_dir, rel)]


def carries_a_sheet(entry, paths):
    """A fixture carries a sheet when its own per-match file has starters on at least one side."""
    if not entry or not entry.get('file'):
        return False
    for path in paths:
        if not os.path.exists(path):
            continue
        try:
            doc = load(path)
        except (OSError, ValueError):
            return False
        return any((doc.get(s) or {}).get('starters') for s in ('home', 'away'))
    return False


def merge(export, index, predicted, files_dir, lineups_dir, write):
    st = {'incoming': 0, 'not_lane_source': 0, 'merged_index': 0, 'kept_existing_newer': 0,
          'predicted_merged': 0, 'predicted_kept_newer': 0, 'confirmed_merged': 0, 'files_copied': 0, 'files_unchanged': 0,
          'docs_written': 0, 'docs_unchanged': 0, 'name_resolved': 0,
          'sheets_before': 0, 'sheets_after': 0, 'sheets_withdrawn': 0, 'no_sheet_entry': 0}
    withdrawn = []
    matches = index.setdefault('matches', {})
    st['sheets_before'] = sum(1 for e in matches.values()
                              if carries_a_sheet(e, sheet_paths(e, lineups_dir, files_dir)))
    by_key = sheets_by_key(lineups_dir)
    fixtures = {f.get('match_key'): i for i, f in enumerate(predicted.setdefault('fixtures', []))}
    for key, e in (export.get('matches') or {}).items():
        st['incoming'] += 1
        cur = matches.get(key)
        # a row that withdraws a sheet is decided before the lane-source gate below,
        # because that row is a no-sheet row and carries no `source` of its own. It still has to be newer than the
        # sheet it withdraws: an older verdict never takes a newer sheet off the screen.
        w = withdrawal(e, cur)
        if w is not None:
            if not newer(e.get('checked_at'), (cur or {}).get('checked_at')):
                st['kept_existing_newer'] += 1
                continue
            st['sheets_withdrawn'] += 1
            withdrawn.append({'match_key': key, 'source': w[0], 'why': w[1],
                              'sheet_checked_at': (cur or {}).get('checked_at'),
                              'entry_checked_at': e.get('checked_at'),
                              'sources_read': list(e.get('sources_read') or [])})
            matches.pop(key, None)
            i = fixtures.get(key)
            if i is not None:
                predicted['fixtures'][i] = fixture_entry(e, 'none')
            continue
        if e.get('source') not in LANE_SOURCES:
            # a row that names no lane source is either a sheet this lane did not produce, or a verdict row with no
            # sheet at all; both are counted, and neither replaces anything
            if e.get('lineup_type') in ('predicted', 'standard'):
                st['not_lane_source'] += 1
            else:
                st['no_sheet_entry'] += 1
            continue
        if cur is not None and not newer(e.get('checked_at'), cur.get('checked_at')):
            st['kept_existing_newer'] += 1
            continue
        # the path is resolved before anything is written, so the same sheet cannot
        # land under a second name and leave a file the index is the only way to find.
        wanted = e.get('file')
        dst_rel = name_for(key, wanted, by_key, cur, lineups_dir)
        if dst_rel and dst_rel != wanted:
            st['name_resolved'] += 1
        e = dict(e, file=dst_rel) if dst_rel else e
        if write and dst_rel:
            src = os.path.join(files_dir, wanted or dst_rel)
            dst = local_path(lineups_dir, dst_rel)
            if os.path.exists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if not os.path.exists(dst) or open(src, 'rb').read() != open(dst, 'rb').read():
                    shutil.copyfile(src, dst)
                    st['files_copied'] += 1
                else:
                    st['files_unchanged'] += 1
                by_key.setdefault(key, dst_rel)
        if write and e.get('file') and isinstance(e.get('lineup_doc'), dict):
            # the lane has no push rights, so the per-match document it built exists only in
            # its clone while the index already carries the path. That is a dangling pointer, and it is why three
            # confirmed sheets read predicted_not_carried. The export now carries the document itself; write it where
            # the index says it is, and measure bytes from the file that was actually written.
            doc_dst = local_path(lineups_dir, e['file'])
            os.makedirs(os.path.dirname(doc_dst), exist_ok=True)
            blob = json.dumps(e['lineup_doc'], ensure_ascii=False, indent=1) + '\n'
            if not os.path.exists(doc_dst) or open(doc_dst, encoding='utf-8').read() != blob:
                with open(doc_dst, 'w', encoding='utf-8') as f:
                    f.write(blob)
                st['docs_written'] += 1
            else:
                st['docs_unchanged'] += 1
        matches[key] = index_entry(e, files_dir, lineups_dir)
        st['merged_index'] += 1
        kind = e.get('lineup_type')
        if kind in ('predicted', 'standard'):
            # a confirmed sheet belongs in this file too, as `confirmed`. It is written
            # whether or not a row already exists - a fixture with no row at all used to stay absent for ever - it
            # replaces an older predicted row for the same key, and it is never itself replaced by a prediction,
            # because a sheet the source confirmed outranks one it guessed. Nothing is deleted: a predicted row for
            # a match that has not started stays a predicted row.
            state = 'confirmed' if kind == 'standard' else 'predicted'
            i = fixtures.get(key)
            cur = predicted['fixtures'][i] if i is not None else None
            cur_state = (cur or {}).get('state')
            if cur is not None:
                if cur_state == 'confirmed' and state != 'confirmed':
                    st['predicted_kept_newer'] += 1
                    continue
                if not newer(e.get('checked_at'), cur.get('checked_at')):
                    # a `none` row written by the 365-only builder is not a newer
                    # read of a sheet from a source that builder never opens. Without this, every gate fire rebuilds
                    # the doc from 365, stamps `none` with the run time, and then beats the lane's SofaScore sheet on
                    # checked_at - the sheet is dropped not because anyone re-read it, but because nobody read it.
                    # The sheet's own read time stays its checked_at; only a same-source read may outrank it.
                    # the rule protects a `predicted` sheet only, and a `confirmed` sheet
                    # from another source loses to a `none` from 365 by the same route. A confirmed XI is stronger
                    # evidence than a predicted one, so the shape is the same defect with a worse outcome: the screen
                    # says "no lineup" about a match whose XI is published.
                    if not (cur_state == 'none' and state in ('predicted', 'confirmed')
                            and (e.get('source') or '') not in BUILDER_SOURCES):
                        st['predicted_kept_newer'] += 1
                        continue
            entry = fixture_entry(e, state)
            if i is None:
                predicted['fixtures'].append(entry)
                fixtures[key] = len(predicted['fixtures']) - 1
            else:
                predicted['fixtures'][i] = entry
            if state == 'confirmed':
                st['confirmed_merged'] = st.get('confirmed_merged', 0) + 1
            else:
                st['predicted_merged'] += 1
    # the export carries the current window, so a fixture it does not mention kept a
    # `none` row for ever - five of them still said "no XI published" while the index held a confirmed sheet read
    # hours earlier. The index is the same lane's own record, so a row that is not confirmed there is upgraded from
    # it: same data, same owner, no second source. Nothing is deleted and a predicted row for a match that has not
    # started is left as it is unless the index proves it was confirmed.
    upgraded = 0
    for i, f in enumerate(predicted.get('fixtures') or []):
        sides_now = [f.get(s) for s in ('home', 'away') if isinstance(f.get(s), dict)]
        already = ((f or {}).get('state') == 'confirmed'
                   and all(s.get('status') == 'confirmed' for s in sides_now) and len(sides_now) == 2)
        if already:
            continue
        e = matches.get((f or {}).get('match_key')) or {}
        sides = e.get('status_by_side') or {}
        if e.get('lineup_type') != 'standard' or not e.get('checked_at'):
            continue
        if not all(sides.get(s) == 'confirmed' for s in ('home', 'away')):
            continue
        if (f or {}).get('state') != 'confirmed' and not newer(e.get('checked_at'), f.get('checked_at')):
            continue
        f['state'] = 'confirmed'
        f['checked_at'] = e['checked_at']
        f['confirmed_from'] = 'lineups_index.json'
        # the sides say what the sheet is, or the counter that counts them disagrees with the row that carries
        # them: sides_confirmed must be the number of confirmed sides actually present, not a separate opinion.
        f['status_by_side'] = {side: 'confirmed' for side in ('home', 'away')}
        for side in ('home', 'away'):
            if isinstance(f.get(side), dict):
                f[side]['status'] = 'confirmed'
        predicted['fixtures'][i] = f
        upgraded += 1
    st['confirmed_from_index'] = upgraded
    # every withdrawn sheet is named with the two stamps that decided it, so a reader can audit the removal
    # without re-running the cycle
    st['withdrawn'] = withdrawn
    st['sheets_after'] = sum(1 for e in matches.values()
                             if carries_a_sheet(e, sheet_paths(e, lineups_dir, files_dir)))
    # "Stamp what it merged: the export's own generated time and the number of entries it
    # touched, so the next reader can tell a merged run from a skipped one." A skipped run leaves this untouched, so
    # its absence is the record that no export was merged on that fire.
    index['export_merge'] = {
        'export_generated_at_utc': export.get('generated_at_utc') or export.get('generated_at'),
        'export_oldest_checked_at': export.get('oldest_checked_at'),
        'entries_in_export': st['incoming'],
        'entries_touched': st['merged_index'] + st['predicted_merged'],
    }
    return st


def recount(index):
    """The index's own counts, recomputed from its entries. A count that no longer matches the list is a lie.

    A row that is not a dict counts as an empty row rather than crashing the pass: a counts block is the last thing
    a run does, and it should not be the thing that fails the run.

    `with_fotmob_id` is a count of something this merge cannot see (the entries carry no fotmob id), so it is left as
    it was rather than guessed - a named exception. `indexed_from_center` is removed: it described a run, not the
    file, and a field that describes the file must not carry a run's total (owner 2026-12-08, parent).
    """
    matches = index.get('matches') or {}
    # 2026-12-16 (parent 15:24 Cairo): this function computed five numbers and carried the rest from the block it
    # found - the same "stored and adjusted" defect the index lane was fixed for. Every number now comes from
    # `prune_lineups_index.counts_of`, the one derivation in the tree, so the two writers of this block cannot say two
    # things about one file. A row with no `lineup_type` counts as `standard`, because that is the type the index
    # writer gives a row it creates without one.
    import prune_lineups_index as _prune
    counts = _prune.counts_of(matches)
    for _name in ('standard', 'predicted', 'not_covered'):
        counts.setdefault(_name, 0)
    counts['lineup_standard'] = counts.get('standard', 0)
    counts['kept_owned_by_365'] = sum(1 for e in matches.values() if (e or {}).get('source') in LANE_SOURCES)
    counts.pop('indexed_from_center', None)
    index['counts'] = counts
    return counts


def backfill_read_times(index, lineups_dir=LINEUPS):
    """Give every entry the time of the read that produced it, from its own fixture file.

    Owner 2026-12-07 (parent): over half the served index carried no checked_at, so the card's آخر تحديث could not say
    when the lineup was read, and 407 of the entries written here had none. The read time exists: every fixture file
    under lineups/ records read_at_utc, and the export states checked_at per fixture. An entry is filled from its own
    file, never from the build clock and never inherited from a neighbour; an entry whose file states no read time is
    left without one, so entries_without_checked_at stays honest instead of going to zero by invention.
    """
    filled = 0
    for e in (index.get('matches') or {}).values():
        if not isinstance(e, dict) or e.get('checked_at'):
            continue
        rel = e.get('file')
        if not rel:
            continue
        got = None
        for p in (os.path.join(ROOT, rel), os.path.join(lineups_dir, os.path.basename(rel))):
            try:
                got = load(p).get('read_at_utc')
            except Exception:              # noqa: BLE001 - a missing file is an entry with no read time
                got = None
            if got:
                break
        if got:
            e['checked_at'] = got
            filled += 1
    return filled


def downgrade_empty_standard(index):
    """An entry that claims a standard XI with no starters behind it is not standard: type it unavailable.

    Owner 2026-12-07 (parent): "An entry with no starters is not standard, whatever the upstream note says. Type it
    none/unavailable with the reason carried on the entry." Twenty entries were serving lineup_type standard - which
    means the source published a real XI - with file: null and no file on disk anywhere under lineups/. The upstream
    note stays on the entry, so the next reader sees why it is not standard instead of re-litigating it.
    """
    changed = 0
    for e in (index.get('matches') or {}).values():
        if not isinstance(e, dict) or e.get('lineup_type') != 'standard' or e.get('file'):
            continue
        e['lineup_type'] = 'unavailable'
        note = (e.get('note') or '').strip()
        e['note'] = ((note + '; ') if note else '') + 'typed unavailable, not standard: no starters behind the claim'
        if not e.get('state'):
            e['state'] = 'unavailable'
        changed += 1
    return changed


def restamp(index):
    """The document says how old its oldest entry is, instead of implying it is as fresh as its own write."""
    times = [ts(e.get('checked_at')) for e in (index.get('matches') or {}).values()]
    known = sorted(t for t in times if t)
    index['entries_with_checked_at'] = len(known)
    index['entries_without_checked_at'] = len(times) - len(known)
    index['oldest_checked_at'] = known[0].strftime('%Y-%m-%dT%H:%M:%SZ') if known else None
    index['newest_checked_at'] = known[-1].strftime('%Y-%m-%dT%H:%M:%SZ') if known else None
    return index['oldest_checked_at']


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', required=True)
    ap.add_argument('--files-dir', default=None, help='directory holding lineups/ for the export')
    ap.add_argument('--index', default=INDEX)
    ap.add_argument('--predicted', default=PREDICTED)
    ap.add_argument('--lineups', default=LINEUPS)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    export = load(a.export)
    files_dir = a.files_dir or os.path.dirname(os.path.abspath(a.export))
    index, predicted = load(a.index), load(a.predicted)
    st = merge(export, index, predicted, files_dir, a.lineups, a.write)
    st['read_times_filled'] = backfill_read_times(index, a.lineups)
    st['standard_without_xi_downgraded'] = downgrade_empty_standard(index)
    oldest = restamp(index)
    st['counts'] = recount(index)
    st['oldest_checked_at'] = oldest
    st['entries_without_checked_at'] = index['entries_without_checked_at']
    st['index_entries'] = len(index.get('matches') or {})
    if a.write:
        recount_predicted(predicted)
        feed_stamp.save_feed(a.index, index)
        feed_stamp.save_feed(a.predicted, predicted)
    print(json.dumps(st, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())

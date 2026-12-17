#!/usr/bin/env python3
"""Build a predicted XI for every fixture in the feed, from our own confirmed lineups.

Owner request 2026-12-13: a predicted XI on every match, including fixtures days away. No source
publishes a predicted XI for every competition we carry, so the prediction is computed here from what
this repo already holds: the announced XIs in `lineups/` (lineup_type `standard`), indexed by
`lineups_index.json`.

Method, and every number it prints comes from the files read in this run:
  * a team's history is every confirmed XI it has, taken strictly BEFORE the fixture's kickoff, so a
    prediction never reads the fixture it is predicting or anything after it;
  * the last 5 of those are used (--limit);
  * a player scores one point per start in those 5. Ties break on the more recent start, then on the
    player key, so two runs on the same data agree;
  * the eleven is filled to a formation's shape by position group (--shape-locked, the default). The
    formation is the most common one in the same 5, a tie going to the more recent - but only among the
    formations this team's pool can actually field: if the most common one needs a slot the pool cannot
    fill, the next most common is taken. When no formation the team has played can be fielded, the
    shape closest to the most common one is used and the row says so (`formation_source`). A label is
    printed only for the shape the eleven actually has, so a screen can never show 4-2-3-1 over a
    drawing of 4-3-3. `formation_history` keeps the most common formation either way;
  * `shape_filled` marks a side whose eleven contains a player who is not in the eleven most frequent
    players, i.e. a player picked for his position rather than for his starts;
  * a team with fewer than 2 confirmed XIs before kickoff gets no prediction and a written reason
    (`reason`, `reason_ar`), never an empty XI and never a guess.

Two field problems in the shards are handled here rather than guessed at:
  * `position` is null on many starters, but `position_id` and the pitch coordinates are not, so a
    position group comes from `position` when it is there, else from the group the same
    `position_id` carries in the shards that do state one (counted in this run), else from the depth
    band of x. The table it learned is printed by --print-position-map.
  * `player_id` is 0 on shards whose source published no ids, so a player is keyed by id when the id
    is a real one and by name when it is not: two different players are never merged into one.

What a predicted side is NOT: it is not a team sheet. Every predicted side carries
`predicted_from_history: true`, `confirmed: false`, `status: "predicted"` and `status_label_ar`
"متوقعة", so no reader can render it as confirmed. It also carries the match keys it was built from
(`lineups_used`) and how many confirmed XIs that team had before kickoff (`lineups_available`).

Output: `predicted_lineups_history.json` (schema predicted-lineups-history/1), one row per fixture in
`match_center.json`, `home`/`away` each either a prediction or a stated reason. Shapes inside a side
follow `expected_lineups.json`'s predicted side (team_name_ar, status, status_label_ar, formation,
starters with name_ar/position/shirt_number/photo/x/y), so the merge into the file the app reads is
mechanical.

A quiet cycle writes the same bytes: `generated_at` is kept from the published file when the document
body is unchanged (`feed_stamp.body()`, the repo's one definition of "the same file"), so a run that
found nothing new commits nothing.

Read-only: reads the tree, writes only its own output file. Nothing here pushes or stamps.
Usage: build_predicted_lineups_history.py [--repo-dir DIR] [--out PATH] [--limit N] [--min-lineups N]
       [--no-shape-locked] [--print-position-map]
"""
import argparse
import collections
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402
import pitch_coords  # noqa: E402

SCHEMA = 'predicted-lineups-history/1'
POSITION_GROUP = {
    'GK': 'GK',
    'RB': 'DF', 'CB': 'DF', 'LB': 'DF', 'RWB': 'DF', 'LWB': 'DF', 'DF': 'DF', 'SW': 'DF',
    'CDM': 'MF', 'CM': 'MF', 'CAM': 'MF', 'RM': 'MF', 'LM': 'MF', 'MF': 'MF', 'DM': 'MF', 'AM': 'MF',
    'ST': 'FW', 'LW': 'FW', 'RW': 'FW', 'FW': 'FW', 'CF': 'FW',
}
POSITION_AR = {'GK': 'حارس مرمى', 'DF': 'الدفاع', 'MF': 'الوسط', 'FW': 'الهجوم'}
LINE_OF = {'GK': 0, 'DF': 1, 'MF': 2, 'FW': 3}
REASON_AR = {
    'no_confirmed_lineups': 'لا يوجد أي تشكيل مؤكد لهذا الفريق قبل هذه المباراة',
    'one_confirmed_lineup': 'تشكيل مؤكد واحد فقط قبل هذه المباراة، والحد الأدنى اثنان',
    'no_team_id': 'لا يوجد معرّف فريق لهذه المباراة في المركز',
    'fewer_than_11_distinct_starters': 'عدد اللاعبين المختلفين في التشكيلات المتاحة أقل من 11',
}
# the shapes a ten-outfield eleven can take, nearest-to-history first (see nearest_shapes). The ranges are
# wide on purpose: a pool of eleven that carries six defenders can only field a six-at-the-back shape, and a
# label that describes the eleven beats a blank row - the row says `formation_source` is the nearest fillable
# shape, so a reader can tell a formation the team played from one this pool forced.
LEGAL_SHAPES = [{'GK': 1, 'DF': d, 'MF': m, 'FW': f}
                for d in range(3, 8) for m in range(1, 7) for f in range(0, 4) if d + m + f == 10]


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def key_when(match_key):
    """'date|HH:MM|ys:H|ys:A' -> ('dateTHH:MM', 'kickoff'). A key with a date but no time gives
    ('dateT00:00', 'date_only'), so the fixture's own day never counts as history before it."""
    parts = str(match_key or '').split('|')
    if len(parts) != 4 or not parts[0]:
        return None, 'no_key_date'
    try:
        datetime.date.fromisoformat(parts[0])
    except ValueError:
        return None, 'no_key_date'
    if parts[1] in ('NA', '', 'None'):
        return parts[0] + 'T00:00', 'date_only'
    return parts[0] + 'T' + parts[1], 'kickoff'


def utc_when(kickoff_utc):
    s = str(kickoff_utc or '')
    if len(s) >= 16 and s[4] == '-' and s[10] in 'T ':
        return s[:16].replace(' ', 'T')
    return None


def group_from_position(raw):
    first = str(raw or '').split(',')[0].strip().upper()
    return POSITION_GROUP.get(first)


def group_from_depth(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if x <= 0.20:
        return 'GK'
    if x <= 0.42:
        return 'DF'
    if x <= 0.70:
        return 'MF'
    return 'FW'


def player_key(starter):
    pid = starter.get('player_id')
    if isinstance(pid, int) and pid > 0:
        return 'id:%d' % pid
    for field in ('name_latin', 'name_ar', 'slug'):
        v = starter.get(field)
        if v:
            return 'name:%s' % v
    return None


def load_arabic_names(repo_dir):
    """Latin name -> Arabic, from the published map. An exact key only: a name that is not in the map
    stays null, because a generated spelling is worse than a blank on an Arabic screen."""
    path = os.path.join(repo_dir, 'player_names_ar.json')
    if not os.path.exists(path):
        return {}
    names = (load(path).get('names') or {})
    return {k: v.get('ar') for k, v in names.items() if isinstance(v, dict) and v.get('ar')}


MANIFEST = os.path.join('data', 'lineups_files_manifest.json')


def refresh_manifest(repo_dir):
    """Keep a small record of every shard on disk, re-reading only the files that changed.

    Owner 2026-12-13 (parent 11:20): the pool must be fed from `lineups/` itself, not from `lineups_index.json`,
    which is centre-scoped - a sheet for a fixture the centre has dropped was never in the history even though it
    was on disk. Reading 734 shards every cycle to find that out is the cost this avoids: the manifest keeps each
    file's facts and is re-read only for a file whose size or mtime moved.
    """
    path = os.path.join(repo_dir, MANIFEST)
    previous = {}
    if os.path.exists(path):
        try:
            for row in (load(path).get('files') or []):
                if row.get('file'):
                    previous[row['file']] = row
        except (OSError, ValueError):
            previous = {}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = []
    reread = kept = 0
    d = os.path.join(repo_dir, 'lineups')
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not fn.endswith('.json'):
            continue
        rel = 'lineups/' + fn
        full = os.path.join(repo_dir, rel)
        try:
            st = os.stat(full)
        except OSError:
            continue
        old = previous.get(rel)
        if old and old.get('size') == st.st_size and old.get('mtime') == int(st.st_mtime):
            out.append(old)
            kept += 1
            continue
        try:
            doc = load(full)
        except (OSError, ValueError):
            continue
        row = {'file': rel, 'size': st.st_size, 'mtime': int(st.st_mtime),
               'match_key': doc.get('match_key'),
               'lineup_type': doc.get('lineup_type'),
               'lineup_source': doc.get('lineup_source'),
               'read_at_utc': doc.get('read_at_utc'),
               'superseded_by': doc.get('superseded_by'),
               'withdrawn': bool(doc.get('withdrawn')),
               'home_team_id': (doc.get('home') or {}).get('team_id'),
               'away_team_id': (doc.get('away') or {}).get('team_id'),
               'home_starters': len((doc.get('home') or {}).get('starters') or []),
               'away_starters': len((doc.get('away') or {}).get('starters') or [])}
        out.append(row)
        reread += 1
    return {'schema': 'lineups-files-manifest/1',
            'note': ('One row per file under lineups/, so the history reader does not parse the tree every cycle. '
                     'A row is the file at the size and mtime recorded here; a file whose size or mtime moved is '
                     'read again on the next run.'),
            'counts': {'files': len(out), 'reread': reread, 'reused': kept},
            'files': out}, path


def history_files(repo_dir):
    """(rows, where) for the shards the history is built from: the manifest when it is there, else the directory.

    A manifest that is missing is not an error - the directory listing is the same set, just slower to read - and
    the row it writes for a file is the same shape either way.
    """
    path = os.path.join(repo_dir, MANIFEST)
    if os.path.exists(path):
        try:
            rows = load(path).get('files') or []
            if rows:
                return rows, 'data/lineups_files_manifest.json'
        except (OSError, ValueError):
            pass
    rows = []
    d = os.path.join(repo_dir, 'lineups')
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if fn.endswith('.json'):
            rows.append({'file': 'lineups/' + fn})
    return rows, 'lineups/ directory listing'


def collect_history(repo_dir, from_index=False, keep_teams=None):
    """Every confirmed (announced) XI, per team id, from the shards on disk.

    `from_index=True` reads only the shards lineups_index.json names, which is the old behaviour and is kept for the
    comparison: the index is centre-scoped, so a sheet for a fixture the centre has dropped is a sheet the pool
    never saw. The default is the tree itself.
    """
    if from_index:
        index = load(os.path.join(repo_dir, 'lineups_index.json'))
        entries = index.get('matches') or {}
        rows = [{'file': (row or {}).get('file'), 'lineup_type': (row or {}).get('lineup_type')}
                for row in entries.values()]
        where = 'lineups_index.json'
    else:
        rows, where = history_files(repo_dir)
    hist = collections.defaultdict(list)
    skipped = collections.Counter()
    id_votes = collections.defaultdict(collections.Counter)
    seen = {}
    for row in rows:
        rel = row.get('file')
        if not rel:
            skipped['standard_without_file'] += 1
            continue
        if row.get('superseded_by') or row.get('withdrawn'):
            skipped['superseded_or_withdrawn'] += 1
            continue
        if row.get('lineup_type') and row.get('lineup_type') != 'standard':
            continue
        path = os.path.join(repo_dir, rel)
        if not os.path.exists(path):
            skipped['file_missing'] += 1
            continue
        shard = load(path)
        if shard.get('lineup_type') != 'standard':
            skipped['shard_not_standard'] += 1
            continue
        # the manifest row says this too, but a run that fell back to the directory listing has only the file name,
        # and a superseded shard is the record of a replacement - never history.
        if shard.get('superseded_by') or shard.get('withdrawn'):
            skipped['superseded_or_withdrawn'] += 1
            continue
        key = shard.get('match_key')
        prev = seen.get(key)
        if prev is not None and str(prev.get('read_at_utc') or '') >= str(shard.get('read_at_utc') or ''):
            continue  # two live files for one fixture: the newer read is the sheet
        when, basis = key_when(key)
        if when is None:
            skipped['shard_without_date'] += 1
            continue
        seen[key] = shard
        for side in ('home', 'away'):
            block = shard.get(side) or {}
            tid = block.get('team_id')
            starters = block.get('starters') or []
            if not tid or not starters:
                skipped['empty_side_' + side] += 1
                continue
            # Owner 2026-12-13: a shard's `team_id` is only our team id when the shard was written from the centre.
            # A sheet from a lane that used another id space carries an id that can be a DIFFERENT club's here, so a
            # history entry whose id the centre does not hold is not this team's history - measured on the whole
            # tree: 758 sides in the pool, 574 of them could not field a legal shape because their pool had been
            # filled with another club's players.
            if keep_teams is not None and tid not in keep_teams:
                skipped['team_id_not_in_the_centre'] += 1
                continue
            for st in starters:
                g = group_from_position(st.get('position'))
                if g and st.get('position_id') is not None:
                    id_votes[st['position_id']][g] += 1
            hist[tid].append({
                'match_key': key,
                'when': when,
                'when_basis': basis,
                'file': rel,
                # the shard's own source, so the side built out of these rows is converted by its contract
                'lineup_source': shard.get('lineup_source'),
                'formation': block.get('formation'),
                'team_name': block.get('team_name_latin'),
                'starters': starters,
            })
    for tid in hist:
        hist[tid].sort(key=lambda r: (r['when'], r['match_key']))
    pos_map = {pid: votes.most_common(1)[0][0] for pid, votes in id_votes.items()}
    return where, hist, skipped, pos_map


# the writers whose coordinate contract is written down in `pitch_coords.py`'s own docstring. A source outside this
# list has no proven scale, and its players keep their names and no place.
PROVEN_SOURCES = ('365scores', 'enetpulse', 'optaSdapi')


def field_xy(starter, source=None):
    """(x, y) in the card's contract, from the one written contract this repo has: `pitch_coords.normalise`.

    Owner 2026-12-16 (parent 22:44 Cairo): "source_unknown ما يدلش على مقياس، حتى لو العينة كلها كسور؛ خليه بلا موضع
    لو مفيش علامة أو إصدار من الكاتب يثبت المقياس." So nothing here is inferred from the numbers in a side.
    `scripts/pitch_coords.py` is the writer's own declaration of the contract - x is the width, y is the depth from
    the side's own goal line, both on 0..100 - and it is the same function `write_confirmed_lineups.py` converts every
    shard with. Its docstring names the three writers it covers; a source outside that list keeps no position, and a
    pair it cannot place comes back (None, None): the player keeps his name and no place.
    """
    if str(source or '') not in PROVEN_SOURCES:
        return None, None
    return pitch_coords.normalise(starter.get('x'), starter.get('y'))


def formation_counts(used):
    """The formations in the window, most common first, a tie going to the more recent one."""
    counts = collections.Counter(r['formation'] for r in used if r.get('formation'))
    recency = {}
    for i, rec in enumerate(used):
        if rec.get('formation'):
            recency[rec['formation']] = i
    order = sorted(counts, key=lambda f: (-counts[f], -recency.get(f, -1), f))
    return order, dict(counts), recency


def shape_of(formation):
    """'4-2-3-1' -> {'GK': 1, 'DF': 4, 'MF': 5, 'FW': 1}. None when the string is not a ten-outfield shape."""
    parts = [int(x) for x in str(formation or '').split('-') if x.isdigit()]
    if not parts or sum(parts) != 10:
        return None
    return {'GK': 1, 'DF': parts[0], 'MF': sum(parts[1:-1]), 'FW': parts[-1]}


def shape_name(shape):
    return '%d-%d-%d' % (shape['DF'], shape['MF'], shape['FW'])


def fill_shape(players, shape):
    """The eleven for this shape, or None when the pool cannot field it. Order inside a group is by rank."""
    taken = set()
    xi = []
    for group in ('GK', 'DF', 'MF', 'FW'):
        pool = [p for p in players if p['position'] == group and p['player_key'] not in taken]
        if len(pool) < shape[group]:
            return None
        got = pool[:shape[group]]
        xi.extend(got)
        taken.update(p['player_key'] for p in got)
    return xi


def nearest_shapes(target):
    """Every legal shape, closest to `target` first: the fewest slots moved, then the shape that keeps
    the most defenders, then the most midfielders, so the order is total and two runs agree."""
    base = target or {'DF': 4, 'MF': 4, 'FW': 2}

    def distance(s):
        return abs(s['DF'] - base['DF']) + abs(s['MF'] - base['MF']) + abs(s['FW'] - base['FW'])
    return sorted(LEGAL_SHAPES, key=lambda s: (distance(s), -s['DF'], -s['MF'], shape_name(s)))


def build_side(team_id, team_name_ar, before, hist, pos_map, limit, min_lineups, shape_locked,
               arabic_names):
    records = hist.get(team_id) or []
    available = [r for r in records if before is None or r['when'] < before]
    used = available[-limit:]
    side = {
        'team_id': team_id,
        'team_name_ar': team_name_ar,
        'predicted_from_history': False,
        'lineups_available': len(available),
        'lineups_used': [{'match_key': r['match_key'], 'kickoff_local': r['when'], 'lineup_file': r['file']}
                         for r in used],
    }
    if len(available) < min_lineups:
        side['reason'] = 'no_confirmed_lineups' if not available else 'one_confirmed_lineup'
        side['reason_ar'] = REASON_AR[side['reason']]
        return side, 'none'

    starts = collections.Counter()
    meta = {}
    recency = {}
    xy = collections.defaultdict(list)
    group_votes = collections.defaultdict(collections.Counter)
    for i, rec in enumerate(used):
        for st in rec['starters']:
            key = player_key(st)
            if key is None:
                continue
            starts[key] += 1
            recency[key] = max(recency.get(key, -1), i)
            meta[key] = st
            g = (group_from_position(st.get('position'))
                 or pos_map.get(st.get('position_id'))
                 or group_from_depth(st.get('x')))
            if g:
                group_votes[key][g] += 1
            fx, fy = field_xy(st, rec.get('lineup_source'))
            if fx is not None:
                xy[key].append((fx, fy))

    players = []
    for key, n in starts.items():
        st = meta[key]
        group = group_votes[key].most_common(1)[0][0] if group_votes[key] else None
        px = py = None
        if xy.get(key):
            px = round(sum(v[0] for v in xy[key]) / len(xy[key]), 1)
            py = round(sum(v[1] for v in xy[key]) / len(xy[key]), 1)
        players.append({
            'player_key': key,
            'player_id': st.get('player_id') if isinstance(st.get('player_id'), int) and st.get('player_id') else None,
            'name_latin': st.get('name_latin'),
            'name_ar': st.get('name_ar') or arabic_names.get(st.get('name_latin') or ''),
            'name_ar_source': st.get('name_ar_source') or ('player_names_ar.json'
                                                           if arabic_names.get(st.get('name_latin') or '') else 'missing'),
            'position': group,
            'position_ar': POSITION_AR.get(group),
            'position_raw': st.get('position'),
            'position_source': ('shard_position' if group_from_position(st.get('position'))
                                else ('position_id_table' if pos_map.get(st.get('position_id'))
                                      else 'depth_band_of_x')),
            'shirt_number': st.get('shirt_number'),
            'photo': st.get('photo'),
            'photo_missing': st.get('photo_missing'),
            'photo_fallback': st.get('photo_fallback'),
            'starts': n,
            'of': len(used),
            'x': px,
            'y': py,
            'line': LINE_OF.get(group),
        })
    rank = lambda p: (-p['starts'], -recency[p['player_key']], p['player_key'])
    players.sort(key=rank)
    top_eleven = {p['player_key'] for p in players[:11]}

    order, seen, form_recency = formation_counts(used)
    formation_history = order[0] if order else None
    xi = None
    formation = None
    formation_source = 'none'
    shortfall = None
    if shape_locked:
        # the most common formation the pool can actually field; then the nearest shape to the most
        # common one, so a side is labelled whenever any legal shape can be fielded at all
        for f in order:
            shape = shape_of(f)
            if not shape:
                continue
            got = fill_shape(players, shape)
            if got:
                xi, formation, formation_source = got, f, 'history'
                break
        if xi is None:
            # no formation the team has played can be fielded: take the legal shape whose eleven carries the most
            # starts, because the point of the eleven is the players, not the shape. Closest to the most common
            # formation breaks a tie, then the shape with more defenders, so the order is total and two runs agree.
            target = shape_of(formation_history)
            best = None
            for shape in LEGAL_SHAPES:
                got = fill_shape(players, shape)
                if not got:
                    continue
                key = (-sum(p['starts'] for p in got),
                       (abs(shape['DF'] - target['DF']) + abs(shape['MF'] - target['MF'])
                        + abs(shape['FW'] - target['FW'])) if target else 0,
                       -shape['DF'], shape_name(shape))
                if best is None or key < best[0]:
                    best = (key, got, shape)
            if best is not None:
                xi, shape = best[1], best[2]
                formation, formation_source = shape_name(shape), 'nearest_fillable_shape'
        if xi is None:
            shape = shape_of(formation_history) or {'GK': 1, 'DF': 4, 'MF': 4, 'FW': 2}
            got = collections.Counter(p['position'] for p in players)
            shortfall = {g: shape[g] - got.get(g, 0) for g in ('GK', 'DF', 'MF', 'FW') if got.get(g, 0) < shape[g]}
    if xi is None:
        keepers = [p for p in players if p['position'] == 'GK']
        if keepers:
            xi = [keepers[0]] + [p for p in players if p is not keepers[0]][:10]
        else:
            xi = players[:11]
        if shortfall is None and formation_history:
            shape = shape_of(formation_history) or {'GK': 1, 'DF': 4, 'MF': 4, 'FW': 2}
            got = collections.Counter(p['position'] for p in xi)
            shortfall = {g: shape[g] - got.get(g, 0) for g in ('GK', 'DF', 'MF', 'FW') if got.get(g, 0) < shape[g]}
    if len(xi) < 11:
        side['reason'] = 'fewer_than_11_distinct_starters'
        side['reason_ar'] = REASON_AR[side['reason']]
        side['distinct_starters'] = len(xi)
        return side, 'none'
    xi.sort(key=rank)
    xi_shape = collections.Counter(p['position'] for p in xi)
    filled = {'GK': xi_shape.get('GK', 0), 'DF': xi_shape.get('DF', 0),
              'MF': xi_shape.get('MF', 0), 'FW': xi_shape.get('FW', 0)}
    matches = formation is not None and shape_of(formation) == filled
    side.update({
        'predicted_from_history': True,
        'confirmed': False,
        'status': 'predicted',
        'status_label_ar': 'متوقعة',
        'status_source_ar': 'ليس مؤكد',
        'source': 'own_history',
        'source_url': None,
        # formation is what the eleven is; formation_history is the most common one the team played
        'formation': formation if matches else None,
        'formation_history': formation_history,
        'formation_source': formation_source if matches else 'none',
        'formation_from_xi': shape_name(filled),
        'formation_matches_xi': matches,
        'formations_seen': seen,
        'shape_locked': bool(shape_locked),
        'shape_filled': any(p['player_key'] not in top_eleven for p in xi),
        'shape_shortfall': None if matches else (shortfall or None),
        'lineups_used_count': len(used),
        'players_in_pool': len(players),
        # Owner 2026-12-16 (parent 19:04 Cairo): "ده مش صف ناقص، ده حقل بيعلن إن فيه إحداثيات ومفيش." Measured on the
        # published file of 16:44:45Z: 25 sides carried `has_field_positions: true` with `x`/`y` null on every one of
        # their eleven - five fixtures had both sides that way, and the match screen draws a side without coordinates
        # as nothing at all, so those pitches came out empty. The flag is counted from the players now, here, where
        # the coordinates are in hand; a side whose eleven came out of the history has none.
        'field_positions_n': field_positions(xi)[0],
        'has_field_positions': field_positions(xi)[1],
        'single_source': True,
        'sources_seen': ['own_history'],
        'starters': xi,
    })
    return side, 'predicted'


def field_positions(xi):
    """(how many players carry x and y, whether that is all of them). The flag is this number, never a literal.

    Owner 2026-12-16 (parent 19:04 Cairo): 25 sides on the published file of 16:44:45Z said `has_field_positions:
    true` with `x`/`y` null on every starter, and the match screen draws a side without coordinates as nothing - so
    five fixtures with both sides at eleven came out as an empty pitch. A side that came out of the history has no
    coordinates at all; saying it does is the defect this function exists to prevent.
    """
    def ok(p):
        # a place on the app's pitch: a number, inside 0-100. A coordinate outside it is not a place, and a value
        # this builder cannot prove the scale of is not converted (owner 2026-12-16 22:41).
        return (isinstance(p.get('x'), (int, float)) and not isinstance(p.get('x'), bool) and 0 <= p.get('x') <= 100
                and isinstance(p.get('y'), (int, float)) and not isinstance(p.get('y'), bool) and 0 <= p.get('y') <= 100)
    n = sum(1 for p in (xi or []) if ok(p))
    spread = any((float(p.get('x')), float(p.get('y'))) != (0.0, 0.0) for p in (xi or []) if ok(p))
    return n, bool(xi) and n == len(xi) and spread


def centre_team_ids(repo_dir):
    """Every team id match_center.json holds. A shard's side joins the pool only when its id is one of these."""
    centre = load(os.path.join(repo_dir, 'match_center.json'))
    ids = set()
    for m in centre.get('matches') or []:
        for k in ('home_team_id', 'away_team_id'):
            if m.get(k):
                ids.add(m[k])
    return ids


def build(repo_dir, limit, min_lineups, shape_locked):
    history_source, hist, skipped, pos_map = collect_history(repo_dir, keep_teams=centre_team_ids(repo_dir))
    arabic_names = load_arabic_names(repo_dir)
    centre = load(os.path.join(repo_dir, 'match_center.json'))
    rows = centre.get('matches') or []
    out = []
    counts = collections.Counter()
    reasons = collections.Counter()
    per_comp = collections.defaultdict(collections.Counter)
    as_of_basis = collections.Counter()
    for row in rows:
        mk = row.get('match_key')
        when, basis = key_when(mk)
        if when is None:
            when = utc_when(row.get('kickoff_utc'))
            basis = 'kickoff_utc' if when else 'no_clock_used_all_history'
        as_of_basis[basis] += 1
        sides = {}
        for side in ('home', 'away'):
            tid = row.get(side + '_team_id')
            name_ar = row.get(side + '_ar')
            if not tid:
                sides[side] = {
                    'team_id': None, 'team_name_ar': name_ar,
                    'predicted_from_history': False, 'lineups_available': 0, 'lineups_used': [],
                    'reason': 'no_team_id', 'reason_ar': REASON_AR['no_team_id'],
                }
                reasons['no_team_id'] += 1
                counts['sides_none'] += 1
                continue
            side_doc, verdict = build_side(tid, name_ar, when, hist, pos_map, limit, min_lineups,
                                           shape_locked, arabic_names)
            if verdict != 'predicted':
                reasons[side_doc['reason']] += 1
            else:
                counts['sides_shape_filled'] += 1 if side_doc['shape_filled'] else 0
                counts['sides_no_formation_label'] += 0 if side_doc['formation'] else 1
                counts['sides_label_is_history'] += 1 if side_doc['formation_source'] == 'history' else 0
                counts['sides_label_is_nearest_shape'] += 1 if side_doc['formation_source'] == 'nearest_fillable_shape' else 0
                counts['sides_label_below_most_common'] += 1 if (
                    side_doc['formation_source'] == 'history'
                    and side_doc['formation'] != side_doc['formation_history']) else 0
                counts['sides_one_goalkeeper'] += 1 if filled_goalkeepers(side_doc) == 1 else 0
            counts['sides_' + verdict] += 1
            sides[side] = side_doc
        home_ok = sides['home']['predicted_from_history']
        away_ok = sides['away']['predicted_from_history']
        state = 'both' if home_ok and away_ok else ('one' if (home_ok or away_ok) else 'none')
        counts['matches_' + state] += 1
        per_comp[row.get('competition_ar') or '(بدون مسابقة)'][state] += 1
        out.append({
            'match_key': mk,
            'date': row.get('date'),
            'kickoff_utc': row.get('kickoff_utc'),
            'competition_ar': row.get('competition_ar'),
            'status': row.get('status'),
            'home_team_id': row.get('home_team_id'),
            'away_team_id': row.get('away_team_id'),
            'home_ar': row.get('home_ar'),
            'away_ar': row.get('away_ar'),
            'state': state,
            'home': sides['home'],
            'away': sides['away'],
        })
    quality = {
        'sides_checked': counts['sides_predicted'],
        'with_a_formation_label': counts['sides_predicted'] - counts['sides_no_formation_label'],
        'no_formation_label_pool_could_not_field_a_shape': counts['sides_no_formation_label'],
        'label_is_the_most_common_formation': counts['sides_label_is_history'] - counts['sides_label_below_most_common'],
        'label_is_a_less_common_formation_the_pool_can_field': counts['sides_label_below_most_common'],
        'label_is_the_nearest_fillable_shape': counts['sides_label_is_nearest_shape'],
        'shape_filled': counts['sides_shape_filled'],
        'one_goalkeeper': counts['sides_one_goalkeeper'],
    }
    return (history_source, hist, skipped, pos_map, counts, reasons, per_comp,
            as_of_basis, quality, out)


def filled_goalkeepers(side_doc):
    return sum(1 for p in side_doc['starters'] if p['position'] == 'GK')


def main(argv=None):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-dir', default=here)
    ap.add_argument('--out', default=None)
    ap.add_argument('--limit', type=int, default=5)
    ap.add_argument('--min-lineups', type=int, default=2)
    ap.add_argument('--no-shape-locked', action='store_true',
                    help='take the eleven most frequent players outright instead of filling a shape')
    ap.add_argument('--now', default=None, help='write stamp, default now (UTC)')
    ap.add_argument('--print-position-map', action='store_true')
    args = ap.parse_args(argv)
    shape_locked = not args.no_shape_locked
    # the manifest is what keeps the tree from being parsed again every cycle: it is refreshed here, before the
    # history is read, and a file whose size or mtime did not move is not read again.
    manifest, manifest_path = refresh_manifest(args.repo_dir)
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('lineups manifest: %d file(s), %d re-read, %d reused'
          % (manifest['counts']['files'], manifest['counts']['reread'], manifest['counts']['reused']))

    (history_source, hist, skipped, pos_map, counts, reasons, per_comp,
     as_of_basis, quality, matches) = build(args.repo_dir, args.limit, args.min_lineups, shape_locked)

    if args.print_position_map:
        print('position_id -> group learned from the shards: %s' % json.dumps(pos_map, sort_keys=True))

    now = args.now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    by_depth = collections.Counter(len(v) for v in hist.values())
    doc = {
        'schema': SCHEMA,
        'generated_at': now,
        'note': (
            'A predicted XI per fixture, computed in this repo from the confirmed (announced) XIs in lineups/. '
            'A team history is every confirmed XI strictly before that fixture\'s kickoff; the last %d are used; a '
            'player scores one point per start in them, and the eleven is filled to a formation\'s shape by position '
            'group: the most common formation this pool can field, a tie going to the more recent, and when no '
            'formation the team has played can be fielded, the nearest shape it can field (formation_source says '
            'which). formation is the shape of the eleven; formation_history is the most common formation the team '
            'played; formation_source is history, nearest_fillable_shape, or none when the pool could not field any '
            'shape. shape_filled marks a side whose eleven contains a player outside the eleven most frequent. A team '
            'with fewer than %d confirmed XIs before kickoff gets no prediction and a reason, never an empty XI. '
            'predicted_from_history marks the side and confirmed is always false: this is a prediction, never a team '
            'sheet. No prediction reads the fixture it predicts or any later one.'
        ) % (args.limit, args.min_lineups),
        'method': {
            'history_source': 'lineups/ shards with lineup_type standard, read from %s' % history_source,
            # the history is read from the tree, not from lineups_index.json (parent 2026-12-13 11:20): the index is
            # centre-scoped, so a sheet for a fixture the centre dropped was never in the pool.
            'history_index_updated_at': None,
            'window': 'last %d confirmed XIs strictly before kickoff' % args.limit,
            'min_lineups': args.min_lineups,
            'player_score': 'starts in the window; ties by more recent start, then player key',
            'xi_rule': ('filled to a formation\'s shape by position group: the most common the pool can field, else '
                        'the nearest shape it can field' if shape_locked
                        else 'top 11 by score with one goalkeeper locked in first'),
            'formation': ('the shape of the eleven, always the same shape the players were picked for; '
                          'formation_history keeps the most common formation the team played'),
            'position_group': 'starter position, else the group its position_id carries elsewhere in the shards, '
                              'else the depth band of x',
            'player_identity': 'player_id when the shard carries a real one, else the name',
            'arabic_name': 'the shard name_ar, else an exact Latin-name match in player_names_ar.json; never generated here',
            'as_of': 'kickoff of the fixture being predicted (exclusive)',
            'never_confirmed': 'predicted sides carry predicted_from_history true, confirmed false, status predicted',
            'quiet_cycle': 'generated_at is kept from the published file when the body is unchanged, so a run that '
                           'found nothing new writes the same bytes and commits nothing',
        },
        'counts': {
            'matches': len(matches),
            'matches_both_sides': counts['matches_both'],
            'matches_one_side': counts['matches_one'],
            'matches_no_side': counts['matches_none'],
            'sides_predicted': counts['sides_predicted'],
            'sides_none': counts['sides_none'],
            'sides_by_reason': dict(reasons),
            'teams_with_history': len(hist),
            'teams_by_confirmed_lineups': {str(k): v for k, v in sorted(by_depth.items())},
            'as_of_basis': dict(as_of_basis),
            'history_skips': dict(skipped),
            'quality': quality,
            'counted_from': 'the fixtures in match_center.json, at this write',
        },
        'by_competition': {k: dict(v) for k, v in sorted(per_comp.items(), key=lambda kv: -sum(kv[1].values()))},
        'matches': matches,
    }
    out_path = args.out or os.path.join(args.repo_dir, 'predicted_lineups_history.json')
    if os.path.exists(out_path):
        try:
            old = load(out_path)
        except (OSError, ValueError):
            old = None
        if isinstance(old, dict) and feed_stamp.body(old) == feed_stamp.body(doc) and old.get('generated_at'):
            doc['generated_at'] = old['generated_at']
            print('body unchanged: keeping generated_at %s' % doc['generated_at'])
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    c = doc['counts']
    print('matches %d | both %d | one %d | none %d | sides predicted %d'
          % (c['matches'], c['matches_both_sides'], c['matches_one_side'], c['matches_no_side'],
             c['sides_predicted']))
    print('sides by reason: %s' % json.dumps(c['sides_by_reason'], ensure_ascii=False))
    print('teams with history %d, by depth %s' % (len(hist), c['teams_by_confirmed_lineups']))
    print('quality: %s' % json.dumps(quality))
    print('wrote %s' % out_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

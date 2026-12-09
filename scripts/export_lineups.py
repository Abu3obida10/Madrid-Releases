#!/usr/bin/env python3
"""Write the one file the publisher merges: expected_lineups_export.json.

One entry per fixture this lane has an XI for. Every entry carries its own checked_at, taken
from the read that produced that fixture's sheet, never from a document-level timestamp: a
file-level time is how the bot's index came to look fresh while its contents were four hours
old.

A fixture with no XI on either side is deliberately absent. The publisher keeps whatever it
read itself for those, rather than having its own answer blanked by our "none".
"""
import argparse
import datetime
import json
import os
import urllib.request
from net_url import quote_url  # noqa: E402

DS = '/tmp/expected_lineups.json'
IDX = '/tmp/repo/lineups_index.json'
OUT = '/downloads/lineups/expected_lineups_export.json'
STATE = '/tmp/export_state.json'
SCHEMA = 'expected-lineups-export/1'
SCHEMA_VERSION = 1

ROW_ORD_AR = ('الأول', 'الثاني', 'الثالث', 'الرابع', 'الخامس', 'السادس', 'السابع', 'الثامن')

PLAYER_FIELDS = ('player_id', 'player_id_source', 'name_ar', 'name_ar_source', 'name_latin',
                 'shirt_number', 'position', 'position_ar', 'photo', 'photo_thumb', 'photo_missing',
                 'photo_fallback', 'name_ar_full', 'name_ar_shortened', 'x', 'y',
                 # Owner 2026-12-09 14:35 Cairo (parent): the published file names the line a player stands on,
                 # so the export carries the same two fields. A field present in one file and absent from the
                 # other is how two readers come to disagree about the same eleven.
                 'line', 'line_source')


def rows_from_line(starters):
    """Give each player the row he stands in, taken from `line` and from nothing else.

    Owner 2026-12-09 14:35 Cairo (parent): `line` is the row field now. It is written where the eleven is read and
    guarded there - a side whose bands do not match its formation gets no line at all - so this function must not
    keep a second opinion. It used to compute its own row from `y`, which made the export name one fact twice: on a
    side whose bands did not match, `line` was null while `row_index` was still computed, and two fields in the same
    file disagreed about the same eleven. `row_index` is `line + 1`, `row_label_ar` comes from `row_index`, and both
    are null whenever `line` is null.

    Do not read `y` here again. A second computation in this function is a second source for one number, and the two
    drift the moment either rule changes - which is what happened before this. If a row is needed for a side that has
    no line, the fix belongs where the line is written, not here.
    """
    for p in starters:
        line = p.get('line')
        if not isinstance(line, int) or isinstance(line, bool):
            p['row_index'] = None
            p['row_label_ar'] = None
            continue
        i = line + 1
        p['row_index'] = i
        p['row_label_ar'] = 'الصف ' + (ROW_ORD_AR[i - 1] if i <= len(ROW_ORD_AR) else str(i))
    return starters


def side_block(sd):
    if not sd:
        return None
    return {
        'team_name_ar': sd.get('team_name_ar'),
        'team_id': sd.get('team_id'),
        'source_team_id': sd.get('source_team_id'),
        'team_id_absent_reason': sd.get('team_id_absent_reason'),
        'formation': sd.get('formation'),
        'status': sd.get('status'),
        'status_label_ar': sd.get('status_label_ar'),
        'source': sd.get('source'),
        'source_url': sd.get('source_url'),
        'has_field_positions': sd.get('has_field_positions'),
        'name_script': sd.get('name_script'),
        'first_seen_utc': sd.get('first_seen_utc'),
        # the oldest sighting ever, never reset: the sheet's own first sighting resets when a withdrawn sheet comes
        # back, so a screen that had only that field could not tell a fresh sheet from a six-hour-old one
        'first_seen_ever_utc': sd.get('first_seen_ever_utc'),
        'sheet_changed_at': sd.get('sheet_changed_at'),
        'rows_reordered_at': sd.get('rows_reordered_at'),
        'sheet_hash': sd.get('sheet_hash'),
        'rows': sd.get('rows'),
        'rows_source': sd.get('rows_source'),
        'starters': rows_from_line([{k: p.get(k) for k in PLAYER_FIELDS}
                                          for p in (sd.get('starters') or [])]),
        'bench': [{k: p.get(k) for k in PLAYER_FIELDS} for p in (sd.get('bench') or [])],
    }


SERVED = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/lineups_index.json'
OWNED = ('365scores', 'sofascore')


def _doc_for(rel):
    """The per-match document at that index path, if this lane has it. None when it is not a file entry."""
    if not rel:
        return None
    path = os.path.join('/tmp/repo', rel)
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


SS_CARRIED = 'carried_from_previous_read'
SS_RETIRED = 'carried_expired'
# `xi_available` is the one SofaScore verdict that is the opposite of a no-sheet, and naming it as an empty source is
# backwards: two rows said sofascore had no sheet while sofascore was the source that supplied their eleven (owner
# 2026-12-09). Every other non-carry verdict means "asked, no eleven", so the exclusion is the XI, not a whitelist.
SS_HAS_XI = 'xi_available'
BUILDER_SOURCES = ('365scores',)


def sources_read(f, sides):
    """Which sources this lane actually read for one fixture in this cycle.

    Owner 2026-12-09 (parent): "no sheet" and "not read" were the same word to the merge - an absent row - so a rule
    written to protect a sheet from a source nobody read also protected a sheet the source had stopped carrying. The
    field is per row, never only per file: the 30-minute cycle reads 365 alone, so a row that names 365 and not
    SofaScore is a cycle that never opened SofaScore for that fixture. A carried sheet is not a read of this cycle,
    which is why the carry states are left out.
    """
    out = []
    if f.get('state') in ('both', 'one_side', 'none') and f.get('checked_at'):
        out.append('365scores')
    st = str(f.get('ss_state') or '')
    if st and st not in (SS_CARRIED, SS_RETIRED):
        out.append('sofascore')
    return out


def sources_no_sheet(f, sides, read):
    """The sources this lane read for one fixture in this cycle and found no XI in.

    A source is named here only when the lane holds a verdict from it this cycle: 365 when the builder produced a
    `none` with its own read time, SofaScore when its pass resolved this fixture and no complete side came back. A
    source that was not read is absent, which is what keeps "the source has no sheet" from ever meaning "nobody
    looked".
    """
    out = []
    if '365scores' in read and f.get('state') == 'none':
        out.append('365scores')
    st = str(f.get('ss_state') or '')
    if 'sofascore' in read and st and st not in (SS_CARRIED, SS_RETIRED, SS_HAS_XI):
        out.append('sofascore')
    return out


def index_sheet_sources(e):
    """The lane sources that own a sheet in this index entry, if any.

    An entry typed `none` owns no sheet, whatever source name it carries: withdrawing it would delete a row that
    already says the same thing this cycle would say.
    """
    if (e or {}).get('lineup_type') not in ('predicted', 'standard'):
        return set()
    out = set()
    for s in ('home', 'away'):
        src = str((e.get('source_by_side') or {}).get(s) or (e or {}).get('source') or '')
        if src in OWNED:
            out.add(src)
    return out


def sheets_retired(f):
    """The sheets this lane withdraws this cycle: a carry it can no longer vouch for.

    Owner 2026-12-09 (parent): "a carried sheet must not stay attached as if it were read". A lane that stops
    carrying a sheet has to say so, because silence is indistinguishable from a cycle that never looked - and that
    silence is how a carried SofaScore XI stayed on the screen after the source had none.
    """
    got = f.get('ss_retired') or {}
    if isinstance(got, list):
        return [r for r in got if isinstance(r, dict) and r.get('source')]
    if isinstance(got, dict):
        return [dict(v, source=k) for k, v in got.items() if isinstance(v, dict)]
    return []


def served_sheets(url=None):
    """Keys where the served copy already holds a sheet this lane did not produce.

    Those entries are the publisher's own reads. We never blank one with our "none": a fixture
    only leaves this export's no-XI set if the publisher has nothing better than our read.
    """
    try:
        req = urllib.request.Request(quote_url(url or SERVED), headers={'User-Agent': 'lineup-lane export'})
        with urllib.request.urlopen(req, timeout=30) as r:
            served = json.loads(r.read().decode('utf-8'))
    except Exception as e:
        print('served index unreadable, keeping every entry we read:', e)
        return set()
    keep = set()
    for k, e in (served.get('matches') or {}).items():
        if (e.get('lineup_type') in ('standard', 'predicted', 'lastStarting11')
                and e.get('source') not in OWNED):
            keep.add(k)
    return keep


def changed_since_previous(doc, prev_state):
    """(changed_keys, unknown) for one export against the state the previous run left.

    A fixture is a change when a side's sheet was read after the previous export, when a club name moved, or when the
    fixture was not in the previous export at all. The third one is not a detail: a fixture whose key moves enters the
    file with a sheet that was read long before, so a timestamp comparison alone cannot see it - on 2026-12-09 05:52
    eight fixtures came back under their restored keys and the line printed 0 while the file had eight new rows.

    A missing state is `unknown`, never `0`. Zero is a measurement; an absent state is not one.
    """
    prev = (prev_state or {}).get('generated_at_utc')
    if not prev:
        return [], True
    prev_names = (prev_state or {}).get('names') or {}
    prev_keys = set((prev_state or {}).get('keys') or [])
    changed = []
    for k, x in (doc.get('matches') or {}).items():
        sides = x.get('sides') or {}
        # a new sheet is a change, and so is a team name: the row's name is part of what the screen shows, and a
        # fixture whose sheet did not move but whose club was renamed is a row that changed.
        by_sheet = any((sides.get(sname) or {}).get('sheet_changed_at') and
                       (sides.get(sname) or {}).get('sheet_changed_at') > prev
                       for sname in ('home', 'away'))
        by_name = any((sides.get(sname) or {}).get('team_name_ar') and
                      prev_names.get('%s|%s' % (k, sname)) not in (None, (sides.get(sname) or {}).get('team_name_ar'))
                      for sname in ('home', 'away'))
        by_entry = k not in prev_keys
        if by_sheet or by_name or by_entry:
            changed.append(k)
    return changed, False


def state_of(doc):
    """What one export leaves for the next run: its time, its club names, and its keys."""
    names = {}
    for k, x in (doc.get('matches') or {}).items():
        for sname in ('home', 'away'):
            nm = ((x.get('sides') or {}).get(sname) or {}).get('team_name_ar')
            if nm:
                names['%s|%s' % (k, sname)] = nm
    return {'generated_at_utc': doc.get('generated_at_utc'), 'names': names,
            'keys': sorted(doc.get('matches') or {})}


def main(argv=None):
    ap = argparse.ArgumentParser(description='write the export the publisher merges')
    ap.add_argument('--dataset', default=DS, help='the built dataset (expected_lineups.json)')
    ap.add_argument('--index', default=IDX, help='the index the entries take their type and source from')
    ap.add_argument('--out', default=OUT, help='where the export is written')
    ap.add_argument('--state', default=STATE, help="the previous run's state, for the changed count")
    ap.add_argument('--served', default=None, help='the served index, or empty to keep every entry we read')
    a = ap.parse_args(argv)
    ds = json.load(open(a.dataset))
    idx = json.load(open(a.index))['matches']
    out_path, state_path = a.out, a.state
    keep_served = served_sheets(a.served)
    out, skipped_no_xi, skipped_served, no_sheet_verdicts = [], 0, 0, 0
    for f in ds.get('fixtures') or []:
        key = f.get('match_key')
        sides = {s: (f.get(s) or {}) for s in ('home', 'away')}
        e = idx.get(key) or {}
        has_xi = any(len(sides[s].get('starters') or []) == 11 for s in sides)
        read = sources_read(f, sides)
        no_sheet = sources_no_sheet(f, sides, read)
        retired = sheets_retired(f)
        # Sheets only - with one exception. This file is a committed input that a merge consumes with no person in
        # the loop, and a no-XI row carries a fresh read time, so a bare no-XI row would beat an older publisher
        # sheet and delete it: the clobber in the other direction, which is why these rows were left out.
        # Owner 2026-12-09 (parent): a row that IS a word about a sheet is not that row. "The source I read has no
        # XI" and "the lane is retiring a sheet it carried" have to travel, because left out they are identical to
        # a cycle that never looked, and a SofaScore XI the source no longer carries stays on the screen for ever.
        # `sources_read` is what keeps the two apart at the merge.
        # Only a row that speaks against a sheet the index actually holds travels: the export stays "sheets, plus
        # the sheets this cycle withdraws", not a listing of every fixture with no XI.
        withdraws = (set(no_sheet) | {str(r.get('source')) for r in retired}) & index_sheet_sources(e)
        if not has_xi and not withdraws:
            skipped_no_xi += 1
            continue
        if not (e.get('checked_at') or f.get('checked_at')):
            continue
        if not has_xi and key in keep_served:
            skipped_served += 1
            continue
        if not has_xi:
            no_sheet_verdicts += 1
        entry = {
            'match_key': key,
            'kickoff_utc': f.get('kickoff_utc'),
            'competition_ar': f.get('competition_ar'),
            'home_name_ar': f.get('home_name_ar'),
            'away_name_ar': f.get('away_name_ar'),
            # A no-XI row is not a sheet, whatever the index said about this fixture before: a type or a source
            # left on it would make the merge read the row as a sheet and blank the file it points at.
            'lineup_type': None if not has_xi else (e.get('lineup_type') or ('standard' if any(
                (sides[s].get('status') == 'confirmed') for s in sides) else 'predicted')),
            'note': e.get('note'),
            'source': None if not has_xi else (e.get('source')
                       or next((v for v in (e.get('source_by_side') or {}).values() if v), None)
                       or next((v for v in (sides[s].get('source') for s in sides) if v), None)),
            'source_by_side': {} if not has_xi else (e.get('source_by_side')
                                                     or {s: sides[s].get('source') for s in sides}),
            'status_by_side': {} if not has_xi else (e.get('status_by_side')
                                                    or {s: sides[s].get('status') for s in sides}),
            'name_script': {} if not has_xi else (e.get('name_script')
                                                 or {s: sides[s].get('name_script') for s in sides}),
            # A no-XI row's read time is this cycle's read of the fixture, never the stamp the index put on the sheet
            # it is withdrawing: inheriting that stamp would make the withdrawal look like it came from the very read
            # it contradicts, and would let it pass the newer() test on equality instead of on evidence.
            'checked_at': f.get('checked_at') if not has_xi else (e.get('checked_at') or f.get('checked_at')),
            # how this answer was obtained: 'live' means fetched for this read, 'cache' means a
            # copy up to ten minutes old, and read_age_s says how old. A client can keep the XI
            # it already has rather than swap it for a stale "not published yet".
            'read_mode': f.get('read_mode') if not has_xi else (e.get('read_mode') or f.get('read_mode')),
            'read_age_s': f.get('read_age_s') if not has_xi else e.get('read_age_s', f.get('read_age_s')),
            'file': e.get('file'),
            # the per-match document itself, not only the path to it. This lane has no push rights, so a
            # `file` path it writes in its own clone never reaches the repo: the merge copied nothing and the
            # index pointed at a file that was not in the tree, which made the day shard raise on rebuild.
            # Carrying the document lets the merge write it instead of copying a file it cannot see.
            'lineup_doc': _doc_for(e.get('file')),
            'rows': e.get('rows') or {s: sides[s].get('rows') for s in sides},
            # Owner 2026-12-09 (parent): per row, on every row. read is what was opened; no_sheet is the negative
            # verdict from a source that was opened; retired is a sheet this lane is withdrawing itself.
            'sources_read': read,
            'sources_no_sheet': no_sheet,
            'sheets_retired': retired,
            'reason_ar': f.get('reason_ar'),
            'sides': {s: (side_block(sides[s]) if len(sides[s].get('starters') or []) == 11 else None) for s in sides},
        }
        out.append(entry)
    out.sort(key=lambda x: (x['kickoff_utc'] or '', x['match_key']))
    # keyed by match_key, the same shape lineups_index.json already uses, so a merge is a
    # dict update rather than a conversion
    matches = {x['match_key']: x for x in out}
    doc = {
        'schema': SCHEMA,
        # integer, bumped only when the shape changes; a TV app that has not updated itself must be
        # able to tell that the bytes it is reading are a shape it does not know
        'schema_version': SCHEMA_VERSION,
        'generated_at_utc': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'note': ('checked_at is per fixture and is the time of the read that produced that '
                 'fixture\'s sheet; first_seen_utc on each side is when that side\'s sheet first '
                 'appeared in this lane, so a fresh read of an old sheet is visible as such. '
                 'Fixtures with no XI on either side are absent by design so the publisher keeps '
                 'its own read for them. read_mode says whether that read was live or served from '
                 'a cached copy, and read_age_s gives the age of the cached copy in seconds. Every entry '
                 'here is a fixture this lane has a sheet for, or a fixture it has a verdict about. A bare no-XI '
                 'fixture is left out, because a fresh no-XI would beat an older sheet on checked_at alone; a no-XI '
                 'row travels only when it names a source this lane read in this cycle (sources_no_sheet) or a sheet '
                 'the lane is withdrawing (sheets_retired), and sources_read on every row is what lets the merge '
                 'tell "the source has no sheet" from "nobody looked".'),
        'oldest_checked_at': min([x['checked_at'] for x in out if x.get('checked_at')] or [None]) or None,
        'matches_without_read_at': sum(1 for x in out if not x.get('checked_at')),
        'matches_read_from_cache': sum(1 for x in out if x.get('read_mode') == 'cache'),
        'rows_with_a_verdict_and_no_sheet': no_sheet_verdicts,
        'rows_with_a_retired_sheet': sum(1 for x in out if x.get('sheets_retired')),
        'counts': {
            'fixtures': len(out),
            'standard': sum(1 for x in out if x['lineup_type'] == 'standard'),
            'predicted': sum(1 for x in out if x['lineup_type'] == 'predicted'),
            'sides': sum(1 for x in out for s in ('home', 'away') if len((x['sides'][s] or {}).get('starters') or []) == 11),
        },
        'matches': matches,
    }
    # refuse to publish a file that carries the two defects we have already been bitten by:
    # an empty string where null belongs, and a control character inside a name
    bad_empty = bad_ctrl = 0

    def scan(o):
        nonlocal bad_empty, bad_ctrl
        if isinstance(o, dict):
            for v in o.values():
                scan(v)
        elif isinstance(o, list):
            for v in o:
                scan(v)
        elif isinstance(o, str):
            if not o.strip():
                bad_empty += 1
            if any(ord(c) < 32 or 0x7f == ord(c) for c in o):
                bad_ctrl += 1

    scan(doc['matches'])
    # which fixtures actually changed since the previous export, so "send it when entries
    # changed" is answerable instead of every rebuild looking like news
    try:
        _prev_state = json.load(open(state_path))
    except Exception:
        _prev_state = {}
    changed, unknown = changed_since_previous(doc, _prev_state)
    doc['changed_since_previous_export'] = changed
    json.dump(state_of(doc), open(state_path, 'w'))
    json.dump(doc, open(out_path, 'w'), ensure_ascii=False, indent=1)
    print('hygiene: empty strings %d, control characters %d%s'
          % (bad_empty, bad_ctrl, '' if not (bad_empty or bad_ctrl) else '  <-- DO NOT PUBLISH'))
    stamps = {x['checked_at'] for x in out}
    print('left to the publisher (it has its own sheet):', skipped_served)
    print('changed since previous export:',
          'unknown (no previous state)' if unknown
          else '%d %s' % (len(doc['changed_since_previous_export']), doc['changed_since_previous_export'][:5]))
    print('wrote', out_path, '| fixtures', len(out), '| omitted with no XI', skipped_no_xi,
          '| no-XI rows that are a verdict', no_sheet_verdicts,
          '| distinct checked_at', len(stamps), '| bytes', os.path.getsize(out_path))


if __name__ == '__main__':
    main()

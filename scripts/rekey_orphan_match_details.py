#!/usr/bin/env python3
"""A detail file follows its fixture when the centre moves the kickoff time.

Owner 2026-12-13 (parent): 32 detail files carried a key match_center does not have, on a fixture the centre does
carry - 31 of them because match_key embeds the kickoff time (`date|HH:MM|home|away`), so a corrected kickoff mints
a new key and the file stays behind on the old one. Measured again on the tree of 13:07Z the same morning, the class
was 62 files: the centre corrects kickoffs every cycle, and each correction leaves one more file behind.

What that costs: the app opens a match from the centre and follows the index row to
`match_details/<the centre's key>.json`. That file is not there, so the match's details screen is blank - venue,
referee, coaches, form, stats and goals all gone - while the file that holds them sits beside it under a key nobody
asks for. The index already names those files under `not_indexed.match_not_in_centre`; nothing acted on the list.

The key that finds them is `match_identity.fixture_key_no_time`: the date, both sides and the competition, and no
time. A file is moved only when exactly one centre row carries that key:

  * two centre rows on the same date, sides and competition is not a decision, so the file is left where it is and
    named as ambiguous;
  * a file whose two sides the centre keys the other way round is NOT moved - home and away are not interchangeable
    - and is named as swapped so the one file in that state is a finding rather than a silent skip;
  * a target file that already exists is never overwritten.

Every move is written into the document (`rekeyed_from`, `rekey_rule`, and the kickoff the centre publishes kept
beside the one the file carried) and appended to `pipeline/rekey_details_log.json`, so a rename is a record and not
a file that disappeared.

Idempotent: a second run over the same tree finds nothing to move.

Usage: rekey_orphan_match_details.py [--root DIR] [--write] [--limit N]
       exit 0 on a dry run or a completed write; exit 3 when a target key is ambiguous or already taken.
"""
import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import match_identity as M  # noqa: E402
from build_match_details_feed import slug  # noqa: E402  the one naming rule for this directory

DETAILS = 'match_details'
# written by resolve_duplicate_details.py, read back here (--from-archive). Moved outside the tracked tree on
# 2026-12-15 (parent 20:01 Cairo): an orphan is rejected data, not a product, so it is never committed.
ARCHIVE = os.path.join('pipeline', 'orphan_details')
INDEX = os.path.join(DETAILS, 'index.json')
LOG = os.path.join('pipeline', 'rekey_details_log.json')
LOG_RUNS_KEPT = 50

NA = 'na'


def _now():
    """The stamp this write puts on the log. REKEY_NOW pins it for a test; otherwise it is now in UTC."""
    return os.environ.get('REKEY_NOW') or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _key_time(key):
    """The time half of a key, upper-cased, with the two ways of saying "no time" folded into one."""
    parts = M.key_parts(key)
    t = (parts[1] if parts else '') or ''
    return NA if t.strip().upper() in ('', 'NA') else t[:5]


def centre_index(rows):
    """Two indexes over the centre rows: the full time-free key, and the same key without the competition."""
    by_key, by_sides = {}, {}
    for row in rows or ():
        k = M.fixture_key_no_time_of(row)
        if not k or not row.get('match_key'):
            continue
        by_key.setdefault(k, []).append(row)
        by_sides.setdefault(k[:3], []).append(row)
    return by_key, by_sides


def centre_row_for(doc, by_key, by_sides):
    """(row, how) the one centre row this file is, or (None, why not)."""
    k = M.fixture_key_no_time_of(doc)
    if not k:
        return None, 'no_key_parts'
    hits = by_key.get(k) or []
    if len(hits) == 1:
        return hits[0], 'date_sides_competition'
    if len(hits) > 1:
        return None, 'ambiguous'
    # A competition only one side states is an absence, not a disagreement: the sides alone decide, and only when
    # they name exactly one row. Two rows on the same sides and date in different competitions stay ambiguous.
    hits = by_sides.get(k[:3]) or []
    if len(hits) == 1:
        other = M.fixture_key_no_time_of(hits[0])
        if not k[3] or not other[3]:
            return hits[0], 'date_and_sides'
    if len(hits) > 1:
        return None, 'ambiguous'
    return None, 'no_centre_row'


def swapped(doc, by_sides):
    """Whether the centre carries this fixture with the two sides the other way round. Named, never moved."""
    k = M.fixture_key_no_time_of(doc)
    if not k:
        return False
    return bool(by_sides.get((k[0], k[2], k[1])))


def move_class(old_key, new_key):
    """Which way the time moved: the file had none, the centre has none, or both had one and they differ."""
    if _key_time(old_key) == NA:
        return 'time_absent_in_file'
    if _key_time(new_key) == NA:
        return 'time_absent_in_centre'
    return 'time_moved'


def plan(root, from_archive=False):
    """Every orphan detail file, what the centre says it is, and whether it can be moved. Reads, writes nothing.

    `from_archive` reads match_details_orphan/ instead of match_details/, which is the way back for a file that was
    archived when the centre served the fixture under another key: a fixture the centre now keys with a time and has
    no document for is rebuilt from the archived read, and the archived copy stays where it is.
    """
    with open(os.path.join(root, 'match_center.json'), encoding='utf-8') as fh:
        rows = (json.load(fh).get('matches') or [])
    centre_keys = {r.get('match_key') for r in rows if r.get('match_key')}
    by_key, by_sides = centre_index(rows)
    details = os.path.join(root, ARCHIVE if from_archive else DETAILS)
    out = {'files': 0, 'reachable': 0, 'orphan': 0, 'moves': [], 'blocked': [],
           'unplaced': {}, 'swapped': [], 'targets': {}}
    try:
        names = sorted(os.listdir(details))
    except OSError:
        names = []
    for name in names:
        if not name.endswith('.json') or name == 'index.json':
            continue
        out['files'] += 1
        try:
            with open(os.path.join(details, name), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            out['unplaced']['unreadable'] = out['unplaced'].get('unreadable', 0) + 1
            continue
        old_key = str(doc.get('match_key') or '')
        if old_key in centre_keys:
            out['reachable'] += 1
            continue
        out['orphan'] += 1
        row, how = centre_row_for(doc, by_key, by_sides)
        if row is None:
            if how == 'no_centre_row' and swapped(doc, by_sides):
                out['swapped'].append({'file': name, 'key': old_key})
                how = 'sides_swapped'
            out['unplaced'][how] = out['unplaced'].get(how, 0) + 1
            continue
        new_key = str(row.get('match_key') or '')
        target = slug(new_key) + '.json'
        if not new_key or new_key == old_key:
            out['unplaced']['no_new_key'] = out['unplaced'].get('no_new_key', 0) + 1
            continue
        target_path = os.path.join(root, DETAILS, target)
        if os.path.exists(target_path) or target in out['targets']:
            # The centre key already has a document. Renaming this one over it would destroy a read that was built
            # for that key - and on the tree of 2026-12-13 that was the case for every file in the class: the
            # served document was there, 51 of the 62 orphans were older stubs of 1.2-2 KB and 11 held more bytes
            # than the served one. Two documents of one fixture is a merge to decide, not a rename to make, so the
            # file stays where it is and is named here with both sizes.
            out['blocked'].append({'file': name, 'key': old_key, 'to': new_key,
                                   'orphan_bytes': os.path.getsize(os.path.join(details, name)),
                                   'target_bytes': (os.path.getsize(target_path)
                                                    if os.path.exists(target_path) else None),
                                   'why': 'a document is already filed under the centre key; moving this one would '
                                          'overwrite a read that was built for that key'})
            continue
        out['targets'][target] = old_key
        out['moves'].append({'file': name, 'from': old_key, 'to': new_key, 'target': target,
                             'class': move_class(old_key, new_key), 'matched_on': how,
                             'action': 'restore' if from_archive else 'rename',
                             'kickoff_was': doc.get('kickoff_utc'),
                             'kickoff_now': row.get('kickoff_utc'),
                             'fixture': '%s x %s' % (row.get('home_ar') or '', row.get('away_ar') or '')})
    out['placeable'] = len(out['moves'])
    return out


def rewrite(doc, move):
    """The document as it stands under the centre's key: the move written down, nothing deleted."""
    doc = dict(doc)
    doc['match_key'] = move['to']
    was = doc.get('rekeyed_from')
    kept = list(was) if isinstance(was, list) else ([was] if was else [])
    doc['rekeyed_from'] = kept + [move['from']]
    doc['rekey_rule'] = ('the centre publishes this fixture under %s; this document was filed under %s, whose '
                         'kickoff time is not the one the centre states, and the date, the two sides and the '
                         'competition are the same fixture' % (move['to'], move['from']))
    now, before = move.get('kickoff_now'), move.get('kickoff_was')
    if move['class'] == 'time_absent_in_centre':
        # The centre publishes no kickoff for this fixture (a postponed or unannounced one). The document keeps the
        # time it was built with - a read is not deleted to match an absence - and says why it stands alone.
        doc['kickoff_utc_kept'] = ('the centre publishes no kickoff for this fixture; this document keeps the time '
                                   'it was built with, and the key it used to carry states the same time')
    elif now and str(before or '') != str(now):
        if before:
            doc['kickoff_utc_was'] = before
        doc['kickoff_utc'] = now
    return doc


def apply(root, result):
    """Rename every planned file and write the move into it. Returns the log record.

    A move out of match_details/ takes the file with it; a move out of the archive copies it, because the archive is
    the record of what was resolved and stays whole.
    """
    details = os.path.join(root, DETAILS)
    moved = []
    for move in result['moves']:
        source_dir = os.path.join(root, ARCHIVE if move.get('action') == 'restore' else DETAILS)
        old_path = os.path.join(source_dir, move['file'])
        with open(old_path, encoding='utf-8') as fh:
            doc = json.load(fh)
        new_path = os.path.join(details, move['target'])
        with open(new_path, 'w', encoding='utf-8') as fh:
            json.dump(rewrite(doc, move), fh, ensure_ascii=False, indent=1)
        if move.get('action') != 'restore':
            os.remove(old_path)
        moved.append({k: move[k] for k in ('file', 'target', 'from', 'to', 'class', 'matched_on', 'fixture',
                                           'action')})
    return {'at': _now(), 'moved': moved, 'blocked': result['blocked'],
            'counts': {'orphan': result['orphan'], 'moved': len(moved),
                       'unplaced': result['unplaced'], 'swapped': len(result['swapped'])}}


def write_log(root, record):
    """Append this run to the log, keeping the last LOG_RUNS_KEPT runs so the file stays bounded."""
    path = os.path.join(root, LOG)
    doc = {'schema': 'rekey-details-log/1', 'runs': []}
    try:
        with open(path, encoding='utf-8') as fh:
            old = json.load(fh)
        if isinstance(old, dict) and isinstance(old.get('runs'), list):
            doc = old
    except (OSError, ValueError):
        pass
    doc['schema'] = 'rekey-details-log/1'
    doc['runs'] = (doc['runs'] + [record])[-LOG_RUNS_KEPT:]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    return path


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.environ.get('MR_ROOT') or os.path.dirname(HERE))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--limit', type=int, default=0, help='move at most this many files this run')
    ap.add_argument('--from-archive', action='store_true',
                    help='also read match_details_orphan/ and copy back a fixture the centre now keys with a time '
                         'and has no document for')
    a = ap.parse_args(argv)
    result = plan(a.root)
    restored = plan(a.root, from_archive=True) if a.from_archive else None
    if restored is not None:
        print('from the archive: %d file(s) | %d placeable back into match_details/'
              % (restored['files'], len(restored['moves'])))
        for m in restored['moves']:
            print('  restore %s -> %s  (%s, matched on %s)' % (m['from'], m['to'], m['fixture'], m['matched_on']))
        result['moves'] = result['moves'] + restored['moves']
    moves = result['moves']
    print('rekey_orphan_match_details: %d detail file(s) | %d reachable from the centre | %d orphan | %d placeable '
          'by the time-free key | %d blocked | %d unplaced'
          % (result['files'], result['reachable'], result['orphan'], len(moves), len(result['blocked']),
             sum(result['unplaced'].values())))
    for why, n in sorted(result['unplaced'].items()):
        print('  unplaced %-16s %d' % (why, n))
    for b in result['blocked']:
        print('  BLOCKED %s -> %s: %s (this file %s bytes, the one already there %s)'
              % (b['key'], b['to'], b['why'], b.get('orphan_bytes'), b.get('target_bytes')))
    for s in result['swapped']:
        print('  swapped sides, not moved: %s (%s)' % (s['file'], s['key']))
    if a.limit:
        result['moves'] = moves[:a.limit]
    for m in result['moves']:
        print('  %-18s %s -> %s  (%s, matched on %s)'
              % (m['class'], m['from'], m['to'], m['fixture'], m['matched_on']))
    if not a.write:
        print('  dry run: nothing renamed (pass --write)')
        return 3 if result['blocked'] else 0
    if not result['moves']:
        # 2026-12-13 (parent): this returned before writing the log, so pipeline/rekey_details_log.json did not
        # exist on a run with nothing to move - and the lane's `git add` of that path died on a bad pathspec
        # (run 49139517897, 17:33:34Z: "pathspec ... did not match any files", line 212 exited 128). A missing
        # file then means two things: "nothing to rekey" and "the writer never ran". The writer runs and writes the
        # empty run, so absence means only the second one, which is a defect.
        print('  nothing to move: every detail file is on a key the centre carries')
        path = write_log(a.root, {'at': _now(), 'moved': [], 'blocked': result['blocked'],
                                  'counts': {'orphan': result['orphan'], 'moved': 0,
                                             'unplaced': result['unplaced'], 'swapped': len(result['swapped'])}})
        print('  the log is %s' % path)
        return 3 if result['blocked'] else 0
    record = apply(a.root, result)
    path = write_log(a.root, record)
    print('  moved %d file(s); the log is %s' % (len(record['moved']), path))
    return 3 if result['blocked'] else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

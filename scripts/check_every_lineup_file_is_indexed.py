#!/usr/bin/env python3
"""Every published lineup shard is named by the index (contract §13).

Measured 2026-12-11: 232 files under `lineups/` were keyed by the hash form (`2026_11_29_03_45_h967e627d_hb0d35517`)
while `lineups_index.json` held only `ys:` keys. The shards were served and nothing could find them: a file the
index does not name is a file no screen can open. That is the same defect as a published file with no reader, one
level down.

The coverage number is three parts, and each answers a different question:

    claimed   entries the index carries
    verified  entries whose file exists and whose file's own match_key agrees with the entry's key
    not_read  files on disk that no entry names

A claimed count with no verified count is a claim; a verified count with no not_read count hides the shards that
were served and lost.

Usage:
  check_every_lineup_file_is_indexed.py             report, exit 0
  check_every_lineup_file_is_indexed.py --json      one JSON object
  check_every_lineup_file_is_indexed.py --enforce   exit 1 when a shard has no entry
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'lineups_index.json')
LINEUPS = os.path.join(ROOT, 'lineups')


def key_from_name(name):
    """`2026_11_29_01_30_ys_867280_ys_1427963.json` -> `2026-11-29|01:30|ys:867280|ys:1427963`."""
    stem = name[:-5] if name.endswith('.json') else name
    parts = stem.split('_')
    if len(parts) == 9:
        return '%s-%s-%s|%s:%s|%s:%s|%s:%s' % tuple(parts)
    return stem


def measure():
    # resolved at call time, so a test can point ROOT at a temporary tree
    index_path = os.path.join(ROOT, 'lineups_index.json')
    lineups_dir = os.path.join(ROOT, 'lineups')
    try:
        with open(index_path, encoding='utf-8') as fh:
            idx = json.load(fh) or {}
    except (OSError, ValueError):
        if index_path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(index_path)
            print("WARN check_every_lineup_file_is_indexed: an input could not be read; nothing measured here, and the run continues")
        idx = {}
    entries = idx.get('matches') or {}
    try:
        names = sorted(n for n in os.listdir(lineups_dir) if n.endswith('.json'))
    except OSError:
        names = []
    on_disk = {('lineups/' + n): n for n in names}
    claimed = len(entries)
    named = {str(e.get('file')) for e in entries.values() if isinstance(e, dict)}
    # a shard whose key is already taken by another entry is named here instead, with the reason: named, not lost
    named |= {str(o.get('file')) for o in (idx.get('orphan_shards') or []) if isinstance(o, dict)}
    verified = 0
    disagree = []
    for key, entry in entries.items():
        rel = str((entry or {}).get('file') or '')
        if rel not in on_disk:
            continue
        try:
            with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            if os.path.join(ROOT, rel) not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(os.path.join(ROOT, rel))
                print("WARN check_every_lineup_file_is_indexed: an input could not be read; nothing measured here, and the run continues")
            continue
        if str(doc.get('match_key')) == str(key):
            verified += 1
        else:
            disagree.append((key, doc.get('match_key')))
    not_read = sorted(rel for rel in on_disk if rel not in named)
    # A shard whose fixture the index does not carry because the centre carries 34 competitions by rule is absent
    # on purpose. It is named in data/lineup_shards_out_of_scope.json with its key and its reason, and it is counted
    # as skipped rather than refused - an explained absence and an unexplained one are different numbers.
    skipped, unexplained = [], []
    try:
        with open(os.path.join(ROOT, 'data', 'lineup_shards_out_of_scope.json'), encoding='utf-8') as fh:
            _skip = {str(e.get('file')) for e in (json.load(fh).get('shards') or []) if isinstance(e, dict)}
    except (OSError, ValueError):
        if os.path.join(ROOT, 'data', 'lineup_shards_out_of_scope.json') not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(os.path.join(ROOT, 'data', 'lineup_shards_out_of_scope.json'))
            print("WARN check_every_lineup_file_is_indexed: an input could not be read; nothing measured here, and the run continues")
        _skip = set()
    # Owner 2026-12-13 (parent): a shard the pipeline itself replaced is an explained absence, not an unread file.
    # Measured that night: 257 shards on disk were named by no entry, and every one of them was a second copy of a
    # key the index already carries - 256 stamped `superseded_*` when the ESPN rebuild replaced the banned host's
    # shards, and 1 an earlier read of the same fixture whose kickoff moved. Counting them as `not_read` said 257
    # lineups were lost while 435 of 435 keys were verified, and a number that says "lost" when nothing is lost is
    # the number a reader stops believing. They are counted here, by name and reason, so the total still adds up:
    # claimed + not_read + superseded = files on disk.
    superseded, unexplained = [], []
    for rel in not_read:
        if rel in _skip:
            skipped.append(rel)
            continue
        try:
            with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
                _doc = json.load(fh) or {}
        except (OSError, ValueError):
            if os.path.join(ROOT, rel) not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(os.path.join(ROOT, rel))
                print("WARN check_every_lineup_file_is_indexed: an input could not be read; nothing measured here, and the run continues")
            _doc = {}
        (superseded if _doc.get('superseded_by') else unexplained).append(rel)
    return {
        'lineup_files_on_disk': len(names),
        'index_entries': claimed,
        'lineup_coverage': {'claimed': claimed, 'verified': verified, 'not_read': len(not_read)},
        'lineup_files_unindexed': len(unexplained),
        'skipped_out_of_scope': len(skipped),
        'superseded_by_a_later_read': len(superseded),
        'superseded_sample': superseded[:10],
        'entries_whose_file_disagrees': len(disagree),
        'unindexed_sample': unexplained[:10],
        'recovered_entries': (idx.get('counts') or {}).get('recovered', 0),
        'orphan_shards': len(idx.get('orphan_shards') or []),
    }


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--enforce', action='store_true')
    args = parser.parse_args(argv)
    m = measure()
    if args.json:
        print(json.dumps(dict(m, contract='docs/state-contract.md §13'), ensure_ascii=False, indent=1, sort_keys=True))
    else:
        c = m['lineup_coverage']
        print('lineup files on disk: %d | index entries: %d | recovered entries: %d'
              % (m['lineup_files_on_disk'], m['index_entries'], m['recovered_entries']))
        print('lineup_coverage: claimed %d · verified %d · not_read %d'
              % (c['claimed'], c['verified'], c['not_read']))
        print('entries whose file disagrees with the entry key: %d' % m['entries_whose_file_disagrees'])
        print('shards named as orphans (key already held): %d' % m['orphan_shards'])
        for rel in m['unindexed_sample']:
            print('  ! %s' % rel)
        print('superseded by a later read: %d (the file is on disk, the index names the read that replaced it)'
              % m['superseded_by_a_later_read'])
        judged = m['lineup_files_on_disk']
        refused = m['lineup_files_unindexed']
        skipped = m.get('skipped_out_of_scope') or 0
        superseded = m['superseded_by_a_later_read']
        print('judged %d · accepted %d · skipped_out_of_scope %d · superseded %d · refused %d'
              % (judged, judged - refused - skipped - superseded, skipped, superseded, refused))
        print('RESULT: %s' % ('CLEAN' if not refused else 'UNINDEXED'))
    # 2026-12-11 (parent 18:24): a guard that prints UNINDEXED and returns 0 is worse than no guard, because the
    # reader trusts it. A shard with no index entry and no written reason fails the run; --enforce is not needed to
    # make it do what its own last line says.
    if m['lineup_files_unindexed']:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

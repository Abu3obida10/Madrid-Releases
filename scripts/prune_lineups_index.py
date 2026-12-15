#!/usr/bin/env python3
"""Keep lineups_index.json honest: every key it carries has a file, and every live shard has a key.

Why this exists (parent 2026-12-13 01:45): the published index carried 716 keys while lineups/ held 439 files, so
281 keys pointed at shards that were not there. The match screen reads the index, decides the fixture has a lineup,
and then has nothing to open - a promise the tree cannot keep. The keys were left behind by the runs that removed
the shards read from a banned host: the file went, the index entry stayed.

The invariant this script holds, and the guard repeats every cycle:
  * a key in the index whose file is missing is dropped - there is nothing to open, and a key is not evidence;
  * a shard on disk that is live (no superseded_by, no withdrawn) and that the index does not point at is added,
    because a sheet that exists and is not listed is a lineup the screen never shows;
  * a shard that is superseded or withdrawn stays on disk and stays out of the index - that is the record of a
    replacement, not a sheet to open.

What it will not do: delete a shard, rewrite a shard, or touch match_center.json. It only moves keys.

Usage: prune_lineups_index.py [--check] [--index FILE] [--lineups DIR] [--now ISO]
  --check  report and exit 1 when the invariant does not hold; write nothing. This is the CI guard.
Exit 0 when the index and the directory agree (or were made to agree), 1 when --check found a difference.
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
INDEX = os.path.join(ROOT, 'lineups_index.json')
LINEUP_DIR = os.path.join(ROOT, 'lineups')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def now_utc(explicit=None):
    if explicit:
        return dt.datetime.fromisoformat(explicit.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc)


def shards(directory):
    """basename -> document, for every readable shard."""
    out = {}
    if not os.path.isdir(directory):
        return out
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.json'):
            continue
        try:
            out[name] = load(os.path.join(directory, name))
        except (OSError, ValueError):
            continue
    return out


def inspect(index, docs):
    """What is wrong with this pair: keys with no file, live shards no key points at, and live shards whose fixture
    the index already points at through a different file (two copies of one sheet, one of them on screen)."""
    entries = index.get('matches') or {}
    dangling, unlisted, duplicates = [], [], []
    referenced = set()
    for key, entry in entries.items():
        raw = str((entry or {}).get('file') or '').strip()
        if not raw:
            # Owner 2026-12-15 (parent 19:17 Cairo): an entry with no file is a STATE the index states - this fixture
            # was checked and there is no shard (`predicted`: the published document carried the XI; `not_covered`:
            # nothing to read) - not a promise the tree cannot keep. The guard dropped 52 of them at 16:52Z on commit
            # c49273dd8, which turned "checked, no shard" into "not in the record". A state is never pruned.
            continue
        name = os.path.basename(raw)
        if name not in docs:
            dangling.append((key, name))
            continue
        referenced.add(name)
    for name, doc in docs.items():
        if name in referenced:
            continue
        if doc.get('superseded_by') or doc.get('withdrawn'):
            continue
        key = doc.get('match_key')
        entry = entries.get(key) or {}
        if key and os.path.basename(entry.get('file') or '') in docs:
            duplicates.append((name, key, os.path.basename(entry.get('file') or '')))
            continue
        unlisted.append((name, doc))
    return dangling, unlisted, duplicates


def entry_for(name, doc, lineup_dir):
    return {
        'file': os.path.join(os.path.basename(lineup_dir), name),
        'lineup_type': doc.get('lineup_type') or 'standard',
        'home_team_id': (doc.get('home') or {}).get('team_id'),
        'away_team_id': (doc.get('away') or {}).get('team_id'),
        'bytes': os.path.getsize(os.path.join(lineup_dir, name)),
        'checked_at': doc.get('read_at_utc'),
    }


def counts_of(entries):
    """Every number in the counts block, derived from the entries in front of it."""
    by_type = {}
    for entry in (entries or {}).values():
        t = str((entry or {}).get('lineup_type') or 'standard')
        by_type[t] = by_type.get(t, 0) + 1
    counts = {'matches': len(entries or {})}
    counts.update(by_type)
    counts['with_fotmob_id'] = sum(1 for e in (entries or {}).values() if (e or {}).get('fotmob_match_id'))
    counts['with_file'] = sum(1 for e in (entries or {}).values() if str((e or {}).get('file') or '').strip())
    counts['without_file'] = counts['matches'] - counts['with_file']
    counts['errors'] = sum(1 for e in (entries or {}).values() if (e or {}).get('error'))
    return counts


def restore_states(index, old_index):
    """Put back the entries the prune removed that were states: no file, a lineup_type and its note."""
    entries = index.get('matches') or {}
    restored = 0
    for key, entry in (old_index.get('matches') or {}).items():
        if key in entries:
            continue
        if str((entry or {}).get('file') or '').strip():
            continue
        if not (entry or {}).get('lineup_type'):
            continue
        entries[key] = entry
        restored += 1
    index['matches'] = entries
    return restored


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='report and fail when the index and the directory disagree')
    ap.add_argument('--restore-states-from', default=None,
                    help='a lineups_index.json (a previous revision) whose file-less entries are put back')
    ap.add_argument('--index', default=INDEX)
    ap.add_argument('--lineups', default=LINEUP_DIR)
    ap.add_argument('--now', default=None)
    args = ap.parse_args()

    if not os.path.exists(args.index):
        print('no index at %s: nothing to check' % args.index, file=sys.stderr)
        return 1
    index = load(args.index)
    docs = shards(args.lineups)
    entries = index.get('matches') or {}
    dangling, unlisted, duplicates = inspect(index, docs)

    print('index keys %d, shard files %d, keys with no file %d, live shards not in the index %d, '
          'second copy of a listed sheet %d'
          % (len(entries), len(docs), len(dangling), len(unlisted), len(duplicates)))
    for key, name in dangling[:10]:
        print('  no file: %s -> %s' % (key, name or '(no file field)'))
    for name, doc in unlisted[:10]:
        print('  not listed: %s -> %s' % (name, doc.get('match_key')))
    for name, key, listed in duplicates[:10]:
        print('  second copy: %s and %s both carry %s' % (name, listed, key))

    if args.check:
        if dangling or unlisted:
            print('FAIL: the index and lineups/ disagree')
            return 1
        print('OK: every key has a file and every live shard has a key')
        return 0

    now = now_utc(args.now).strftime('%Y-%m-%dT%H:%M:%SZ')
    for key, _name in dangling:
        entries.pop(key, None)
    for name, doc in unlisted:
        key = doc.get('match_key')
        if key:
            entries[key] = entry_for(name, doc, args.lineups)
    index['matches'] = entries
    if getattr(args, 'restore_states_from', None):
        with open(args.restore_states_from, encoding='utf-8') as fh:
            old = json.load(fh)
        print('restored %d state entries that carried no file' % restore_states(index, old))
        entries = index['matches']
    index['updated_at'] = now
    # Owner 2026-12-15 (parent 19:17 Cairo): every count is computed from the entries in this same pass, never read
    # back from the file. The counts block said `predicted: 42` while no entry was `predicted` - a counter promising
    # 42 rows that did not exist.
    index['counts'] = counts_of(entries)
    with open(args.index, 'w', encoding='utf-8') as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('pruned %d keys with no file, listed %d shards that had no key, left %d second copies alone: '
          'index keys %d, files %d'
          % (len(dangling), len(unlisted), len(duplicates), len(entries), len(docs)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

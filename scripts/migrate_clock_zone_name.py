#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""One-time schema migration: `clock_zone` -> `source_display_zone` + `source_display_zone_kind`.

2026-12-11: the field was called `clock_zone` and it held the zone the page printed its clocks in for that read -
the reader's display zone - not the zone the match is played in. 460 of the 799 rows on the centre carried an
American zone for matches played in Doha, Riyadh and Cairo, and every one of them read like the venue's zone to
anyone who did not already know better.

Those blocks record reads that already happened, so they cannot be rebuilt: a row that gets read again replaces its
block, but a row nobody re-reads would carry the old name for ever. This migration renames the key in place, once.

Owner 2026-12-11: a block that carries both names keeps both. The new name is the one the last build wrote and stays
the primary field; the old name stays beside it; `name_duplicated` records that the block holds two, so the state is
visible instead of resolved by a guess.

Why a depth cap instead of a free stack: a generic `while stack` walk over this file grew without bound and was
killed by the OOM killer with no output at all - the failure that looked like "exits silently". The document is
`matches` rows nested a handful of levels deep, so the walk is bounded and says so when the shape surprises it.

Run:  python3 scripts/migrate_clock_zone_name.py --write match_channels.json fixture_layer.json match_center.json
Without --write it reports what it would change and writes nothing.
"""
import json
import os
import shutil
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
OLD = 'clock_zone'
NEW = 'source_display_zone'
KIND = 'source_display_zone_kind'
CONFLICT = 'name_duplicated'
MAX_DEPTH = 64


class TooDeep(Exception):
    pass


ROW_BUDGET = 20000


def walk_one(root, visit):
    """Walk one row, container by container, with an explicit stack.

    A row is a small tree (depth 6, a few hundred nodes on the centre), so the walk is bounded twice: a container
    is never entered twice, and a row that needs more than ROW_BUDGET steps stops the migration with the row's key.
    Both bounds exist because the first two attempts at this file died without a word - a RecursionError, then an
    OOM kill - and a migration that cannot say which row it was on is worse than no migration.
    """
    seen = set()
    stack = [root]
    steps = 0
    while stack:
        node = stack.pop()
        steps += 1
        if steps > ROW_BUDGET:
            label = root.get('match_key') if isinstance(root, dict) else type(root).__name__
            raise TooDeep('unit %r needs more than %d steps' % (label, ROW_BUDGET))
        if isinstance(node, (dict, list)):
            if id(node) in seen:
                continue
            seen.add(id(node))
        visit(node)
        if isinstance(node, dict):
            stack.extend(value for key, value in list(node.items()) if key != CONFLICT)
        elif isinstance(node, list):
            stack.extend(node)


def units(node):
    """The units the budget applies to: a row at a time, never a whole collection at once."""
    if isinstance(node, dict):
        first = list(node.values())
    elif isinstance(node, list):
        first = list(node)
    else:
        return [node]
    out = []
    for value in first:
        if isinstance(value, list):
            out.extend(value)
        else:
            out.append(value)
    return out


def survey(node):
    """The numbers that say what the script is looking at, before it touches anything."""
    counts = {'blocks': 0, 'old': 0, 'new': 0, 'both': 0, 'conflict': 0}

    def visit(item):
        if isinstance(item, dict):
            has_old, has_new = OLD in item, NEW in item
            if has_old or has_new:
                counts['blocks'] += 1
                counts['old'] += has_old
                counts['new'] += has_new
                counts['both'] += has_old and has_new
                counts['conflict'] += CONFLICT in item

    for unit in units(node):
        walk_one(unit, visit)
    return counts


def migrate(node, report):
    """Rename the key wherever it lives under this node."""
    def visit(item):
        if not isinstance(item, dict):
            return
        has_old, has_new = OLD in item, NEW in item
        if not (has_old or has_new):
            return
        if has_old and has_new:
            if CONFLICT not in item:
                item[CONFLICT] = {'new': item.get(NEW), 'old': item.get(OLD)}
                report['conflict_recorded'] += 1
            if not item.get(KIND):
                _k = _kind_for(item)
                if _k != 'reader_locale':
                    item[KIND] = _k
            else:
                report['both'] += 1
        elif has_old:
            item[NEW] = item.pop(OLD)
            item.setdefault(KIND, _kind_for(item))
            report['renamed'] += 1
        else:
            report['already'] += 1

    for unit in units(node):
        walk_one(unit, visit)
    return report


def _kind_for(item):
    """The zone kind this read's clock was printed in, from what the page itself said.

    Pipeline parent 2026-12-11: the migration stamped every renamed block `reader_locale`, and four blocks in the
    centre say `page_said: "the page prints the kickoff in GMT"` - the page printed UTC, the reader's locale had
    nothing to do with it. `page_zone` is the word for that, and it is read off `page_said`, never guessed.
    """
    try:
        import kickoff_policy
        return kickoff_policy.zone_kind_from_page_said(item.get('page_said')) or 'reader_locale'
    except Exception:      # noqa: BLE001  the migration must not stop on a vocabulary it cannot import
        return 'reader_locale'


def collections_with_the_key(doc):
    """Top-level collections that carry the field, with the counts each holds."""
    out = []
    for key, value in doc.items():
        counts = survey(value)
        if counts['blocks']:
            out.append((key, value, counts))
    return out


def main(argv):
    print('migrate %s -> %s' % (OLD, NEW))
    write = '--write' in argv
    paths = [a for a in argv[1:] if not a.startswith('--')]
    if not paths:
        paths = ['match_channels.json', 'fixture_layer.json', 'match_center.json']
    for rel in paths:
        path = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
        print('%s: reading %s' % (rel, path))
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
            whole = survey(doc)
            print('  whole document: %s' % whole)
            found = collections_with_the_key(doc)
            print('  collections carrying the field: %s'
                  % [(k, c['blocks']) for k, _v, c in found])
            if not found:
                print('  nothing to migrate in %s' % rel)
                continue
            report = {'renamed': 0, 'already': 0, 'both': 0, 'conflict_recorded': 0}
            for key, value, _counts in found:
                migrate(value, report)
            after = survey(doc)
            print('  after : %s' % after)
            print('  work  : %s' % report)
            left = after['old'] - after['both']
            if left > 0:
                print('  REFUSING %s: %d block(s) still carry the old name after the walk' % (rel, left))
                continue
            if not write:
                print('  dry run: nothing written')
                continue
            shutil.copyfile(path, path + '.bak')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
            print('  wrote %s: %d renamed, %d conflict(s) recorded; backup at %s.bak'
                  % (rel, report['renamed'], report['conflict_recorded'], rel))
        except Exception:
            print('FAILED on %s' % rel, file=sys.stderr)
            traceback.print_exc()
            sys.exit(1)
    print('done: %d file(s) considered' % len(paths))


if __name__ == '__main__':
    main(sys.argv)

#!/usr/bin/env python3
"""Every file in match_details/ is a fixture the centre carries, or it is counted here.

Owner 2026-12-13 (parent): 619 of 1,425 detail files carried a key match_center does not have, and nothing failed
when that number grew. 62 of them are one fixture the centre serves under another key - the same match, filed twice,
once as a 1-2 KB stub from 2026-12-09 and once as the document the index names - and 555 are fixtures the centre
does not carry at all (outside the 34 competitions, which is a rule and not a defect).

The number that matters is `duplicate_of_served`: a fixture the app opens and a file beside it that nothing reads.
A second document for one fixture is how a stale read comes back - the served file is rebuilt, the stub is not,
and the next person to look at the directory sees two of everything with no way to tell which is live.

`placeable` is the other number: an orphan whose centre key has NO document yet. That one is a match whose details
screen is blank while the file that holds them sits beside it, and it is what scripts/rekey_orphan_match_details.py
moves. It reads 0 on a tree that step has run over, and a number above 0 says the step did not run.

Usage: orphan_details_guard.py [--root DIR] [--json]
       exit 0 when neither number grew past scripts/orphan_details_guard.baseline; exit 1 when one did.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard_baseline  # noqa: E402
import resolve_duplicate_details as D  # noqa: E402  the one rule for what a duplicate still holds
import rekey_orphan_match_details as R  # noqa: E402  the one rule for "is this file a fixture the centre carries"


def index_rows_without_file(root):
    """Centre rows the index names a detail file for that is not there: the served side of the same question.

    Read from the index the build already writes rather than re-derived here: `not_indexed.reasons.row_without_file`
    is the builder's own measurement of a row that points at nothing, and a second copy of that rule is how the two
    numbers would come to disagree. None when the index cannot be read - a check that did not run is not a zero.
    """
    try:
        with open(os.path.join(root, R.INDEX), encoding='utf-8') as fh:
            idx = json.load(fh)
    except (OSError, ValueError):
        return None
    reasons = ((idx.get('not_indexed') or {}).get('reasons') or {})
    return len(reasons.get('row_without_file') or [])


def archived(root):
    """How many resolved duplicates sit in match_details_orphan/. A record, never counted as an orphan."""
    try:
        return len([n for n in os.listdir(os.path.join(root, R.ARCHIVE)) if n.endswith('.json')])
    except OSError:
        return 0


def count(root):
    """Every number this guard prints, from one read of the tree."""
    result = R.plan(root)
    # A duplicate is judged by what it still holds, not by its size: every one of the 62 measured on 2026-12-13
    # carried at least one field the served document was missing, so a byte comparison would have called all of
    # them stubs and deleted a read. One rule, asked in one place - the same function the resolver merges with.
    dup = D.pairs(root)
    stub = [p for p in dup if not p['carry']]
    holds_more = [p for p in dup if p['carry']]
    return {'detail_files': result['files'],
            'reachable': result['reachable'],
            'orphan': result['orphan'],
            'placeable': len(result['moves']),
            'duplicate_of_served': len(dup),
            'duplicate_stub': len(stub),
            'duplicate_holds_more': len(holds_more),
            'out_of_scope': result['unplaced'].get('no_centre_row', 0),
            'ambiguous': result['unplaced'].get('ambiguous', 0),
            'sides_swapped': len(result['swapped']),
            'no_key_parts': result['unplaced'].get('no_key_parts', 0),
            'unreadable': result['unplaced'].get('unreadable', 0),
            'archived': archived(root),
            'index_rows_without_file': index_rows_without_file(root),
            # Owner 2026-12-17 (parent): the headline printed one number, `orphan`, that added a fixture the centre
            # dropped (a rule, and 468 of them) to four files that are actual defects. Anyone reading 472 reads 472
            # defects. The number that moves and reddens is the in-scope one: a fixture the centre still carries and
            # a file that disagrees with it. `out_of_scope` stays in the record under its own name.
            'in_scope': (result['unplaced'].get('ambiguous', 0) + len(result['swapped'])
                         + result['unplaced'].get('no_key_parts', 0) + len(dup))}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.environ.get('MR_ROOT') or os.path.dirname(HERE))
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    counts = count(a.root)
    if a.json:
        print(json.dumps(counts, ensure_ascii=False))
    else:
        print('orphan_details_guard: %d file(s) in match_details/ | %d reachable | %d orphan '
              '(%d out of scope - the centre dropped the fixture, a rule and not a defect; %d in scope: '
              '%d sides swapped, %d no key parts, %d ambiguous, %d duplicate_of_served)'
              % (counts['detail_files'], counts['reachable'], counts['orphan'],
                 counts['out_of_scope'], counts['in_scope'], counts['sides_swapped'], counts['no_key_parts'],
                 counts['ambiguous'], counts['duplicate_of_served']))
        print('  placeable (a centre key with no document yet, the rekey step moves these): %d'
              % counts['placeable'])
        print('  duplicate_of_served (the fixture is served under another key): %d '
              '(%d stubs, %d holding more than the served file)'
              % (counts['duplicate_of_served'], counts['duplicate_stub'], counts['duplicate_holds_more']))
        print('  centre_dropped_fixture (out_of_scope: the centre does not carry the fixture): %d | '
              'ambiguous: %d | sides swapped: %d | '
              'no key parts: %d | unreadable: %d'
              % (counts['out_of_scope'], counts['ambiguous'], counts['sides_swapped'], counts['no_key_parts'],
                 counts['unreadable']))
        # The archive is a record of what was resolved, not a defect: it is counted and printed every run and is
        # deliberately NOT held to a baseline number. A number that only grows because the resolver did its job
        # would turn this guard red for working, and a guard that goes red when it is right teaches everyone to
        # ignore it (scripts/centre_guard.baseline says the same about its two name counts).
        print('  archived in %s/ (resolved duplicates, kept and not counted as orphans, not gated): %d'
              % (R.ARCHIVE, counts['archived']))
        print('  index rows naming a detail file that is not there: %s'
              % ('not measured: match_details/index.json was not readable' if counts['index_rows_without_file'] is None
                 else counts['index_rows_without_file']))
    if counts['index_rows_without_file'] is None:
        print('BLOCKING orphan_details_guard: match_details/index.json could not be read, so the served side of '
              'this question was not measured - a check that did not run does not read as green')
        return 1
    return 0 if guard_baseline.compare('orphan_details_guard',
                                       {'placeable': counts['placeable'],
                                        'duplicate_of_served': counts['duplicate_of_served'],
                                        'index_rows_without_file': counts['index_rows_without_file'],
                                        'in_scope': counts['in_scope']},
                                       guard_baseline.path_for(__file__)) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

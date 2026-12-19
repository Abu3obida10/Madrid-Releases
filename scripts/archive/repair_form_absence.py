#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Stamp `absent.form` on every published row that is short a form block, without waiting for its next rebuild.

The reason was written only when the whole block was missing, so 117 published rows
carried form for one side only and no `absent.form` at all - an empty half with no state, which a reader cannot
tell from a branch nobody covers. The build now names the missing side (`no_block_for_home_side`,
`no_block_for_away_side`, `no_block_for_both_sides`), but a row it does not rebuild this cycle keeps the file it
already published: on the tree at 9bbe56fc one cycle stamped 45 of the 117 and left 72 for their next rebuild.

This pass closes the rest from the published files alone - the missing side is a fact about the row, not about a
read - and touches nothing else. A row whose form arrives later has the reason dropped by the same rule.

Usage: repair_form_absence.py [--write] [--quiet]
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import build_match_details_feed as B  # noqa: E402

ROOT = os.path.dirname(HERE)
DETAILS = os.path.join(ROOT, 'match_details')


def main(argv):
    write = '--write' in argv
    quiet = '--quiet' in argv
    changed = 0
    stamped = 0
    cleared = 0
    files = 0
    for path in sorted(glob.glob(os.path.join(DETAILS, '*.json'))):
        if path.endswith('index.json'):
            continue
        files += 1
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        before = json.dumps(doc.get('absent'), sort_keys=True, ensure_ascii=False)
        was = (doc.get('absent') or {}).get('form')
        B.apply_form_absence(doc)
        after = json.dumps(doc.get('absent'), sort_keys=True, ensure_ascii=False)
        if before == after:
            continue
        changed += 1
        if was and not (doc.get('absent') or {}).get('form'):
            cleared += 1
        else:
            stamped += 1
        if write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
    head = 'WRITTEN' if write else 'DRY RUN'
    print('%s: %d file(s) changed of %d | rows stamped with the missing side %d | reasons dropped for a '
          'complete block %d' % (head, changed, files, stamped, cleared))
    if not quiet and not write:
        print('dry run: nothing written')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

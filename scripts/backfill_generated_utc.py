#!/usr/bin/env python3
"""Give every file the app reads a `generated_utc`, taken from the stamp the file already carries.

Owner 2026-12-13 (parent 03:53Z): the field is now written by every writer, but a file whose lane does not run for days
would sit there without it and the guard would keep saying the same number - which is not a fix. So the files that are
already published take the field once, from their own `updated_at` (or `generated_at`), which is the instant they were
generated. Nothing is invented: a file that carries no stamp of its own is reported and left alone, because a made-up
time on a published file is worse than a missing one.

    backfill_generated_utc.py            # report only
    backfill_generated_utc.py --write    # write the field where the file already says when it was generated
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stamp_fields import GENERATED_FIELD  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_READERS = os.path.join(ROOT, 'data', 'app_readers.json')
SEARCH = ('', 'data', 'pipeline', 'match_details')
# 2026-12-18 (parent 09:10 Cairo): a copy of the definition, short by four names. Imported: the file this picks a
# stamp for can carry any of them, and a copy that knows four answers "this file has no stamp" for the rest.
from stamp_fields import STAMP_FIELDS as SOURCES  # noqa: E402
STAMP = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$')


def _path(name):
    for d in SEARCH:
        p = os.path.join(ROOT, d, name)
        if os.path.exists(p):
            return p
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    readers = json.load(open(APP_READERS, encoding='utf-8'))
    names = sorted(n for n in readers if not n.startswith('_') and n.endswith('.json'))
    wrote, had, no_stamp = 0, 0, []
    for name in names:
        p = _path(name)
        if p is None:
            continue
        doc = json.load(open(p, encoding='utf-8'))
        if not isinstance(doc, dict):
            continue
        existing = doc.get(GENERATED_FIELD)
        if existing:
            if isinstance(existing, str) and '.' in existing and existing.endswith('Z'):
                # the millisecond form is the same instant; the app reads one shape and the guard refuses the other
                if a.write:
                    doc[GENERATED_FIELD] = existing.split('.', 1)[0] + 'Z'
                    with open(p, 'w', encoding='utf-8') as fh:
                        json.dump(doc, fh, ensure_ascii=False, indent=1)
                        fh.write('\n')
                    wrote += 1
                    print('  %-28s %s (millisecond form, truncated to the same instant)'
                          % (name, doc[GENERATED_FIELD]))
                else:
                    print('  %-28s %s (millisecond form)' % (name, existing))
            else:
                had += 1
            continue
        taken = next((doc[k] for k in SOURCES if isinstance(doc.get(k), str) and STAMP.match(doc[k])), None)
        if not taken:
            no_stamp.append(name)
            continue
        if a.write:
            doc[GENERATED_FIELD] = taken.split('#', 1)[0]
            with open(p, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
        wrote += 1
        print('  %-28s %s (from the file\'s own stamp)' % (name, taken.split('#', 1)[0]))
    print('app files looked at: %d | already carried it: %d | %s: %d | no stamp of its own: %d'
          % (len(names), had, 'wrote' if a.write else 'would write', wrote, len(no_stamp)))
    for name in no_stamp:
        print('  ! %s carries no stamp at all, so there is nothing to take the time from' % name)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Every file the app reads carries `generated_utc`, the one name it measures a file's age by.

Owner 2026-12-13 (parent 03:51Z): `match_center.json` carried `updated_at` alone while the files beside it carried
`generated_utc`, so the file the app draws first had no clock it knew how to read - and a screen that cannot tell a
fresh file from a stale one either hides news or shows an old match as current.

The list is `data/app_readers.json`, written by hand from the launcher's own source: this guard cannot read Kotlin, so
that file is the bridge. A file named there is judged here; a file named there that does not exist is a different
defect and is reported as missing rather than as a missing stamp.

    check_generated_utc.py            # report, exit 0
    check_generated_utc.py --enforce  # exit 1 when a file the app reads has no usable generated_utc
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_READERS = os.path.join(ROOT, 'data', 'app_readers.json')
SEARCH = ('', 'data', 'pipeline', 'match_details')
# One shape, and the guard refuses the other (owner 2026-12-13 03:53Z). A guard that accepts two shapes and prints
# "the one to normalise next" is the same kind of guard that says "not a defect" - it reports a divergence it could
# have refused. `live_from_lane.py` wrote the millisecond form; it writes the plain instant now.
STAMP = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
MILLIS = re.compile(r'\.\d+Z$')


def _path(name):
    for d in SEARCH:
        p = os.path.join(ROOT, d, name)
        if os.path.exists(p):
            return p
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--enforce', action='store_true')
    a = ap.parse_args(argv)
    try:
        readers = json.load(open(APP_READERS, encoding='utf-8'))
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::app readers unreadable: %s (%s) - no file is judged this run' % (APP_READERS, e))
        return 3
    names = sorted(n for n in readers if not n.startswith('_') and n.endswith('.json'))
    missing_file, missing_stamp, bad_shape, ok, millis = [], [], [], 0, []
    for name in names:
        p = _path(name)
        if p is None:
            missing_file.append(name)
            continue
        try:
            doc = json.load(open(p, encoding='utf-8'))
        except (OSError, ValueError) as e:
            bad_shape.append('%s (%s)' % (name, e))
            continue
        value = doc.get('generated_utc') if isinstance(doc, dict) else None
        if value is None:
            missing_stamp.append(name)
        elif not isinstance(value, str) or not STAMP.match(value):
            bad_shape.append('%s (%r)' % (name, value))
        else:
            ok += 1
            if MILLIS.search(value):
                millis.append(name)
    print('app files looked at: %d | with generated_utc: %d | missing the stamp: %d | not a time: %d | '
          'file absent: %d' % (len(names), ok, len(missing_stamp), len(bad_shape), len(missing_file)))
    for name in missing_stamp:
        print('::error::%s is read by the app and carries no generated_utc, so the screen cannot measure its age'
              % name)
    for item in bad_shape:
        print('::error::generated_utc is not an instant: %s' % item)
    if millis:
        print('  millisecond form (accepted, and the one to normalise next): %s' % ', '.join(millis))
    for name in missing_file:
        print('  ? %s is named by the app and is not in the tree' % name)
    if a.enforce and (missing_stamp or bad_shape):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

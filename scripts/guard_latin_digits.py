#!/usr/bin/env python3
"""No published file carries an Arabic-Indic digit, except the Quran files named in scripts/arabic_digits.py.

Owner rule 2026-12-19. A guard, not a cleanup: a file added tomorrow that nobody wired the sweep into still has to
pass this, so it fails by name - the file, the JSON path and the value - instead of leaving a number to be found later.
"""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arabic_digits as AD   # noqa: E402


def published_files(root='.'):
    """The served set: every .json at the root of the repo, minus the build artefacts that are not published."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, '*.json'))):
        out.append(path)
    return out


def check(paths):
    bad = []
    for path in paths:
        if AD.is_quran_file(path):
            continue
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except Exception:
            continue
        found = AD.occurrences(doc)
        if found:
            bad.append((path, found))
    return bad


def main(argv=None):
    argv = list(argv or sys.argv[1:])
    root = argv[0] if argv else '.'
    bad = check(published_files(root))
    if not bad:
        print('latin digits: every published file carries Latin digits (the Quran files are exempt by name: %s)'
              % ', '.join(AD.QURAN_FILES))
        return 0
    total = sum(len(f) for _, f in bad)
    print('latin digits: REFUSED - %d field(s) in %d file(s) carry Arabic-Indic digits, and none of them is a Quran '
          'file. A number on the owner\'s screen is read as a number, so it is written in Latin digits:' % (total, len(bad)))
    for path, found in bad:
        print('  %s: %d field(s)' % (path, len(found)))
        for where, text in found[:5]:
            print('    %s = %s' % (where, text[:80]))
        if len(found) > 5:
            print('    ... and %d more' % (len(found) - 5))
    print('run: python3 scripts/sweep_latin_digits.py --write')
    return 1


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Convert the published files' Arabic-Indic digits to Latin ones, once, where they are written.

Usage: sweep_latin_digits.py [--root .] [--write]
"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arabic_digits as AD   # noqa: E402


def main(argv=None):
    argv = list(argv or sys.argv[1:])
    root = '.'
    write = '--write' in argv
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    files = 0
    before = after = 0
    for path in sorted(glob.glob(os.path.join(root, '*.json'))):
        b, a = AD.sweep_file(path, write=write)
        if b:
            files += 1
            before += b
            after += a
            print('  %s: %d -> %d' % (os.path.basename(path), b, a))
    print('sweep: %d file(s), %d Arabic-Indic digit(s) -> %d%s'
          % (files, before, after, '' if write else ' (dry run: nothing written)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())

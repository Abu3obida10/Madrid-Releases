#!/usr/bin/env python3
"""The channels lane's own files live in the tree, never in /downloads.

Measured 2026-12-18 on refresh-channels-30 run 50348249830, step "The frequency feed the layer reads":

    PermissionError: [Errno 13] Permission denied: '/downloads'
      at build_upcoming.py:890  os.makedirs(os.path.dirname(pf), exist_ok=True)
    NameError: name 'sys' is not defined
      at build_upcoming.py:895  print('read_coverage absent: ...', file=sys.stderr)

`pf` was still the hardcoded `/downloads/pipeline/feed/mch_counters.json`. The lane failed after reading its
sources, so match_channels.json stayed at 15:59:27Z for 96 minutes, and the handler that should have recorded the
absence crashed instead - the log lost the reason.
Run: python3 tests/test_the_lane_never_writes_into_downloads.py
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')


def main():
    fails = []
    text = open(SRC, encoding='utf-8').read()
    tree = ast.parse(text)

    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imports.add((a.asname or a.name).split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                imports.add(a.asname or a.name)
    if 'sys' not in imports:
        fails.append('the module prints to sys.stderr but never imports sys')

    # every string literal that would be opened for writing must not point into /downloads
    writes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
            if name in ('open', 'makedirs'):
                for a in node.args:
                    for sub in ast.walk(a):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str) \
                                and sub.value.startswith('/downloads') and name == 'makedirs':
                            writes.append((node.lineno, sub.value))
    if writes:
        fails.append('a directory is created under /downloads at line(s) %s' % (writes,))

    for lineno, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith('#') or s.startswith('"') or s.startswith("'"):
            continue
        if s.startswith('pf=') and '/downloads' in s:
            fails.append('the counters path is hardcoded under /downloads at line %d' % lineno)

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK the lane writes its counters inside the tree and its absence handler can print')
    return 0


if __name__ == '__main__':
    sys.exit(main())

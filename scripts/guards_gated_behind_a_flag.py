#!/usr/bin/env python3
"""Guards whose failure depends on a flag nothing passes: a guard switched off by not being switched on.

2026-12-11 (parent): check_every_lineup_file_is_indexed.py ended `if args.enforce and <problem>: return 1`, and
nothing in this repository passes --enforce to it. So it printed its own failure and returned success for its whole
life, and the run it was added to went green on a defect it had just named. That is not a guard that reports; it is
a guard that is off, and the flag reads like a deliberate setting.

A guard may not depend on an optional flag. What may be skipped is skipped with a written reason on the row, in a
data file, where a reader can see it - not by not switching the guard on.

This prints every script that gates its exit code on a flag, and whether anything in this repository ever passes
that flag to that script. The number is `guards_gated_behind_an_unset_flag`, and it is the whole point: a report
mode that is only ever a report mode is a guard nobody is running.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = re.compile(r'if\s+args\.(enforce|strict|gate)\b')
DECLARED = re.compile(r"add_argument\(\s*['\"]--(enforce|strict|gate)['\"]")


def _texts():
    out = {}
    for sub in ('.github/workflows', 'scripts', 'tests', '.'):
        d = os.path.join(ROOT, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not (name.endswith('.py') or name.endswith('.yml') or name.endswith('.sh')):
                continue
            path = os.path.join(d, name)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding='utf-8', errors='replace') as fh:
                    out[os.path.relpath(path, ROOT)] = fh.read()
            except OSError:
                continue
    return out


def gated(scripts_dir=None, texts=None):
    """[{script, flag, invoked, invoked_with_flag}] for every guard whose exit code depends on a flag."""
    texts = texts if texts is not None else _texts()
    scripts_dir = scripts_dir or os.path.join(ROOT, 'scripts')
    out = []
    for name in sorted(os.listdir(scripts_dir)):
        if not name.endswith('.py'):
            continue
        path = os.path.join(scripts_dir, name)
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                src = fh.read()
        except OSError:
            continue
        # the docstring of this very script quotes the pattern it looks for, and a guard that counts itself is a
        # guard nobody believes: the search runs on the code with the docstrings taken out.
        code = re.sub(r'""".*?"""', '', src, flags=re.S)
        flags = set(GATE.findall(code)) | set(DECLARED.findall(code))
        flags &= set(GATE.findall(code))
        if not flags:
            continue
        for flag in sorted(flags):
            invoked = with_flag = 0
            for rel, text in texts.items():
                if rel.endswith(name):
                    continue
                lines = text.splitlines()
                for i, line in enumerate(lines):
                    if name not in line:
                        continue
                    invoked += 1
                    # the flag can sit on the invocation line or on one of the next two (a YAML list, a wrapped call)
                    block = '\n'.join(lines[i:i + 3])
                    if '--' + flag in block:
                        with_flag += 1
            out.append({'script': name, 'flag': '--' + flag, 'invoked': invoked,
                        'invoked_with_flag': with_flag})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    rows = gated()
    off = [r for r in rows if not r['invoked_with_flag']]
    if args.json:
        print(json.dumps({'rows_looked_at': len(rows), 'gated': rows, 'off': off,
                          'guards_gated_behind_an_unset_flag': len(off)}, ensure_ascii=False, indent=1))
        return 0
    print('guards_gated_behind_an_unset_flag %d (of %d guard(s) that gate on a flag, %d looked at)'
          % (len(off), len(rows), len(rows)))
    for r in off:
        print('  OFF %s: %s is never passed to it (%d invocation(s), 0 with the flag)'
              % (r['script'], r['flag'], r['invoked']))
    for r in rows:
        if r['invoked_with_flag']:
            print('  ok  %s: %s passed on %d invocation(s)' % (r['script'], r['flag'], r['invoked_with_flag']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

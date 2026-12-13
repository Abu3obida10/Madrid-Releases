#!/usr/bin/env python3
"""`cmd | tail; echo $?` reads tail's exit code, not cmd's.

2026-12-13 (parent): a working guard was reported as switched off because it was measured as
`python3 scripts/check_every_lineup_file_is_indexed.py | tail -15; echo exit=$?` - the pipe handed back tail's
status, which is always 0, so a guard that exits 1 looked like a guard that exits 0. The measurement was wrong, not
the guard. CI reads the script's own exit code and was right all along.

So: a `$?` that sits after a pipe on the same shell line is not the exit code of the command that ran the work. This
finds those lines in the workflows and in shell scripts, names the file and the line, and exits 1.

It is a small guard on purpose: it only has to catch one shape, and it must never fire on `||` or on a `$?` that is
the last thing before the pipe.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUESTION = re.compile(r'\$\?')


def _shell_files(root=None):
    root = root or ROOT
    out = []
    wf = os.path.join(root, '.github', 'workflows')
    if os.path.isdir(wf):
        for name in sorted(os.listdir(wf)):
            if name.endswith('.yml') or name.endswith('.yaml'):
                out.append(os.path.join(wf, name))
    for sub in ('scripts', 'tools', '.'):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.endswith('.sh'):
                out.append(os.path.join(d, name))
    return out


def offending_line(line):
    """The reason this line is wrong, or None.

    A `$?` after a pipe reads the pipe's last command. `||` is a logical or, not a pipe, and `a | b` with no `$?`
    after the pipe is fine.
    """
    stripped = line.strip()
    if not stripped or stripped.startswith('#'):
        return None
    m = QUESTION.search(stripped)
    if not m:
        return None
    head = stripped[:m.start()]
    # ignore || (logical or) by blanking it out before looking for a pipe
    head = head.replace('||', '  ')
    if '|' not in head:
        return None
    return 'the `$?` after a pipe reads the exit code of the last command in the pipe, not of the work'


def scan(paths):
    out = []
    for path in paths:
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            why = offending_line(line)
            if why:
                out.append({'file': os.path.relpath(path, ROOT), 'line': i, 'why': why,
                            'text': line.strip()[:160]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--root', default=None)
    args = ap.parse_args(argv)
    files = _shell_files(args.root)
    rows = scan(files)
    if args.json:
        print(json.dumps({'files_looked_at': len(files), 'exit_after_pipe': len(rows), 'rows': rows},
                         ensure_ascii=False, indent=1))
        return 1 if rows else 0
    print('exit_after_pipe %d (of %d shell file(s) looked at)' % (len(rows), len(files)))
    for r in rows:
        print('  %s:%d  %s' % (r['file'], r['line'], r['why']))
        print('      %s' % r['text'])
    return 1 if rows else 0


if __name__ == '__main__':
    sys.exit(main())

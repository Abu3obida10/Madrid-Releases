#!/usr/bin/env python3
"""A line that leaves a workflow has to be declared.

Owner via main 2026-12-18 09:11 EET, after a merge of mine wrote .github/workflows/refresh-match-details.yml and
guards.yml from a base that did not carry two lines the centre lane had added at 06:55Z. The lines went out with the
commit, the details cycle ran without them at 07:04Z and the 124 ban markers the centre had cleared came back. The
loss looked like an ordinary edit: nothing in the diff said "I am deleting someone else's work".

So the push compares every workflow file with the base and refuses when a line that the base carries is gone from
this tree, unless the commit message names it:

    removed: .github/workflows/guards.yml: python3 scripts/guard_no_marker_for_a_rule_that_is_gone.py
    removed-file: .github/workflows/old-lane.yml

A declaration may quote only the start of the line; the guard matches on the stripped text. Blank lines and lines
that only hold a comment are still compared - a removed comment is a removed explanation - but a declaration for a
comment is cheap to write, which is the point: the author has to have looked.

Exit 0 when every removed line is declared or nothing was removed, 1 when something is not, 2 when the base cannot be
read (a guard that cannot read its input says so and lets the push continue; push.sh reads 2 as WARN).
"""
import argparse
import io
import os
import subprocess
import sys

WORKFLOWS = os.path.join('.github', 'workflows')


def files_at(base):
    out = subprocess.run(['git', 'ls-tree', '-r', '--name-only', base, '--', WORKFLOWS],
                         capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return [p for p in out.stdout.split('\n') if p.strip().endswith(('.yml', '.yaml'))]


def lines_of(path):
    if not os.path.exists(path):
        return None
    return io.open(path, encoding='utf-8').read().split('\n')


def base_lines(base, path):
    out = subprocess.run(['git', 'show', '%s:%s' % (base, path)], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return out.stdout.split('\n')


def message_of():
    out = subprocess.run(['git', 'log', '-1', '--format=%B'], capture_output=True, text=True)
    return out.stdout if out.returncode == 0 else ''


def declared(message, path, line):
    text = line.strip()
    if not text:
        return True
    for raw in message.split('\n'):
        m = raw.strip()
        if m.startswith('removed-file:') and m.split(':', 1)[1].strip() == path:
            return True
        if not m.startswith('removed:'):
            continue
        rest = m.split(':', 1)[1].strip()
        if ':' in rest:
            head, tail = rest.split(':', 1)
            if head.strip() != path:
                continue
            tail = tail.strip()
        else:
            tail = rest
        if tail and (text == tail or text.startswith(tail)):
            return True
    return False


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='origin/main')
    a = ap.parse_args(argv)

    base_files = files_at(a.base)
    if base_files is None:
        print('workflow guard: WARN - cannot read %s, nothing compared' % a.base)
        return 2
    message = message_of()
    missing = []
    for path in base_files:
        old = base_lines(a.base, path)
        new = lines_of(path)
        if new is None:
            if not declared(message, path, ''):
                missing.append((path, '(the whole file)', 'file removed'))
            continue
        pool = list(new)
        for line in old:
            if line in pool:
                pool.remove(line)
                continue
            if not declared(message, path, line):
                missing.append((path, line, 'line removed'))
    if missing:
        print('workflow guard: REFUSED - %d line(s) leave a workflow and the commit message does not declare them:'
              % len(missing))
        for path, line, why in missing[:40]:
            print('  %s: %s' % (path, (line.strip() or '(blank line)')[:160]))
        print('  Declare each one in the commit message as `removed: <path>: <line>` (or `removed-file: <path>`),')
        print('  or put the line back. A workflow edited from a base older than origin/main deletes work silently.')
        return 1
    print('workflow guard: no workflow line leaves this commit undeclared (%d file(s) compared)' % len(base_files))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

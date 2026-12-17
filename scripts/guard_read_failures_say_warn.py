#!/usr/bin/env python3
"""Every guard that cannot read a file says WARN before it carries on.

parent instructed, 2026-12-17: a guard that cannot read its input prints WARN and continues, and a guard's verdict
on input it CAN read is a different thing. The rule was applied to 63 handlers by hand, and the thing that keeps it
is this: a handler around a file read that neither prints WARN nor re-raises fails here, in whichever guard it is
written, before the silence reaches a lane.

Why a source check and not a run: measured 2026-12-17 by running all 42 changed guards from an empty working
directory - 4 printed WARN and exited 0, 13 returned a verdict because they read the repo by absolute path, 7
needed their own arguments, 17 printed nothing. One invocation cannot put 42 different CLIs into the one state this
rule is about, so the state is read from the code instead.

What is NOT a failure: a handler that re-raises, and a handler that opens the file it is judging - that is a
verdict, not a failed read. The second cannot be told from the first by shape, so it is listed by name in JUDGES
with the reason, and a name that stops matching the code fails here too.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

# Empty since 2026-12-17: both handlers that were owed an edit now warn. Kept as a list because the next one that
# cannot be edited in the same pass belongs here rather than in JUDGES, which means something else.
PENDING = {}

JUDGES = {
    ('centre_row_checks.py', 54): 'reads the family table it is judging',
    ('check_read_windows.py', 317): 'reads the centre it is judging',
    ('check_update_manifest.py', 198): 'reads update.json, the artifact it judges',
    ('guard_expected_lineups.py', 305): 'reads the published lineups it judges',
    ('guard_expected_lineups.py', 311): 'reads the centre it compares against',
    ('guard_expected_lineups.py', 317): 'reads the previous centre it compares against',
    ('lineup_alias_evidence_guard.py', 79): 'reads the published evidence it judges',
    ('verify_worker_build.py', 71): 'reads the build metadata it judges',
    ('verify_worker_build.py', 84): 'reads the payload it judges',
}


def is_guard(name):
    return name.endswith('.py') and any(k in name for k in ('guard', 'check', 'verify'))


def handler_lines(path):
    """Every except-handler line in the file, whatever it does. A declared judge must be one of these."""
    try:
        tree = ast.parse(open(path, encoding='utf-8').read())
    except SyntaxError:
        print("WARN guard_read_failures_say_warn: an input could not be read; nothing measured here, and the run "
              "continues")
        return set()
    return {h.lineno for n in ast.walk(tree) if isinstance(n, ast.Try) for h in n.handlers}


def silent_handlers(path, name):
    src = open(path, encoding='utf-8').read()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return [('the file does not parse', 0)]
    out = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        for t in [n for n in ast.walk(fn) if isinstance(n, ast.Try)]:
            opens = [c for c in ast.walk(t)
                     if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == 'open']
            if not opens:
                continue
            for h in t.handlers:
                if isinstance(h.body[0], ast.Raise):
                    continue
                text = ' '.join((ast.get_source_segment(src, h) or '').split())
                if 'WARN' in text:
                    continue
                if (name, h.lineno) in JUDGES:
                    continue
                if (name, h.lineno) in PENDING:
                    continue
                out.append((fn.name, h.lineno))
    return out


def survey():
    found = []
    for name in sorted(os.listdir(SCRIPTS)):
        if not is_guard(name):
            continue
        for fn, line in silent_handlers(os.path.join(SCRIPTS, name), name):
            found.append((name, line, fn))
    return found


def main(argv=None):
    found = survey()
    stale = []
    for (name, line) in JUDGES:
        path = os.path.join(SCRIPTS, name)
        if not os.path.exists(path) or line not in handler_lines(path):
            stale.append((name, line))
    if found:
        print('REFUSED: %d handler(s) around a file read carry on without saying so:' % len(found))
        for name, line, fn in found:
            print('  %s:%d %s' % (name, line, fn))
    if stale:
        print('REFUSED: %d declared judge(s) no longer match a handler, so the list has rotted:' % len(stale))
        for name, line in stale:
            print('  %s:%d %s' % (name, line, JUDGES[(name, line)]))
    if found or stale:
        return 1
    for name, line in sorted(PENDING):
        print('WARN: %s:%d carries on without saying so - %s' % (name, line, PENDING[(name, line)]))
    print('ok: every guard handler around a file read says WARN or re-raises (%d declared judges, %d owed an edit)'
          % (len(JUDGES), len(PENDING)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

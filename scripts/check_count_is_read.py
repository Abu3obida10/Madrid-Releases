#!/usr/bin/env python3
"""A `check()` that returns a count and has no reader that fails is a guard that is off.

2026-12-13 (parent): `derived_fields.check()` returned `len(rows)`; `build_match_center` stored it in
`summary['derived_stuck']` and wrote the file anyway. The guard printed `::error::` on every build for as long as
it existed and nothing ever stopped, so the red became part of the log. That is not one bad script, it is a shape:
a function hands back a number and the caller treats it as data.

So this guard finds every `check*()` in `scripts/` that returns a count (`return len(...)` or `return <int>`) and
asks where the number is read. A count is read when it is assigned inside a function that later stops
(`return 1`, `sys.exit`, `raise`, `SystemExit`), when the function hands it straight to the exit code, or when the
registry names the reader that stops on it. A count with no such reader is a count nobody acts on, and it fails
here - including a new one nobody recorded, so the eighth is caught by a rule instead of by a person noticing.

`guards_gated_behind_a_flag.py` catches the neighbouring shape (a guard switched off by a flag nothing passes). It
cannot see this one: there is no flag, the call runs every time, and only its result is dropped.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = os.path.basename(__file__)

# Readers a person named, for the counts the shapes above cannot see: (module, function, reader module, reader
# function, why). The reader must exist and must stop on the number.
REGISTRY = [
    # 2026-12-13 (parent 21:37 Cairo): `derived_fields.check` left this registry because it no longer returns a
    # count - it returns the rows, and the caller acts per row (`mark`, `stop_on_new`, `record`). A count was the
    # reason a known backlog and a new defect read the same: 40 values stopped 766 sound rows.
    ('guard_commentator_attempts', 'check', 'guard_commentator_attempts', '__main__',
     'main returns the count and the module exits with it'),
]

COUNT_RETURN = re.compile(r'^\s+return\s+(len\(|-?\d+\s*$)')
DICT_RETURN = re.compile(r'^\s+return\s*\{')
DEF = re.compile(r'^def\s+(\w+)\s*\(')
STOP = re.compile(r'\breturn 1\b|\bsys\.exit\b|\braise\b|SystemExit|\breturn -1\b')


def _lines(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read().splitlines()
    except OSError:
        if path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(path)
            print("WARN check_count_is_read: an input could not be read; nothing measured here, and the run continues")
        return []


def _functions(lines):
    """[(name, start, end)] for the top-level defs in a file."""
    out, cur = [], None
    for i, line in enumerate(lines):
        m = DEF.match(line)
        if m:
            if cur:
                out.append((cur[0], cur[1], i))
            cur = (m.group(1), i)
    if cur:
        out.append((cur[0], cur[1], len(lines)))
    return out


def count_checks(directory=HERE):
    """[(module, function)] for every top-level check*() that returns a count and not a dict."""
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.py') or name == SELF:
            continue
        lines = _lines(os.path.join(directory, name))
        for fn, a, b in _functions(lines):
            if not fn.startswith('check'):
                continue
            body = lines[a:b]
            if any(COUNT_RETURN.match(l) for l in body) and not any(DICT_RETURN.match(l) for l in body):
                out.append((name[:-3], fn))
    return out


def read_by_shape(module, function, directory=HERE):
    """Where the count is read by shape: (file, line, how), or None."""
    own = re.compile(r'(?<![\w.])%s\s*\(' % re.escape(function))
    qualified = re.compile(r'\b%s\.%s\s*\(' % (re.escape(module), re.escape(function)))
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.py') or name == SELF:
            continue
        call = own if name[:-3] == module else qualified
        lines = _lines(os.path.join(directory, name))
        for fn, a, b in _functions(lines):
            body = lines[a:b]
            for k, line in enumerate(body):
                if not call.search(line) or 'def ' in line:
                    continue
                assigned = re.match(r'\s*[\w,\s\[\]\'"]+\s*=\s*' + call.pattern, line)
                handed = re.match(r'\s*return\s+' + call.pattern, line)
                if assigned and any(STOP.search(x) for x in body[k:]):
                    return (name, a + k + 1, '%s() reads it and stops' % fn)
                if handed and any(re.search(r'sys\.exit\s*\(\s*%s\s*\(' % re.escape(fn), x) for x in lines):
                    return (name, a + k + 1, '%s() hands it to sys.exit' % fn)
    return None


def read_by_registry(module, function, directory=HERE):
    """Where the count is read by a named reader: (file, line, how), or None."""
    for m, f, rm, rf, why in REGISTRY:
        if (m, f) != (module, function):
            continue
        lines = _lines(os.path.join(directory, rm + '.py'))
        if not lines:
            return None
        if rf == '__main__':
            if any(re.search(r'sys\.exit\s*\(\s*main\s*\(', x) for x in lines):
                return (rm + '.py', 0, why)
            return None
        called = False
        for name in sorted(os.listdir(directory)):
            if not name.endswith('.py') or name == SELF:
                continue
            pat = re.compile(r'(?<![\w.])(%s\.)?%s\s*\(' % (re.escape(rm), re.escape(rf)))
            if any(pat.search(x) for x in _lines(os.path.join(directory, name))
                   if not re.match(r'^\s*def\s', x)):
                called = True
                break
        if not called:
            return None
        for fn, a, b in _functions(lines):
            if fn == rf and any(STOP.search(x) for x in lines[a:b]):
                return (rm + '.py', a + 1, why + ' (and something calls it)')
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--directory', default=HERE)
    a = ap.parse_args(argv)
    if not REGISTRY:
        print('::error:: check_count_is_read: the registry is empty - a guard with no entries passes everything '
              'and looks green doing it')
        return 1
    if not count_checks(a.directory):
        print('::error:: check_count_is_read: no count-returning check() found - the guard is reading nothing, '
              'which is the failure it exists to catch')
        return 1
    found = count_checks(a.directory)
    problems, read = [], []
    for module, function in found:
        where = read_by_shape(module, function, a.directory) or read_by_registry(module, function, a.directory)
        if where:
            read.append((module, function, where))
        else:
            problems.append('%s.%s returns a count and nothing stops on it' % (module, function))
    if os.path.abspath(a.directory) == os.path.abspath(HERE):
        # the registry describes this repository's scripts/. A fixture directory is judged on the shapes alone,
        # or every fixture would fail on the real entries not being in it.
        for m, f, rm, rf, why in REGISTRY:
            if (m, f) not in found:
                problems.append('%s.%s is registered but no longer returns a count - the registry is stale' % (m, f))
            if not why.strip():
                problems.append('%s.%s is registered with no reason' % (m, f))
    print('check_count_is_read: %d count-returning check(s) found | %d read | %d unread'
          % (len(found), len(read), len(problems)))
    for module, function, (path, line, how) in read:
        print('  read  %-45s %s:%s (%s)' % ('%s.%s' % (module, function), path, line, how))
    for p in problems:
        print('::error:: check_count_is_read: %s' % p)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())

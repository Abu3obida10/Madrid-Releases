#!/usr/bin/env python3
"""A function that stops the build and is never called stops nothing.

2026-12-13 (parent): the pass that gives every empty stadium and referee cell a state was written inside
`build()` and then overwritten three times over by the passes that run in `main()` after it. 39 stadium rows and 58
referee rows reached the served file with no state at all, and no guard said anything, because the pass ran - it
just ran where its work was thrown away. The same shape kills a guard silently: remove the call and the function
stays, the tests still import it, and nothing fails.

So every function named `refuse_*`, `stop_*` or `raise_if_*` has to be called from somewhere in `scripts/`. A
refusal with no call site is a refusal that is off, and it fails here. The registry names the ones that stop the
BUILD rather than a value, with where they are called and what they stop, so the three that matter are visible and
a name in it that no longer exists in the code fails too.

`stop_*` is not always a refusal - `build_match_details_feed.py` uses `stop_reason` and `stop_names_only_losses`
about a stopped MATCH. That is why the rule is "called", not "raises": a name that reads like a refusal and is
called is fine, and the registry is where the ones that really stop the build are written down.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = os.path.basename(__file__)
NAME = re.compile(r'^def\s+((?:refuse_|stop_|raise_if_)\w*)\s*\(')

# (module, function, where it is called, what it stops)
REGISTRY = [
    ('pass_order', 'refuse_a_read_before_the_write', 'build_match_center.main', 'the write, when a pass read a field '
     'this build computes later'),
    ('derived_fields', 'stop_on_new', 'build_match_center.main', 'the write, when a derived value that outlived its '
     'stamp is one the record does not already know'),
    ('build_match_center', 'refuse_an_absence_that_contradicts_the_attempt_record', 'build_match_center.main',
     'the write, when an absence contradicts the read attempt recorded beside it'),
]


def _lines(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read().splitlines()
    except OSError:
        if path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(path)
            print("WARN check_a_refusal_is_called: an input could not be read; nothing measured here, and the run continues")
        return []


def refusals(directory=HERE):
    """[(module, function, line)] for every refusal-shaped def in the directory."""
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.py') or name == SELF:
            continue
        for i, line in enumerate(_lines(os.path.join(directory, name))):
            m = NAME.match(line)
            if m:
                out.append((name[:-3], m.group(1), i + 1))
    return out


def call_sites(module, function, directory=HERE):
    """Every place the function is called: bare inside its own module, qualified anywhere."""
    bare = re.compile(r'(?<![\w.])%s\s*\(' % re.escape(function))
    qualified = re.compile(r'\b%s\.%s\s*\(' % (re.escape(module), re.escape(function)))
    out = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.py') or name == SELF:
            continue
        call = bare if name[:-3] == module else qualified
        for i, line in enumerate(_lines(os.path.join(directory, name))):
            if re.match(r'^\s*def\s', line):
                continue
            if call.search(line):
                out.append('%s:%d' % (name, i + 1))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--directory', default=HERE)
    a = ap.parse_args(argv)
    found = refusals(a.directory)
    if not found:
        print('::error:: check_a_refusal_is_called: no refusal-shaped function found - the guard is reading '
              'nothing, which is the failure it exists to catch')
        return 1
    if not REGISTRY:
        print('::error:: check_a_refusal_is_called: the registry is empty - a guard with no entries passes '
              'everything and looks green doing it')
        return 1

    problems, called = [], []
    for module, function, line in found:
        sites = call_sites(module, function, a.directory)
        if sites:
            called.append((module, function, sites))
        else:
            problems.append('%s.%s (line %d) is named like a refusal and nothing calls it' % (module, function, line))

    known = {(m, f) for m, f, _, _ in REGISTRY}
    for module, function, where, what in REGISTRY:
        if not what.strip() or not where.strip():
            problems.append('%s.%s is registered with no call site or no reason' % (module, function))
        if (module, function) not in {(m, f) for m, f, _ in found}:
            problems.append('%s.%s is in the registry and no longer exists in scripts/ - the registry is stale'
                            % (module, function))
        elif (module, function) not in {(m, f) for m, f, _ in called}:
            problems.append('%s.%s is in the registry and has no call site' % (module, function))

    print('check_a_refusal_is_called: %d refusal-shaped function(s) | %d called | %d registered as build stoppers'
          % (len(found), len(called), len(known)))
    for module, function, sites in called:
        mark = 'STOPS THE BUILD' if (module, function) in known else 'called'
        print('  %-16s %-55s %s' % (mark, '%s.%s' % (module, function), sites[0]))
    for p in problems:
        print('::error:: check_a_refusal_is_called: %s' % p)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())

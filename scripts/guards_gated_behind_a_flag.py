#!/usr/bin/env python3
"""Guards whose failure depends on a flag nothing passes: a guard switched off by not being switched on.

2026-12-11 (parent): check_every_lineup_file_is_indexed.py ended `if args.enforce and <problem>: return 1`, and
nothing in this repository passes --enforce to it. So it printed its own failure and returned success for its whole
life, and the run it was added to went green on a defect it had just named. That is not a guard that reports; it is
a guard that is off, and the flag reads like a deliberate setting.

2026-12-13 (parent): this counter said `3 (of 3)` and was wrong in two ways. It looked for the read shape
`if args.enforce`, so a guard that reads its flag through a parameter - `compare(..., strict=a.strict)` in
field_set_guard.py - was invisible and never counted. And a script that declares `--enforce` and no longer reads it
at all is not a gate, it is a leftover flag; counting it as a gate inflates the number with a guard that is
actually running. Both are fixed here: a gate is a declared store_true flag on a gate name that the code reads
anywhere (`.enforce`, `.strict`, `.gate`), and a declared flag that nothing reads is reported as `dead`, not as off.

A guard may not depend on an optional flag. What may be skipped is skipped with a written reason on the row, in a
data file, where a reader can see it - not by not switching the guard on.

This exits 1 when any gate is never switched on. The number is `guards_gated_behind_an_unset_flag`, and it is the
whole point: a report mode that is only ever a report mode is a guard nobody is running.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_NAMES = ('enforce', 'strict', 'gate')
DECLARED = re.compile(r"add_argument\(\s*['\"]--(%s)['\"]" % '|'.join(GATE_NAMES))
DOCSTRING = re.compile(r'""".*?"""|\'\'\'.*?\'\'\'', re.S)
REPORT_MODES = os.path.join(ROOT, 'scripts', 'guards_report_modes.json')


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
                if path not in _WARNED_MISSING_INPUT:
                    _WARNED_MISSING_INPUT.add(path)
                    print("WARN guards_gated_behind_a_flag: an input could not be read; nothing measured here, and the run continues")
                continue
    return out


def _read(code, flag):
    """Is the flag actually read anywhere - args.x, a.x, opts.x, getattr(ns, 'x')?"""
    if re.search(r'\.%s\b' % flag, code):
        return True
    if re.search(r"""getattr\(\s*[\w.]+\s*,\s*['"]%s['"]""" % flag, code):
        return True
    return False


def gated(scripts_dir=None, texts=None):
    """[{script, flag, invoked, invoked_with_flag, kind}] for every script that declares a gate flag.

    kind is 'gate' when the code reads the flag (its exit code can depend on it) and 'dead' when it is declared and
    never read - a leftover flag, not a switch.
    """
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
            if path not in _WARNED_MISSING_INPUT:
                _WARNED_MISSING_INPUT.add(path)
                print("WARN guards_gated_behind_a_flag: an input could not be read; nothing measured here, and the run continues")
            continue
        # the docstring of this very script quotes the pattern it looks for, and a guard that counts itself is a
        # guard nobody believes: the search runs on the code with the docstrings taken out.
        code = DOCSTRING.sub('', src)
        declared = set(DECLARED.findall(code))
        if not declared:
            continue
        for flag in sorted(declared):
            kind = 'gate' if _read(code, flag) else 'dead'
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
                        'invoked_with_flag': with_flag, 'kind': kind})
    return out


def report_modes(path=None):
    """{(script, flag): row} - the gates that are off on purpose, with a reason and an expiry date."""
    path = path or REPORT_MODES
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        print("WARN guards_gated_behind_a_flag: an input could not be read; nothing measured here, and the run continues")
        return {}
    out = {}
    for row in doc.get('report_modes') or []:
        if row.get('script') and row.get('flag'):
            out[(row['script'], row['flag'])] = row
    return out


def classify(rows, modes=None, today=None):
    """Split the unset gates into report_mode (off with a written reason) and off (off with nothing).

    A row whose `expires` date has passed is not a report mode any more: it comes back as off, because a reason
    without a date is a debt that never comes due.
    """
    modes = modes if modes is not None else report_modes()
    today = today or datetime.date.today().isoformat()
    out = []
    for r in rows:
        if r['kind'] != 'gate' or r['invoked_with_flag']:
            continue
        m = modes.get((r['script'], r['flag']))
        if m and str(m.get('expires') or '') >= today:
            out.append(dict(r, kind='report_mode', reason=m.get('reason'), blocker=m.get('blocker'),
                            owner=m.get('owner'), expires=m.get('expires')))
        elif m:
            out.append(dict(r, kind='off', reason=m.get('reason'), expires=m.get('expires'),
                            expired=True))
        else:
            out.append(dict(r, kind='off'))
    return out


def _invoked_in_guards_yml(texts):
    """How many distinct scripts guards.yml names - the denominator the report is honest about."""
    names = set()
    for rel, text in texts.items():
        if not rel.endswith(os.path.join('workflows', 'guards.yml')):
            continue
        for line in text.splitlines():
            if line.strip().startswith('#'):
                continue
            m = re.search(r'(scripts/[\w./-]+\.py)', line)
            if m:
                names.add(m.group(1))
    return len(names)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    texts = _texts()
    rows = gated(texts=texts)
    gates = [r for r in rows if r['kind'] == 'gate']
    dead = [r for r in rows if r['kind'] == 'dead']
    unset = classify(rows)
    off = [r for r in unset if r['kind'] == 'off']
    modes = [r for r in unset if r['kind'] == 'report_mode']
    invoked = _invoked_in_guards_yml(texts)
    if args.json:
        print(json.dumps({'rows_looked_at': len(gates), 'invoked_in_guards_yml': invoked, 'gated': gates,
                          'dead_flags': dead, 'off': off, 'report_modes': modes,
                          'guards_gated_behind_an_unset_flag': len(off),
                          'guards_off_with_a_written_reason': len(modes)}, ensure_ascii=False, indent=1))
        return 1 if off else 0
    print('guards_gated_behind_an_unset_flag %d (of %d guard(s) that gate on a flag, %d script(s) invoked in '
          'guards.yml, %d looked at) - %d more are off with a written reason'
          % (len(off), len(gates), invoked, len(gates), len(modes)))
    for r in off:
        if r.get('expired'):
            print('  EXPIRED %s: %s was a report mode until %s and the date has passed - the reason no longer '
                  'covers it' % (r['script'], r['flag'], r['expires']))
        else:
            print('  OFF %s: %s is never passed to it (%d invocation(s), 0 with the flag)'
                  % (r['script'], r['flag'], r['invoked']))
    for r in modes:
        print('  report_mode %s: %s off on purpose until %s - %s'
              % (r['script'], r['flag'], r['expires'], r['reason']))
    for r in gates:
        if r['invoked_with_flag']:
            print('  ok  %s: %s passed on %d invocation(s)' % (r['script'], r['flag'], r['invoked_with_flag']))
    for r in dead:
        print('  dead %s: %s is declared and never read - a leftover flag, not a switch'
              % (r['script'], r['flag']))
    return 1 if off else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""A published coverage field never carries an exception string.

Measured 2026-12-18 on pipeline/channels_freq_feed.json (main): read_coverage held
"[Errno 2] No such file or directory: '/downloads/pipeline/feed/mch_counters.json'".
Run: python3 tests/test_read_coverage_says_absent_not_an_error.py
"""
import datetime
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')


def load():
    spec = importlib.util.spec_from_file_location('build_upcoming_under_test', MOD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    m = load()
    if not hasattr(m, 'coverage_absent'):
        print('FAIL coverage_absent is missing: the field would fall back to an exception string')
        return 1
    now = datetime.datetime(2026, 12, 18, 14, 0, 0)
    v = m.coverage_absent('mch_counters.json', FileNotFoundError(2, 'No such file'), now)
    fails = []
    if v.get('state') != 'absent':
        fails.append('state is %r, expected absent' % (v.get('state'),))
    if v.get('missing') != 'mch_counters.json':
        fails.append('missing is %r' % (v.get('missing'),))
    if v.get('because') != 'FileNotFoundError':
        fails.append('because is %r, expected the exception class' % (v.get('because'),))
    if v.get('at_utc') != '2026-12-18T14:00:00Z':
        fails.append('at_utc is %r' % (v.get('at_utc'),))
    for k, val in v.items():
        if isinstance(val, str) and ('Errno' in val or 'Traceback' in val or '/downloads/' in val):
            fails.append('field %s carries exception text: %r' % (k, val))
    if 'error' in v:
        fails.append('the old error key is still written')
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK absent, named, classed, timed, and no exception text in any field')
    return 0


if __name__ == '__main__':
    sys.exit(main())

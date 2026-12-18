#!/usr/bin/env python3
"""Every sources_read row carries a read time or a named reason there is none.

Measured 2026-12-18 on pipeline/channels_freq_feed.json (main): 7 of 10 rows carried read_at_utc:"".
Run: python3 tests/test_every_source_says_read_or_failed.py
"""
import datetime
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')


def main():
    spec = importlib.util.spec_from_file_location('build_upcoming_under_test', MOD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    now = datetime.datetime(2026, 12, 18, 14, 0, 0)
    fails = []
    for stamp in ('2026-12-18T13:15:40Z', ''):
        e = m.source_entry('https://example.invalid/x', stamp, 'what it is', now)
        has_time = bool(e.get('read_at_utc'))
        has_fail = isinstance(e.get('read_failed'), dict) and e['read_failed'].get('because')
        if not (has_time or has_fail):
            fails.append('stamp %r produced a row with neither read_at_utc nor read_failed' % (stamp,))
        if stamp == '' and e.get('read_at_utc'):
            fails.append('an empty stamp was published as a read time')
        if stamp == '' and e['read_failed'].get('kind') != 'not_recorded':
            fails.append('a missing read is not named not_recorded: %r' % (e['read_failed'],))
        if stamp and has_fail:
            fails.append('a read source also carries read_failed')
        if 'read_at_utc' in e and e['read_at_utc'] == '':
            fails.append('an empty string was published as a stamp')
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK a read time or a named not_recorded reason, never an empty stamp')
    return 0


if __name__ == '__main__':
    sys.exit(main())

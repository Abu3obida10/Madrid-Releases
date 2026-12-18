#!/usr/bin/env python3
"""The merge-log guard refuses on a sha mismatch, and the lane calls it without --warn-only.

Measured 2026-12-18 on main: describes_sha256 = sha256(match_channels.json) = 5535d4b4..., so the guard passes on
real bytes. Before this change it ran with --warn-only and could never stop anything.
Run: python3 tests/test_the_channels_log_guard_stops_the_run.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import log_and_file_ship_together as g  # noqa: E402


def main():
    fails = []
    wf = open(os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml'), encoding='utf-8').read()
    call = [ln.strip() for ln in wf.splitlines() if 'log_and_file_ship_together.py' in ln]
    if not call:
        fails.append('the channels lane does not call the guard at all')
    for ln in call:
        if '--warn-only' in ln:
            fails.append('the channels lane still calls the guard with --warn-only: %s' % ln)
    # 2026-12-18 (parent 17:14 Cairo): refresh-channels-30 must not call the guard at all. It writes
    # channel_merge_log.json and then restores the served copy, so the log on disk there is another lane's log
    # describing another lane's file: 4 of 4 measured runs disagreed and none agreed. A warning on 100% of cycles
    # teaches people to skip warnings.
    wf2 = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8').read()
    live = [ln.strip() for ln in wf2.splitlines()
            if 'log_and_file_ship_together.py' in ln and not ln.strip().startswith('#')]
    if live:
        fails.append('refresh-channels-30 still calls the guard: %s' % live[0])
    code, line = g.report(['match_channels.json is aaaa, the log describes bbbb'])
    if code != 1:
        fails.append('a mismatch does not fail the run: exit %r' % (code,))
    if not (line or '').startswith('::error::'):
        fails.append('the refusal is not an ::error:: line: %r' % (line,))
    code_ok, line_ok = g.report([])
    if code_ok != 0 or line_ok is not None:
        fails.append('a clean comparison is not silent and green: %r %r' % (code_ok, line_ok))
    if g.check({'last_attempt': {'outcome': 'skipped'}}, ['match_channels.json'], 'x') != []:
        fails.append('a log that did not write is treated as a problem')
    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK the guard fails on a sha mismatch, stays silent when the shas agree, and the lane no longer warns only')
    return 0


if __name__ == '__main__':
    sys.exit(main())

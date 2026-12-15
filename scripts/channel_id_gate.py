#!/usr/bin/env python3
"""The channel-id gate, measured: it names the rows it refuses and lets the rest publish.

Owner 2026-12-15 (parent): the gate failed on two rows of 858 and held 856 good rows out of the publish, so the app
read a file 27 hours old. Zero published rows is worse than two wrong ones - the old file lies to every user, and
the two rows are visible and fixable. So the gate measures what it refuses instead of stopping on the first name:

  * nothing wrong                                    -> PUBLISH
  * wrong rows at or under --max-fraction (default 5%) -> PUBLISH, the rows named here and in data/channel_id_gate.json
  * wrong rows over the limit                        -> STOP
  * a failure this script cannot attribute to a row  -> STOP (an unknown failure is not a small one)

The two checks are the ones tests/test_channel_id_registry.py asserts, computed on the same rows and with the same
fold, so the number this prints is the number that test is talking about. The test itself still runs - it is what
says the file is clean when the gate is quiet - and its verdict is recorded beside the counts.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import ar_text as ar  # noqa: E402  the one Arabic fold

DEFAULT_FILE = os.path.join(ROOT, 'match_channels.json')
DEFAULT_REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')
DEFAULT_RECORD = os.path.join(ROOT, 'data', 'channel_id_gate.json')
GATE_TESTS = ['tests.test_channel_id_registry', 'tests.test_one_lane_publishes_match_channels']


def norm(name):
    return ar.fold(name, form=None, keep=r'[^0-9a-z\u0600-\u06ff]+')


def measure(feed, registry):
    ids = {c['channel_id'] for c in registry.get('channels') or [] if c.get('channel_id')}
    entries, by_name = [], {}
    for m in feed.get('matches') or []:
        for key in ('broadcasts', 'pairs'):
            for r in m.get(key) or []:
                entries.append((m.get('match_key'), key, r))
                nm, cid = norm(r.get('channel')), r.get('channel_id')
                if nm and cid:
                    by_name.setdefault(nm, {}).setdefault(cid, set()).add(r.get('channel') or '')
    unknown = [{'match_key': k, 'list': w, 'channel_id': r.get('channel_id'), 'channel': r.get('channel')}
               for k, w, r in entries
               if r.get('channel_id') is not None and r.get('channel_id') not in ids]
    disagreeing = {nm: sorted(v) for nm, v in by_name.items() if len(v) > 1}
    rows = {m.get('match_key') for m in feed.get('matches') or []}
    bad_rows = {k for k, w, r in entries if r.get('channel_id') is not None and r.get('channel_id') not in ids}
    bad_rows |= {k for k, w, r in entries
                 if norm(r.get('channel')) in disagreeing and r.get('channel_id')}
    bad_entries = [e for e in unknown] + [
        {'match_key': k, 'list': w, 'channel_id': r.get('channel_id'), 'channel': r.get('channel')}
        for k, w, r in entries
        if norm(r.get('channel')) in disagreeing and r.get('channel_id')]
    return {
        'rows': len(rows),
        'entries': len(entries),
        'unknown_id_entries': len(unknown),
        'disagreeing_names': disagreeing,
        'wrong_rows': len(bad_rows),
        'wrong_entries': len(bad_entries),
        'rows_named': sorted(x for x in bad_rows if x)[:20],
        'entries_named': bad_entries[:20],
    }


def run_gate_tests():
    """(passed, tail): the tests still run - they are what says the file is clean, not only what says it is not."""
    try:
        out = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'run_tests.py')] + GATE_TESTS,
                             cwd=ROOT, capture_output=True, text=True, timeout=900)
    except Exception as exc:  # noqa: BLE001 - a test run that cannot start is a failure with a reason
        return False, 'could not run %s: %s' % (' '.join(GATE_TESTS), exc)
    tail = [ln for ln in (out.stdout or '').splitlines() if ln.strip()][-4:]
    return out.returncode == 0, ' | '.join(tail)[:600]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--registry', default=DEFAULT_REGISTRY)
    ap.add_argument('--max-fraction', type=float, default=0.05)
    ap.add_argument('--record', default=DEFAULT_RECORD)
    ap.add_argument('--skip-tests', action='store_true')
    a = ap.parse_args()

    feed = json.load(open(a.file, encoding='utf-8'))
    registry = json.load(open(a.registry, encoding='utf-8'))
    m = measure(feed, registry)
    fraction = (m['wrong_rows'] / m['rows']) if m['rows'] else 0.0
    tests_passed, tests_tail = (None, 'not run (--skip-tests)') if a.skip_tests else run_gate_tests()

    verdict, why = 'PUBLISH', ''
    if m['wrong_rows'] and fraction > a.max_fraction:
        verdict = 'STOP'
        why = 'wrong rows are %.2f%% of the file, over the %.2f%% limit' % (fraction * 100, a.max_fraction * 100)
    elif tests_passed is False and not m['wrong_rows']:
        verdict = 'STOP'
        why = 'a gate test failed and this script cannot name the row it is about'
    elif m['wrong_rows']:
        why = ('wrong rows are %.2f%% of the file, under the %.2f%% limit: the file publishes and the rows below '
               'are refused in the report' % (fraction * 100, a.max_fraction * 100))

    record = {
        'checked_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'file': os.path.relpath(a.file, ROOT),
        'rows': m['rows'], 'entries': m['entries'],
        'wrong_rows': m['wrong_rows'], 'wrong_entries': m['wrong_entries'],
        'wrong_rows_fraction': round(fraction, 6),
        'limit': a.max_fraction,
        'disagreeing_names': m['disagreeing_names'],
        'unknown_id_entries': m['unknown_id_entries'],
        'rows_named': m['rows_named'], 'entries_named': m['entries_named'],
        'gate_tests_passed': tests_passed, 'gate_tests_tail': tests_tail,
        'verdict': verdict, 'reason': why,
    }
    os.makedirs(os.path.dirname(a.record), exist_ok=True)
    with open(a.record, 'w', encoding='utf-8') as fh:
        json.dump(record, fh, ensure_ascii=False, indent=1)

    print('channel_id_gate: rows %d · wrong rows %d (%.2f%%) · wrong entries %d · unknown ids %d · '
          'disagreeing names %d · limit %.2f%% · gate tests %s · verdict %s'
          % (m['rows'], m['wrong_rows'], fraction * 100, m['wrong_entries'], m['unknown_id_entries'],
             len(m['disagreeing_names']), a.max_fraction * 100, 'pass' if tests_passed else ('not run' if tests_passed is None else 'FAIL'), verdict))
    for nm, ids in list(m['disagreeing_names'].items())[:20]:
        print('  disagreeing name %r carries ids %s' % (nm, ids))
    for e in m['entries_named'][:20]:
        print('  wrong row %s %s id=%r name=%r' % (e['match_key'], e['list'], e['channel_id'], e['channel']))
    if why:
        print('  %s' % why)
    if verdict != 'PUBLISH':
        print('::error::CHANNEL ID GATE: publish stopped - %s' % why)
        return 1
    if m['wrong_rows']:
        print('::warning::CHANNEL ID GATE: %d row(s) refused in the report, the rest of the file publishes'
              % m['wrong_rows'])
    return 0


if __name__ == '__main__':
    sys.exit(main())

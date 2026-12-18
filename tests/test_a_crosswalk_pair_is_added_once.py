#!/usr/bin/env python3
"""The narrow door that adds one hand-read crosswalk pair: it adds once, refuses a contradiction, and counts
what it wrote. Run: python3 tests/test_a_crosswalk_pair_is_added_once.py"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'add_a_crosswalk_pair.py')


def run(tmp, *args):
    return subprocess.run([sys.executable, SCRIPT, '--file', tmp] + list(args),
                          capture_output=True, text=True)


def main():
    fails = []
    with tempfile.TemporaryDirectory() as d:
        tmp = os.path.join(d, 'xw.json')
        base = {'schema': 1, 'pairs': [{'ys_id': 'ys:101614', 'c365': '9358', 'evidence': {}, 'votes': 1, 'names': []}],
                'stats': {'pairs': 1, 'ys_ids': 1, 'c365_ids': 1}}
        json.dump(base, open(tmp, 'w', encoding='utf-8'))

        r = run(tmp, '--ys', 'ys:101623', '--c365', '10196', '--game', '4891611',
                '--read-at', '2026-12-18T14:34Z', '--why', 'test', '--write')
        if r.returncode != 0 or 'added' not in r.stdout:
            fails.append('first add did not report added: %r %r' % (r.stdout, r.stderr))
        doc = json.load(open(tmp, encoding='utf-8'))
        if len(doc['pairs']) != 2:
            fails.append('expected 2 pairs, got %d' % len(doc['pairs']))
        if doc['stats']['pairs'] != len(doc['pairs']) or doc['stats']['ys_ids'] != 2:
            fails.append('stats not derived from the pairs: %r' % (doc['stats'],))

        r = run(tmp, '--ys', 'ys:101623', '--c365', '10196', '--read-at', '2026-12-18T14:34Z',
                '--why', 'test', '--write')
        if 'already_present' not in r.stdout:
            fails.append('second add was not a no-op: %r' % (r.stdout,))
        if len(json.load(open(tmp, encoding='utf-8'))['pairs']) != 2:
            fails.append('second add changed the file')

        r = run(tmp, '--ys', 'ys:101623', '--c365', '99999', '--read-at', '2026-12-18T14:34Z',
                '--why', 'test', '--write')
        if r.returncode == 0 or 'conflict' not in r.stdout:
            fails.append('a contradiction was not refused: rc=%s out=%r' % (r.returncode, r.stdout))
        doc = json.load(open(tmp, encoding='utf-8'))
        if [p['c365'] for p in doc['pairs'] if p['ys_id'] == 'ys:101623'] != ['10196']:
            fails.append('a refused write changed the mapping')

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK add once, no-op twice, refuse a contradiction, counts derived')
    return 0


if __name__ == '__main__':
    sys.exit(main())

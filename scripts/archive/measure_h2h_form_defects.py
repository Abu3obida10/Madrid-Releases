#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Measure the two defects this repair answers, from the tree as it stands.

"الأرقام قبل الكود" - the numbers first. This prints them, and prints them again
afterwards so the same command can show what changed:

* head-to-head competition labels: how many rows carry one the two clubs contradict, split into labels this
  cycle read and labels carried from the previous published file, and how many are on names the declared gate
  cannot judge;
* head-to-head rows that name only one side;
* form blocks: published rows against what form_block() produces from the same team_blocks/<id>.json the row
  was built from - the wrong side, and the rows that are simply older than the team block.

Usage: measure_h2h_form_defects.py [--no-form]
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import build_match_details_feed as B  # noqa: E402

ROOT = os.path.dirname(HERE)
DETAILS = os.path.join(ROOT, 'match_details')
FIELDS = ('date', 'result', 'score', 'opponent', 'venue', 'competition', 'source_url')


def team_block_id(url):
    m = re.search(r'/teams/(\d+)/', url or '')
    return m.group(1) if m else None


def h2h_numbers():
    verdicts = {}
    blank_side = 0
    files = 0
    for p in sorted(glob.glob(os.path.join(DETAILS, '*.json'))):
        with open(p, encoding='utf-8') as f:
            doc = json.load(f)
        rows = (doc.get('h2h') or {}).get('matches') or []
        if not rows:
            continue
        files += 1
        home_id, away_id = B._fixture_team_ids(doc)
        for r in rows:
            if not r.get('home_ar') or not r.get('away_ar'):
                blank_side += 1
            if r.get('competition_ar'):
                verdict, _ = B.h2h_label_verdict(r.get('competition_ar'), home_id, away_id)
            else:
                verdict = 'no_label'
            carried = bool(r.get('competition_ar_carried'))
            key = (verdict, carried)
            verdicts[key] = verdicts.get(key, 0) + 1
    return files, verdicts, blank_side


def form_numbers():
    changed_rows = 0
    wrong_side = 0
    older = 0
    fields = {}
    files = set()
    compared = 0
    for p in sorted(glob.glob(os.path.join(DETAILS, '*.json'))):
        with open(p, encoding='utf-8') as f:
            doc = json.load(f)
        for side in ('home', 'away'):
            block = (doc.get('form') or {}).get(side)
            if not block:
                continue
            tid = team_block_id(block.get('source_url'))
            if not tid:
                continue
            tb_path = os.path.join(ROOT, 'team_blocks', tid + '.json')
            if not os.path.exists(tb_path):
                continue
            with open(tb_path, encoding='utf-8') as f:
                tb = json.load(f)
            if not tb.get('form'):
                continue
            new = B.form_block(tb['form'], tb.get('source_url'), tb.get('read_at_utc'),
                               doc.get(side + '_ar'), tb.get('name_latin'))
            new_by_url = {r.get('source_url'): r for r in (new or {}).get('last5') or []}
            for old in block.get('last5') or []:
                compared += 1
                fresh = new_by_url.get(old.get('source_url'))
                if fresh is None:
                    older += 1
                    changed_rows += 1
                    files.add(p)
                    continue
                diffs = [f for f in FIELDS if old.get(f) != fresh.get(f)]
                if diffs:
                    changed_rows += 1
                    files.add(p)
                    for f in diffs:
                        fields[f] = fields.get(f, 0) + 1
                    if old.get('opponent') != fresh.get('opponent') or old.get('venue') != fresh.get('venue'):
                        wrong_side += 1
    return compared, changed_rows, wrong_side, older, fields, len(files)


def main():
    files, verdicts, blank_side = h2h_numbers()
    print('head-to-head files with rows: %d' % files)
    for (verdict, carried), n in sorted(verdicts.items(), key=lambda x: -x[1]):
        print('  %-14s carried=%-5s %5d' % (verdict, carried, n))
    print('  rows that name only one side: %d' % blank_side)
    if '--no-form' in sys.argv:
        return 0
    compared, changed, wrong_side, older, fields, nfiles = form_numbers()
    print('form rows compared: %d' % compared)
    print('  rows a republish changes: %d in %d files' % (changed, nfiles))
    print('    of them wrong opponent/venue for the same match: %d' % wrong_side)
    print('    of them a match the team block no longer lists: %d' % older)
    print('  field differences: %s' % json.dumps(fields, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())

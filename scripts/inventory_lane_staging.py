#!/usr/bin/env python3
"""Every workflow that stages the whole tree, or stages a path another lane builds - by name and line.

Owner 2026-12-16 (parent 23:18 EET). Three lanes died the same way in one evening: the commentator lane
(runs 165-167) conflicted rebasing on `channel_merge_log.json`, `data/scope_dropped_channels.json`,
`match_live.json` and `state.json`; the lineups lane (run 2513) conflicted on `state.json`; and after the
commentator lane was taught to stage only its own files (run 168) the push was refused for a dirty tree
instead - `channel_merge_log.json`, `data/scope_dropped_channels.json`, `match_satellite_verified.json`,
`health/write_attempts/match_satellite_verified.json` and `pipeline/channel_evidence.json` were written by a
step in the same job and left unstaged.

So the defect is not one lane's line. This prints the inventory: which workflows stage with `-A`/`--all`/
`git add .`, which stage a path that another workflow also stages (a path two lanes stage is a path at most
one of them builds), and which have no `restore_what_this_lane_does_not_build.py` step.

    python3 scripts/inventory_lane_staging.py            # the whole inventory
    python3 scripts/inventory_lane_staging.py --summary  # one line per workflow that needs a fix

Nothing here decides what a lane builds - it cannot, from the workflow alone. It reports the two shapes that
are always wrong (whole-tree staging, and a path staged by several lanes) and leaves the judgement named.
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

WHOLE_TREE = re.compile(r'\bgit\s+add\s+(-A\b|--all\b|\.\s*$|\.\s)')
GIT_ADD = re.compile(r'\bgit\s+add\b')
RESTORE = 'restore_what_this_lane_does_not_build.py'


def logical_lines(text):
    """(first line number, the shell line bash sees) - a trailing backslash joins the next line."""
    out, buf, start = [], '', None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if start is None:
            start = n
        if line.endswith('\\'):
            buf += line[:-1] + ' '
            continue
        out.append((start, (buf + line).strip()))
        buf, start = '', None
    if buf.strip():
        out.append((start, buf.strip()))
    return out


def staged_paths(line):
    """The paths a `git add` line names, without flags and without pathspec magic."""
    rest = line.split('git add', 1)[1]
    rest = rest.replace('--', ' ', 1)
    out = []
    for tok in rest.split():
        if tok.startswith('-') or tok.startswith(':') or tok.startswith('$'):
            continue
        out.append(tok.strip("'\""))
    return out


def scan(path):
    """One workflow's staging lines, and whether it carries a restore step."""
    text = open(path, encoding='utf-8').read()
    adds = []
    for n, line in logical_lines(text):
        if not GIT_ADD.search(line) or line.lstrip().startswith('#'):
            continue
        adds.append({'line': n, 'text': line,
                     'whole_tree': bool(WHOLE_TREE.search(line)),
                     'paths': staged_paths(line)})
    return {'workflow': os.path.basename(path), 'adds': adds, 'has_restore': RESTORE in text}


def inventory():
    lanes = [scan(p) for p in sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml')))]
    staged_by = {}
    for lane in lanes:
        for add in lane['adds']:
            for p in add['paths']:
                staged_by.setdefault(p, set()).add(lane['workflow'])
    shared = {p: sorted(w) for p, w in staged_by.items() if len(w) > 1}
    for lane in lanes:
        foreign = set()
        for add in lane['adds']:
            for p in add['paths']:
                if p in shared and lane['workflow'] in shared[p]:
                    foreign.add(p)
        lane['shared_paths'] = sorted(foreign)
        lane['whole_tree_lines'] = [a['line'] for a in lane['adds'] if a['whole_tree']]
    return lanes, shared


def needs_a_fix(lane):
    """Whole-tree staging always needs a fix; a shared path needs one when there is no restore step."""
    return bool(lane['whole_tree_lines']) or (bool(lane['shared_paths']) and not lane['has_restore'])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--summary', action='store_true', help='only the workflows that need a fix')
    args = ap.parse_args(argv)
    lanes, shared = inventory()
    bad = [l for l in lanes if needs_a_fix(l)]
    print('workflows scanned: %d | staging the whole tree or a shared path with no restore step: %d'
          % (len(lanes), len(bad)))
    print('paths staged by more than one workflow: %d' % len(shared))
    if args.summary:
        for lane in bad:
            print('%s: whole-tree at line(s) %s%s | no restore step' % (
                lane['workflow'], lane['whole_tree_lines'] or '-',
                '' if lane['has_restore'] else ' | yes'))
        return 0
    for lane in bad:
        print('\n== %s  (restore step: %s)' % (lane['workflow'], 'yes' if lane['has_restore'] else 'NO'))
        for add in lane['adds']:
            if add['whole_tree']:
                print('  L%d whole tree: %s' % (add['line'], add['text'][:160]))
        if lane['shared_paths']:
            print('  shared paths it stages: %s' % ', '.join(lane['shared_paths'][:12]))
    print('\n== paths staged by more than one workflow')
    for p, w in sorted(shared.items(), key=lambda kv: -len(kv[1])):
        print('  %s  <- %d: %s' % (p, len(w), ', '.join(w[:6]) + (' …' if len(w) > 6 else '')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

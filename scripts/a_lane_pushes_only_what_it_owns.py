#!/usr/bin/env python3
"""A lane's push carries the files that lane declares, and nothing else.

parent instructed, 2026-12-17: `data/channel_input_stale.json` was written by more than one lane and pushed by
each of them, so every merge conflicted on it - both sides carried 1285 rows and differed only in `checked_at`.
The same shape appeared in the lineups lane's three files. The cost is not the conflict; it is that a lane pushing
a file it does not own can push a version of it that its own run never built.

The owner is declared where the lane is declared: an `owned_paths:` list in the workflow file itself. It is not a
list inside this script, because a list in Python would be a second copy of the truth that has to be kept in step
with the YAML - the same defect as a field that measures something other than what it names.

What fails:
  * a changed file that no `owned_paths` entry covers;
  * a workflow that declares no `owned_paths` at all - silence would otherwise read as "owns everything".

Usage: a_lane_pushes_only_what_it_owns.py --workflow .github/workflows/<lane>.yml [--base origin/main] [--head HEAD]
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def owned_paths(text):
    """The `owned_paths:` entries of a workflow file, as written. Empty means the lane declared none."""
    out, inside = [], False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not inside:
            if line.strip() == 'owned_paths:':
                inside = True
            continue
        stripped = line.strip()
        if stripped.startswith('- '):
            value = stripped[2:].strip().strip('\'"')
            if value:
                out.append(value)
            continue
        break  # the first line that is not an entry ends the list
    return out


def is_owned(path, owned):
    for entry in owned:
        if entry.endswith('/'):
            if path.startswith(entry):
                return True
        elif path == entry:
            return True
    return False


def changed(base, head):
    proc = subprocess.run(['git', 'diff', '--name-only', '%s...%s' % (base, head)],
                          cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit('REFUSED: git could not compare %s with %s: %s'
                         % (base, head, (proc.stderr or '').strip()))
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def judge(workflow, files):
    """(declared, unowned) for a workflow file and a list of changed paths."""
    with open(workflow, encoding='utf-8') as f:
        declared = owned_paths(f.read())
    unowned = [f for f in files if not is_owned(f, declared)]
    return declared, unowned


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--workflow', required=True)
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--head', default='HEAD')
    ap.add_argument('--files', nargs='*', default=None,
                    help='judge these paths instead of asking git (for a test, not for a lane)')
    a = ap.parse_args(argv)
    path = a.workflow if os.path.isabs(a.workflow) else os.path.join(ROOT, a.workflow)
    if not os.path.exists(path):
        print('REFUSED: %s does not exist, so this lane declares no owner' % a.workflow)
        return 1
    files = a.files if a.files is not None else changed(a.base, a.head)
    declared, unowned = judge(path, files)
    if not declared:
        print('REFUSED: %s declares no owned_paths, and a lane with no declaration cannot be judged'
              % a.workflow)
        return 1
    if unowned:
        print('REFUSED: %s changed %d file(s) it does not own:' % (a.workflow, len(unowned)))
        for f in unowned:
            print('  %s' % f)
        print('owned: %s' % ', '.join(declared))
        return 1
    print('ok: %s changed %d file(s), all of them owned' % (a.workflow, len(files)))
    return 0


if __name__ == '__main__':
    sys.exit(main())

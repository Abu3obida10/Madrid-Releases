#!/usr/bin/env python3
"""A `run:` block that holds an expression is templated, and GitHub stops loading the file past 21,000 characters.

2026-12-17: `.github/workflows/refresh-lineups.yml` stopped loading. Every push produced a run with no jobs, and the
annotation said `Invalid workflow file: ...#L1 (Line: 214, Col: 14): Exceeded max expression length 21000`. Line 214
was `run: |`. The block under it was 264 lines and 23,620 characters - over the limit by 2,620 - and it held exactly
one `${{ }}`, which is what makes GitHub template the whole body.

The message names the `run:` key and says "expression", so the length is the last thing a reader suspects: the YAML
parses, no key is duplicated, and every parser says the file is fine. The fix that day moved the body into
`scripts/lanes/refresh_lineups_main.sh` and passed the input through `env:`.

What is counted here is the block **as written in the YAML, indentation included** (23,620 for that block, against
20,978 once the ten leading spaces are stripped). The measurement says GitHub counts the written form: the dedented
text was 22 characters UNDER the limit, and the file was still refused. Counting the written form is also the safe
side - it cannot pass a block that GitHub refuses.

A block over the limit with no expression is printed and not failed: nothing measured says GitHub templates it, and a
guard that fails on a rule nobody measured is a guard people learn to walk past.
"""
import glob
import os
import re
import sys

LIMIT = 21000
RUN = re.compile(r'^(\s*)run:\s*[|>]')


def blocks(path):
    """[(line number of the `run:` key, the body as it stands in the file)] for every block scalar run step."""
    lines = open(path, encoding='utf-8', errors='replace').read().split('\n')
    out, i = [], 0
    while i < len(lines):
        m = RUN.match(lines[i])
        if not m:
            i += 1
            continue
        base = len(m.group(1))
        start, j = i, i + 1
        body = []
        while j < len(lines):
            line = lines[j]
            if line.strip() and (len(line) - len(line.lstrip())) <= base:
                break
            body.append(line)
            j += 1
        out.append((start + 1, '\n'.join(body)))
        i = j
    return out


def check(root):
    templated_over, warn = [], []
    for path in sorted(glob.glob(os.path.join(root, '.github', 'workflows', '*.yml'))):
        for line_no, body in blocks(path):
            size = len(body)
            if size <= LIMIT:
                continue
            rel = os.path.relpath(path, root)
            if '${{' in body:
                templated_over.append((rel, line_no, size))
            else:
                warn.append((rel, line_no, size))
    for rel, line_no, size in templated_over:
        print('::error title=a run block fits the limit::%s:%d holds an expression in a run block of %d characters, '
              'over GitHub\'s %d limit by %d - the file will not load at all'
              % (rel, line_no, size, LIMIT, size - LIMIT))
    for rel, line_no, size in warn:
        print('note: %s:%d is %d characters and holds no expression, so nothing measured says it is templated'
              % (rel, line_no, size))
    print('run blocks over %d characters with an expression: %d | over the limit without one: %d'
          % (LIMIT, len(templated_over), len(warn)))
    return templated_over


if __name__ == '__main__':
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.exit(1 if check(root) else 0)

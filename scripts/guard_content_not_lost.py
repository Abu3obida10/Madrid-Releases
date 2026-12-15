#!/usr/bin/env python3
"""Refuse a push that removes content origin/main already carries.

Owner 2026-12-15 (parent): `d8a9346b6` was committed from a base older than the branch it landed on, and it reverted
a published registry patch - three channels left `channels_frequencies.json` and the run reported success. The defect
is not that someone was wrong: it is that correct work was removed and nothing said so. A rebase or a `reset --hard`
followed by a rebuild on a stale base produces exactly that, and the push is the last place it can be caught.

What it compares: every path this commit changes against the base ref, key by key.

  * a JSON file whose rows are a list (`channels`, `matches`, `rows`, `items`) is compared by its row identity
    (`channel_id`, `match_key`, `id`, `key`), so a dropped row is named as a channel or a fixture;
  * any other JSON object is compared by its top-level keys;
  * a text file is compared line by line, on lines long enough to be content rather than punctuation;
  * a file this commit deletes is a removal of everything it held.

A key present in the base and absent here stops the push and is printed with its file, unless the commit message says
it removes it (`remove:`, `removes:`, `removed:` on a line). The check never writes anything.
"""

import argparse
import json
import os
import subprocess
import sys

ROW_LISTS = ('channels', 'matches', 'rows', 'items', 'entries')
IDENTITY = ('channel_id', 'match_key', 'id', 'key', 'name')


def git(*args, **kw):
    return subprocess.run(['git'] + list(args), capture_output=True, text=True, cwd=kw.get('cwd') or os.getcwd())


def rows_of(doc):
    """(list name, {identity: row}) for a JSON document, or (None, None) when it holds no row list."""
    if not isinstance(doc, dict):
        return None, None
    for key in ROW_LISTS:
        rows = doc.get(key)
        if isinstance(rows, list) and rows:
            out = {}
            for i, row in enumerate(rows):
                if not isinstance(row, dict):
                    continue
                ident = None
                for f in IDENTITY:
                    if row.get(f):
                        ident = '%s=%s' % (f, row[f])
                        break
                out.setdefault(ident or 'row#%d' % i, row)
            return key, out
    return None, None


def keys_of_text(text):
    return {ln.strip() for ln in (text or '').splitlines() if len(ln.strip()) >= 40}


def compare(path, base_text, local_text):
    """{kind, missing, removed_rows} - what this commit drops from one file."""
    out = {'path': path, 'kind': None, 'missing': [], 'counts': {}}
    try:
        base_doc = json.loads(base_text) if base_text.strip() else None
    except ValueError:
        base_doc = None
    try:
        local_doc = json.loads(local_text) if local_text.strip() else None
    except ValueError:
        local_doc = None

    if base_doc is not None and local_doc is not None:
        bkey, brows = rows_of(base_doc)
        lkey, lrows = rows_of(local_doc)
        if bkey and lkey:
            out['kind'] = 'rows:%s' % bkey
            gone = [k for k in brows if k not in lrows]
            out['missing'] = sorted(gone)
            out['counts'] = {'base_rows': len(brows), 'local_rows': len(lrows), 'missing_rows': len(gone)}
            return out
        if isinstance(base_doc, dict) and isinstance(local_doc, dict):
            out['kind'] = 'keys'
            gone = [k for k in base_doc if k not in local_doc]
            out['missing'] = sorted(gone)
            out['counts'] = {'base_keys': len(base_doc), 'local_keys': len(local_doc), 'missing_keys': len(gone)}
            return out

    out['kind'] = 'lines'
    gone = sorted(keys_of_text(base_text) - keys_of_text(local_text))
    out['missing'] = gone
    out['counts'] = {'missing_lines': len(gone)}
    return out


def commit_allows_removal(message):
    for line in (message or '').splitlines():
        low = line.strip().lower()
        if low.startswith(('remove:', 'removes:', 'removed:')):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--message', default=None, help='the commit message; defaults to HEAD\'s')
    ap.add_argument('--max-named', type=int, default=12)
    a = ap.parse_args()

    head = git('rev-parse', '--verify', 'HEAD')
    if head.returncode != 0:
        print('content guard: no HEAD to compare, nothing to check')
        return 0
    base = git('rev-parse', '--verify', a.base)
    if base.returncode != 0:
        print('content guard: base %r is not readable here, so this run cannot prove nothing was lost - not pushing '
              'on an unproven tree' % a.base)
        return 1
    names = git('diff', '--name-status', a.base, 'HEAD')
    if names.returncode != 0:
        print('content guard: could not list the files this commit changes against %s' % a.base)
        return 1

    message = a.message
    if message is None:
        message = git('log', '-1', '--format=%B').stdout
    allowed = commit_allows_removal(message)

    refused = []
    for line in names.stdout.splitlines():
        parts = line.split('\t')
        if len(parts) < 2:
            continue
        status, path = parts[0], parts[-1]
        if not path.endswith(('.json', '.py', '.md', '.yml', '.yaml', '.kt', '.txt', '.js', '.sh')):
            continue
        base_text = git('show', '%s:%s' % (a.base, path)).stdout if status[0] != 'A' else ''
        local_text = ''
        if status[0] != 'D' and os.path.exists(path):
            with open(path, encoding='utf-8', errors='replace') as fh:
                local_text = fh.read()
        if not base_text:
            continue
        res = compare(path, base_text, local_text)
        if res['missing']:
            refused.append(res)

    if not refused:
        print('content guard: no content origin/main carries is missing from this commit (compared against %s at %s)'
              % (a.base, base.stdout.strip()[:9]))
        return 0

    total = sum(len(r['missing']) for r in refused)
    print('content guard: this commit removes %d key(s) that %s carries, in %d file(s)'
          % (total, a.base, len(refused)))
    for res in refused:
        print('  %s (%s): %s' % (res['path'], res['kind'], res['counts']))
        for key in res['missing'][:a.max_named]:
            print('    missing %s' % key)
        if len(res['missing']) > a.max_named:
            print('    ... and %d more' % (len(res['missing']) - a.max_named))
    if allowed:
        print('content guard: the commit message says it removes them, so the removal is allowed')
        return 0
    print('content guard: REFUSED - a commit built on an older base must not delete work origin/main already '
          'published. Rebase onto the new tip and rebuild, or say `remove: <what>` in the commit message.')
    return 1


if __name__ == '__main__':
    sys.exit(main())

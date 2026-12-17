#!/usr/bin/env python3
"""Refuse a push whose rebase lost a field the commit set.

The publish path rebases onto whatever landed while the commit was in flight, and a rebase resolves a
conflict by choosing one side. On 2026-12-07 that silently dropped two home_team_id fills: the working
tree was correct, the committed file said "home_team_id_source: canon ys:101919" with an empty id, and
only a person reading the committed file noticed. This makes the check mechanical.

  python3 scripts/push_guard.py --snapshot /tmp/pushsnap.json   # before the fetch/rebase, on your commit
  python3 scripts/push_guard.py --verify /tmp/pushsnap.json     # after the rebase, before the push

The snapshot records every leaf field the commit changed relative to its parent, keyed by the row's own
id, so a row can be found again after the rebase even if its key moved. verify() exits 1 and prints each
lost field with what the commit set and what the rebased file now holds.
"""
import json
import os
import subprocess
import sys

ID_FIELDS = ('match_key', 'id', 'team_id', 'key', 'name')
# generated after the rebase by make_state, so a difference there is expected, not a lost field
SKIP = ('state.json',)
ABSENT = '__absent__'


def _canon(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def _rid(row, index):
    for f in ID_FIELDS:
        v = row.get(f)
        if isinstance(v, (str, int)) and not isinstance(v, bool):
            return v
    return '#%d' % index


def flatten(doc, prefix, out, row=None):
    """path -> leaf value. A dict with an id field is a row: its fields hang off the row's id, not its
    position in the list, so the row is still found after a rebuild reorders the file."""
    if isinstance(doc, dict):
        if row is not None:
            for k, v in doc.items():
                flatten(v, '%s[%s].%s' % (prefix, row, k), out)
            return
        if prefix and _has_id(doc):
            rid = _rid(doc, 0)
            for k, v in doc.items():
                flatten(v, '%s[%s].%s' % (prefix, rid, k), out)
            return
        for k, v in doc.items():
            flatten(v, (prefix + '.' + str(k)) if prefix else str(k), out)
        return
    if isinstance(doc, list) and doc and all(isinstance(x, dict) for x in doc):
        for i, x in enumerate(doc):
            flatten(x, prefix, out, row=_rid(x, i))
        return
    out[prefix] = doc


def _has_id(row):
    for f in ID_FIELDS:
        v = row.get(f)
        if isinstance(v, (str, int)) and not isinstance(v, bool):
            return True
    return False


def fields(doc):
    out = {}
    flatten(doc, '', out)
    return out


def changed(old_doc, new_doc):
    """The fields this commit set, with the value it set them to. A field the commit removed is recorded
    as ABSENT so a rebase cannot bring it back."""
    old = fields(old_doc) if old_doc is not None else {}
    new = fields(new_doc) if new_doc is not None else {}
    out = {}
    for path, value in new.items():
        if path not in old or _canon(old[path]) != _canon(value):
            out[path] = value
    for path in old:
        if path not in new:
            out[path] = ABSENT
    return out


def lost(snapshot, docs):
    """snapshot: {file: {path: value}}. docs: {file: parsed working-tree doc}. Returns [(file, path, want, got)]."""
    out = []
    for name, entries in snapshot.items():
        cur = fields(docs[name]) if docs.get(name) is not None else {}
        for path, want in entries.items():
            got = cur.get(path, ABSENT)
            if want == ABSENT:
                if got != ABSENT:
                    out.append((name, path, ABSENT, got))
            elif got == ABSENT or _canon(got) != _canon(want):
                out.append((name, path, want, got))
    return out


def _git(*args):
    p = subprocess.run(['git'] + list(args), capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit('git %s failed: %s' % (' '.join(args), p.stderr.strip()))
    return p.stdout


def _load_git(rev, name):
    p = subprocess.run(['git', 'show', '%s:%s' % (rev, name)], capture_output=True, text=True)
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def snapshot(path, root='.'):
    rev = _git('rev-parse', 'HEAD').strip()
    parent = _git('rev-parse', 'HEAD~1').strip()
    names = [n for n in _git('diff', '--name-only', parent, rev, '--', '*.json').split() if os.path.basename(n) not in SKIP]
    snap = {}
    for name in names:
        c = changed(_load_git(parent, name), _load_git(rev, name))
        if c:
            snap[name] = c
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(snap, f, ensure_ascii=False)
    n = sum(len(v) for v in snap.values())
    print('push_guard: snapshot %s from %s - %d field(s) across %d file(s)' % (path, rev[:7], n, len(snap)))
    return 0


def verify(path, root='.'):
    with open(path, encoding='utf-8') as f:
        snap = json.load(f)
    docs = {}
    for name in snap:
        try:
            with open(os.path.join(root, name), encoding='utf-8') as f:
                docs[name] = json.load(f)
        except (IOError, ValueError):
            print("WARN push_guard: an input could not be read; nothing measured here, and the run continues")
            docs[name] = None
    bad = lost(snap, docs)
    if not bad:
        print('push_guard: OK - every field this commit set survived the rebase (%d file(s))' % len(snap))
        return 0
    print('PUSH REFUSED: the rebase lost %d field(s) this commit set. Nothing was pushed.' % len(bad))
    for name, p, want, got in bad:
        print('  %s %s\n    commit set: %s\n    tree now:   %s' % (name, p, _canon(want), _canon(got)))
    return 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ('--snapshot', '--verify'):
        print(__doc__)
        return 2
    return snapshot(argv[1]) if argv[0] == '--snapshot' else verify(argv[1])


if __name__ == '__main__':
    sys.exit(main())

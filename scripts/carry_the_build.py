#!/usr/bin/env python3
"""Carry this run's build through a lost push, outside the tree, and prove the push sends it.

Owner 2026-12-16 (parent 01:09 Cairo): "حلقة الـretry بتعمل `reset --hard` بعد البناء، فبتمسح اللي بنته وبتدفع القديم.
البناء يتكتب بره الشجرة (`/tmp/build-out/`) مش جوّه الشجرة. قبل أي push."

Measured on `match-channels-file` run 49670005072 (2026-12-15T23:04:53Z): the lane printed `kept 0 built file(s) to
re-send` at 23:06:37Z, the content guard refused the push at 23:06:43Z, and the retry printed `the file is already on
main - nothing to re-send` at 23:06:50Z and exited 0. The build was never sent and the step reported success. The
carry list was taken from `git diff --cached --name-only` AFTER `git commit`, and the index matches HEAD at that
moment, so the list was empty on every run.

Three subcommands, in this order:
  snapshot  before the commit: copy every path this run staged or left dirty into --out, with a sha256 manifest.
  restore   after `git fetch` + `git reset --hard origin/main`: copy them back, verify each against the manifest,
            and stage them by path (never `git add -A`).
  verify    before the push: the file in the tree is the file this run built. With --rev, also say whether the
            revision already carries each built file - that is the check for "the push happened", not for a pass.

Exit codes: 0 ok, 2 nothing to snapshot when at least --min was required, 3 the manifest is missing or empty so
there is nothing to restore, 4 a restored file is not the file this run built, 5 the tree is not the build.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

# the checkout this is run inside, not the one the file lives in: the lane runs it from the worktree it is building,
# and a test runs it against a throwaway repository.
ROOT = os.getcwd() if os.path.exists(os.path.join(os.getcwd(), '.git')) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = 'manifest.json'


def _git(*args):
    return subprocess.run(['git'] + list(args), cwd=ROOT, capture_output=True)


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _sha_of_rev(rev, path):
    """The sha256 the revision publishes for a path, or None when it does not carry it."""
    r = _git('show', '%s:%s' % (rev, path))
    if r.returncode != 0:
        return None
    return hashlib.sha256(r.stdout).hexdigest()


def written_paths():
    """Every path this run staged or left dirty, in one list, deletions excluded.

    A deletion is a path the build removed. Carrying it back would restore a file the build meant to drop, and the
    content guard refuses a commit that removes what origin/main carries - so the deletion is left to the base.
    """
    paths = []
    staged = _git('diff', '--cached', '--name-only', '-z').stdout
    for raw in staged.split(b'\0'):
        if raw:
            paths.append(raw.decode('utf-8', 'replace'))
    status = _git('status', '--porcelain', '-z').stdout
    fields = status.split(b'\0')
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if not entry:
            continue
        code, path = entry[:2].decode('utf-8', 'replace'), entry[3:].decode('utf-8', 'replace')
        if code[0] in 'RC':
            i += 1  # a rename carries the original path in the next field
        if 'D' in code:
            continue
        paths.append(path)
    seen, out = set(), []
    for p in paths:
        if p not in seen and os.path.isfile(os.path.join(ROOT, p)):
            seen.add(p)
            out.append(p)
    return out


def cmd_snapshot(args):
    out = os.path.abspath(args.out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    if args.only:
        # A lane that stages an explicit list carries an explicit list: a full snapshot would put back files the lane
        # decided not to publish (the scorers lane puts match_satellite_verified.json back to HEAD on purpose).
        paths = [p for p in args.only if os.path.isfile(os.path.join(ROOT, p))]
        missing = [p for p in args.only if p not in paths]
        if missing:
            print('carry: %d named path(s) this run did not write, not carried: %s' % (len(missing), ' '.join(missing)))
    else:
        paths = written_paths()
    files = {}
    for p in paths:
        src = os.path.join(ROOT, p)
        dst = os.path.join(out, p)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        files[p] = _sha(src)
    with open(os.path.join(out, MANIFEST), 'w', encoding='utf-8') as f:
        json.dump({'root': ROOT, 'count': len(files), 'files': files}, f, ensure_ascii=False, indent=1, sort_keys=True)
    print('carry: snapshotted %d file(s) into %s' % (len(files), out))
    for p in paths[:20]:
        print('  built %s %s' % (files[p][:16], p))
    if len(paths) > 20:
        print('  ... and %d more' % (len(paths) - 20))
    if len(files) < args.min:
        print('::error::carry: this run is about to commit and the snapshot holds %d file(s), fewer than the %d it '
              'requires - a retry would carry nothing and the build would be lost' % (len(files), args.min))
        return 2
    return 0


def _load(where):
    path = os.path.join(os.path.abspath(where), MANIFEST)
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def cmd_restore(args):
    where = os.path.abspath(args.from_dir)
    doc = _load(where)
    if not doc or not doc.get('files'):
        print('::error::carry: no build to restore from %s - the retry has nothing to put back, so this attempt '
              'cannot publish and must not exit as if it did' % where)
        return 3
    bad = []
    for p, want in sorted(doc['files'].items()):
        src = os.path.join(where, p)
        dst = os.path.join(ROOT, p)
        if not os.path.isfile(src):
            bad.append('%s (missing from the snapshot)' % p)
            continue
        os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
        shutil.copy2(src, dst)
        got = _sha(dst)
        if got != want:
            bad.append('%s (%s on disk, %s was built)' % (p, got[:16], want[:16]))
    if bad:
        print('::error::carry: %d restored file(s) are not the file this run built: %s' % (len(bad), '; '.join(bad[:6])))
        return 4
    paths = sorted(doc['files'])
    r = _git('add', '--', *paths)
    if r.returncode != 0:
        print('::error::carry: git add refused the restored paths: %s' % r.stderr.decode('utf-8', 'replace')[:400])
        return 4
    print('carry: restored and staged %d file(s) from %s' % (len(paths), where))
    for p in paths[:20]:
        print('  restored %s %s' % (doc['files'][p][:16], p))
    return 0


def cmd_verify(args):
    where = os.path.abspath(args.from_dir)
    doc = _load(where)
    if not doc or not doc.get('files'):
        print('::error::carry: no manifest in %s, so nothing proves the tree holds the build' % where)
        return 5
    differ, on_rev = [], []
    for p, want in sorted(doc['files'].items()):
        disk = os.path.join(ROOT, p)
        got = _sha(disk) if os.path.isfile(disk) else None
        if got != want:
            differ.append('%s (%s in the tree, %s was built)' % (p, (got or 'absent')[:16], want[:16]))
        if args.rev:
            there = _sha_of_rev(args.rev, p)
            on_rev.append((p, there == want))
    if differ:
        print('::error::carry: %d of %d built file(s) are not what the push would send: %s'
              % (len(differ), len(doc['files']), '; '.join(differ[:6])))
        return 5
    print('carry: the tree holds all %d file(s) this run built' % len(doc['files']))
    if args.rev:
        carried = sum(1 for _, ok in on_rev if ok)
        print('carry: %d of %d built file(s) are on %s' % (carried, len(on_rev), args.rev))
        for p, ok in on_rev:
            if not ok:
                print('  not on %s: %s' % (args.rev, p))
        if carried != len(on_rev) and args.strict:
            print('::error::carry: %d built file(s) are not on %s after the push' % (len(on_rev) - carried, args.rev))
            return 5
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('snapshot')
    s.add_argument('--out', required=True)
    s.add_argument('--min', type=int, default=1, help='the fewest files a run about to commit may carry')
    s.add_argument('--only', action='append', default=[], metavar='PATH',
                   help='carry exactly this path; repeatable. A lane that stages a list carries that list.')
    s.set_defaults(func=cmd_snapshot)
    r = sub.add_parser('restore')
    r.add_argument('--from', dest='from_dir', required=True)
    r.set_defaults(func=cmd_restore)
    v = sub.add_parser('verify')
    v.add_argument('--from', dest='from_dir', required=True)
    v.add_argument('--rev', default=None)
    v.add_argument('--strict', action='store_true')
    v.set_defaults(func=cmd_verify)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())

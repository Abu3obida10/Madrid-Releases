#!/usr/bin/env python3
"""A file whose stamp moved while its body stood still is not a change, and it must not be published as one.

Owner 2026-12-09 (parent): the comparison that decides "did this file change?" was made per commit, so a commit
that carried one real file passed a stamp-only file beside it. Measured on the 40 commits before 2026-12-09T02:11Z:
`match_channels.json` was stamp-only in 3 of them and `kickoff_map.json` in 6. The rule is per file, and it is made
on the file itself before the commit, so it does not need to know which writer produced it.

The comparison is feed_stamp.body(), the same function the publisher (save_feed), the stamp audit and the kickoff
map's publisher use: one definition of "the same file", or the four drift apart and each one is right about a
different question. Stamps are stripped, so a body that is identical under a moved stamp is the same lie as a body
that moved under a frozen stamp, only in the other direction.

What it does with a stamp-only file: drops it. A file that carries no new information is not worth a commit, and it
is certainly not worth failing a lane that also has real changes - that is the case the per-commit comparison was
losing. `--check` is the other mode: print them and exit 1, for a caller that wants to refuse the commit instead.

Usage: stamp_only_files.py [--repo-dir DIR] [--paths FILE...] [--drop] [--check]

Exit: 0 nothing stamp-only (or every stamp-only file dropped), 1 --check found one, 2 git could not answer.
"""
import argparse
import io
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402


def _git(repo_dir, *args):
    """(ok, stdout). git is the only reader of the base here, and a git that cannot answer is not a verdict."""
    try:
        out = subprocess.run(["git", "-C", repo_dir] + list(args), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return out.returncode == 0, out.stdout


def changed_files(repo_dir):
    """Every path the working tree has changed or added, relative to HEAD."""
    ok, out = _git(repo_dir, "status", "--porcelain")
    if not ok:
        return None
    names = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip()
        if ' -> ' in path:                      # a rename: the destination is the file that exists now
            path = path.split(' -> ', 1)[1]
        if path.endswith('.json'):
            names.append(path)
    return names


def head_doc(repo_dir, path):
    """The committed copy of path at HEAD, or None when it is not there (a new file has nothing to compare)."""
    ok, out = _git(repo_dir, "show", "HEAD:%s" % path)
    if not ok:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def is_stamp_only(new_doc, old_doc):
    """True when the two documents carry the same body and a different write stamp.

    A document that is not a dict, or one with no stamp at all, is not called stamp-only: this decides one thing,
    and "I could not read a stamp here" is not the same answer as "the stamp moved".
    """
    if not isinstance(new_doc, dict) or not isinstance(old_doc, dict):
        return False
    if feed_stamp.body(new_doc) != feed_stamp.body(old_doc):
        return False
    return feed_stamp.marker(new_doc) != feed_stamp.marker(old_doc)


def scan(repo_dir, paths=None):
    """The paths whose body is unchanged while their stamp moved. Raises OSError when the tree cannot be read."""
    names = paths if paths is not None else changed_files(repo_dir)
    if names is None:
        raise OSError('git could not list the working tree at %s' % repo_dir)
    found = []
    for path in names:
        full = os.path.join(repo_dir, path)
        if not os.path.isfile(full):
            continue
        try:
            with io.open(full, encoding='utf-8') as fh:
                new_doc = json.load(fh)
        except (OSError, ValueError):
            continue                            # unreadable is not stamp-only; the gate owns that verdict
        old_doc = head_doc(repo_dir, path)
        if old_doc is None:
            continue
        if is_stamp_only(new_doc, old_doc):
            found.append(path)
    return found


def drop(repo_dir, paths):
    """Restore those paths from HEAD. Returns the ones git refused."""
    refused = []
    for path in paths:
        ok, _ = _git(repo_dir, "checkout", "--", path)
        if not ok:
            refused.append(path)
    return refused


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo-dir', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--paths', nargs='*', default=None)
    ap.add_argument('--drop', action='store_true', help='restore the stamp-only files from HEAD')
    ap.add_argument('--check', action='store_true', help='exit 1 when any file is stamp-only')
    args = ap.parse_args(argv)
    try:
        found = scan(args.repo_dir, args.paths)
    except OSError as e:
        print('stamp only: %s' % e)
        return 2
    if not found:
        print('stamp only: none of the changed files moved a stamp over a still body')
        return 0
    for path in found:
        print('stamp only: %s' % path)
    print('stamp only: %d file(s) whose body did not change and whose stamp did' % len(found))
    if args.drop:
        refused = drop(args.repo_dir, found)
        if refused:
            print('stamp only: could not restore %s' % ', '.join(refused))
            return 2
        print('stamp only: restored from HEAD, so the commit carries only real changes')
        return 0
    if args.check:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

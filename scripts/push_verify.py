#!/usr/bin/env python3
"""Fail a lane when the commit it pushed does not carry the bytes the builder wrote.

2026-12-07 06:54Z: refresh-centre built a correct 407-row match_center.json, lost the push race to another
lane, rebased its commit onto the new main with -X theirs, and pushed a valid file with 165 rows. Nothing in
the pipeline could tell that from a real build, and it was found twenty minutes later by a second lane.

This compares, by sha256, each file the builder left in the working tree with the blob in the commit that was
pushed. A push that changes the content it was handed fails the run instead of publishing it.

usage: python3 scripts/push_verify.py --files match_center.json state.json [--commit HEAD]
"""
import argparse
import hashlib
import os
import subprocess
import sys


def blob_sha(commit, path):
    r = subprocess.run(["git", "show", "%s:%s" % (commit, path)], capture_output=True)
    if r.returncode != 0:
        return None
    return hashlib.sha256(r.stdout).hexdigest()


def tree_sha(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        print("WARN push_verify: an input could not be read; nothing measured here, and the run continues")
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="+", required=True)
    ap.add_argument("--commit", default="HEAD")
    a = ap.parse_args()
    # 2026-12-08 (parent): handed a directory, blob_sha returned a hash of git's tree listing and tree_sha
    # returned None because open() cannot read a directory, so the guard printed `pushed <hash>  built absent`
    # and failed - six times in eleven hours, unconditionally, on every run that passed it match_details. It read
    # as "a merge changed a generated file" and it was the guard that could not read the path it was given.
    dirs = [p for p in a.files if os.path.isdir(p)]
    if dirs:
        print('PUSH VERIFY FAILED: this guard compares files, not directories')
        for p in dirs:
            print('  %-28s is a directory - name the file inside it (for example %s/index.json)' % (p, p))
        return 1
    bad = []
    for p in a.files:
        c, t = blob_sha(a.commit, p), tree_sha(p)
        if c is None and t is None:
            continue
        if c != t:
            bad.append((p, c, t))
    if bad:
        print("PUSH VERIFY FAILED: the pushed commit does not carry the bytes the builder wrote")
        for p, c, t in bad:
            print("  %-28s pushed %s  built %s" % (p, (c or "absent")[:12], (t or "absent")[:12]))
        print("A merge changed a generated file after the build. Do not publish it.")
        return 1
    print("push verify ok: %d file(s) match the builder output at %s" % (len(a.files), a.commit))
    return 0


if __name__ == "__main__":
    sys.exit(main())

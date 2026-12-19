#!/usr/bin/env python3
"""Refuse a release build that cannot say which commit it is.

A release APK carries BuildConfig.GIT_REVISION, read at build time from
`git rev-parse --short=7 HEAD` in launcher/build.gradle. Built from a tarball
there is no .git, the exec falls through to the literal "unknown", and the
shipped binary cannot name its own source. That is how 0.1.77 (177) shipped:
the provenance record next to it says ad72e955, and the APK itself says
"unknown", so anyone holding only the file is back where they started.

This runs after assembleRelease and before signing. A build that fails here is
never signed and never published.

Usage:
    check_git_revision.py --tree <source checkout> [--buildconfig <BuildConfig.java>]

Exit 0 and print GIT_REVISION=<rev> when the build can name itself.
Exit 1 and print what is wrong when it cannot: "unknown", a field that is not a commit id, a revision that is
not a prefix of HEAD.
Exit 3 when the guard could not look at all - no git checkout, no BuildConfig.java - because that is not a
verdict about the build.
"""

import argparse
import glob
import os
import re
import subprocess
import sys

FIELD = re.compile(r'public\s+static\s+final\s+String\s+GIT_REVISION\s*=\s*"([^"]*)"')
HEX = re.compile(r"^[0-9a-f]{7,40}$")


def fail(message):
    print("GIT_REVISION: blocked - " + message)
    return 1


def not_measured(message):
    """The guard could not look, so it has no verdict on the build.

    Owner 2026-12-19 (via parent): every failure here used to be 1, so "there is no git checkout to read" and
    "there is no BuildConfig.java to read" arrived as "the revision is wrong" - an accusation about a build the
    guard never saw. A missing instrument is not a verdict; it is exit 3, and the caller decides.
    """
    print("NOT MEASURED: " + message)
    return 3


def git(tree, *args):
    r = subprocess.run(["git", "-C", tree] + list(args), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[:300] or "git failed")
    return r.stdout.decode().strip()


def find_buildconfig(tree):
    found = sorted(glob.glob(os.path.join(
        tree, "launcher", "build", "generated", "source", "buildConfig", "*", "**", "BuildConfig.java"),
        recursive=True))
    release = [p for p in found if os.sep + "release" + os.sep in p]
    return (release or found or [None])[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", default=".")
    ap.add_argument("--buildconfig", default="")
    args = ap.parse_args()
    tree = os.path.abspath(args.tree)

    try:
        head = git(tree, "rev-parse", "HEAD")
        short = git(tree, "rev-parse", "--short=7", "HEAD")
    except Exception as exc:
        return not_measured("no git checkout at %s (%s) - there is nothing here to compare the build "
                            "against. Build from a clone: a tarball cannot name its commit." % (tree, exc))

    path = args.buildconfig or find_buildconfig(tree)
    if not path or not os.path.exists(path):
        return not_measured("no release BuildConfig.java under %s/launcher/build - the build this guard "
                            "reads has not been made, so there is no GIT_REVISION to judge. Run "
                            "assembleRelease first." % tree)
    text = open(path, encoding="utf-8", errors="replace").read()
    m = FIELD.search(text)
    if not m:
        return fail("%s carries no GIT_REVISION field" % path)
    rev = m.group(1).strip().lower()

    if rev in ("", "unknown"):
        return fail('%s says GIT_REVISION = "%s": the build could not read git, so the apk cannot '
                    'name its own source. Build from a clone.' % (os.path.relpath(path, tree), rev))
    if not HEX.match(rev):
        return fail("GIT_REVISION %r is not a commit id" % rev)
    if not head.startswith(rev):
        return fail("GIT_REVISION %s is not a prefix of HEAD %s: the build directory is stale or "
                    "was built from another tree" % (rev, head[:12]))

    print("GIT_REVISION=%s" % rev)
    print("HEAD=%s" % head)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Stamp the worker's BUILD from the bytes it is shipping, so two deploys cannot carry the same build.

Owner 2026-12-14 (parent 10:29 Cairo). Measured that morning: two different worker deploys - the one that broke the
key bridges and the one that fixed them - both served `build: 2026-12-14T00:17Z#the-finished-word-belongs-to-the-
document`, because the string was typed by hand and nobody retyped it. A monitor that watches `build` to notice a
deploy saw nothing, and `/debug` could not tell a fresh worker from a byte-identical one.

The stamp is computed from the payload itself, never typed:

    <stamp_utc>#<code sha, first 8>#<git commit, first 8>

  * the code sha is the SHA-256 of every module body in the multipart payload, with the BUILD line normalised first,
    so the hash never chases its own tail;
  * the commit is `git rev-parse --short HEAD` at stamp time, or `nogit` when the tree is not a repository;
  * the UTC stamp is when this ran.

Two stamps of the same code differ in the stamp and agree in the sha: that is a redeploy of identical code, and the
sha says so. A changed module changes the sha, so a reader can tell new code from a new deploy of old code.

Usage:
  stamp_worker_build.py                 print the build it would write
  stamp_worker_build.py --write         stamp worker/madrid-live.deployed in place
  stamp_worker_build.py --payload P ... same, for another payload file
"""
import argparse
import datetime as dt
import hashlib
import os
import re
import subprocess
import sys

import worker_code_sha

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
BUILD_RE = worker_code_sha.BUILD_RE
BUILD_CODE_RE = worker_code_sha.BUILD_CODE_RE
TAG_RE = re.compile(r"^const BUILD_TAG='[^']*';$", re.M)


def modules(payload):
    """[(name, body)] for every module in the multipart payload, in the order it ships.

    One definition lives in scripts/worker_code_sha.py - owner 2026-12-16 18:21: this file and
    stamp_the_deployed_payload.py each had their own, they gave different numbers for one payload, and the two tests
    that read them could not both pass. Both call that one now.
    """
    return worker_code_sha.modules(payload)


def code_sha(payload):
    """The sha256 of the module bodies alone. See scripts/worker_code_sha.py for the rule."""
    return worker_code_sha.code_sha(payload)


def commit():
    forced = os.environ.get('MR_COMMIT')
    if forced:
        return forced[:8]
    try:
        return subprocess.check_output(['git', '-C', ROOT, 'rev-parse', '--short', 'HEAD'],
                                       stderr=subprocess.DEVNULL).decode().strip() or 'nogit'
    except (OSError, subprocess.CalledProcessError):
        return 'nogit'


def tag(payload):
    m = re.search(r"^const BUILD_TAG='([^']*)';$", payload, re.M)
    if m:
        return m.group(1)
    m = BUILD_RE.search(payload)
    if not m:
        return ''
    tail = m.group(0).split('#', 1)[1].rstrip("';") if '#' in m.group(0) else ''
    # a stamped build is `<stamp>#<sha>#<commit>#<tag>`: the tag is everything after the commit, so re-stamping
    # cannot grow the string by keeping the previous stamp as if it were the tag.
    parts = tail.split('#')
    if len(parts) >= 3:
        return '#'.join(parts[2:])
    if len(parts) == 2:
        # Owner 2026-12-16 15:40Z, measured: a three-segment tag `<stamp>#<sha>#<tag>` - the shape a hand stamp
        # left on the route - arrives here as `<sha>#<tag>`, and returning it whole put the previous sha into the
        # new tag: 2026-12-16T15:38Z#f39077ca#f0d0eb207#36bf3498#every-stored-log-names-the-build-that-wrote-it.
        # One build naming itself after two. The sha is not part of the tag.
        return parts[1]
    return tail


def build_string(payload, now=None, slug=None):
    sha = code_sha(payload)[:8]
    com = commit()
    stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime('%Y-%m-%dT%H:%MZ')
    # Owner 2026-12-16 15:40 (parent): the tag names the change that was made, so the slug is given, not inherited
    # from whatever the payload carried. A build that keeps the previous slug names the wrong change.
    tail = slug if slug is not None else tag(payload)
    return '%s#%s#%s%s' % (stamp, sha, com, ('#' + tail) if tail else ''), sha, com


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--payload', default=PAYLOAD)
    ap.add_argument('--slug', default=None, help='the change this build is; omit to keep the payload\'s own')
    args = ap.parse_args()
    payload = open(args.payload, encoding='utf-8', newline='').read()
    built, sha, com = build_string(payload, slug=args.slug)
    print('code sha %s | commit %s | build %s' % (sha, com, built))
    if not args.write:
        return 0
    if not BUILD_RE.search(payload):
        print('REFUSING: no `const BUILD=...;` line in the payload, so there is nothing to stamp')
        return 2
    new = BUILD_RE.sub("const BUILD='%s';" % built, payload, count=1)
    if "const BUILD_CODE=" not in new:
        new = new.replace("const BUILD='%s';" % built,
                          "const BUILD='%s';\nconst BUILD_CODE='%s';" % (built, sha), 1)
    else:
        new = re.sub(r"^const BUILD_CODE='[^']*';$", "const BUILD_CODE='%s';" % sha, new, count=1, flags=re.M)
    with open(args.payload, 'w', encoding='utf-8', newline='') as f:
        f.write(new)
    print('stamped %s' % args.payload)
    return 0


if __name__ == '__main__':
    sys.exit(main())

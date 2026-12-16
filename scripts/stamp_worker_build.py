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

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
BUILD_RE = re.compile(r"^const BUILD='[^']*';$", re.M)
BUILD_CODE_RE = re.compile(r"^const BUILD_CODE='[^']*';$", re.M)
TAG_RE = re.compile(r"^const BUILD_TAG='[^']*';$", re.M)


def modules(payload):
    """[(name, body)] for every module in the multipart payload, in the order it ships."""
    out = []
    for part in payload.split('\n--'):
        m = re.search(r'name="([^"]+)"', part)
        if not m:
            continue
        body = part.split('\n\n', 1)[1] if '\n\n' in part else ''
        out.append((m.group(1), body))
    return out


def code_sha(payload):
    """The hash of the shipped code, with the BUILD line taken out so the stamp is not part of what it hashes."""
    # a file read in text mode and the same file read with newline='' are two different byte strings when the payload
    # carries a CRLF anywhere, and the sha has to be one number whichever way the caller opened it (measured
    # 2026-12-14: 419e9b12 and 0bf260c7 for one file, because one call translated line endings and the other did not).
    payload = payload.replace('\r\n', '\n').replace('\r', '\n')
    normalised = BUILD_RE.sub("const BUILD='<stamped>';", payload)
    # the code line this script writes is normalised too, or the second stamp hashes the first stamp's output and
    # every stamp invents a new sha for the same code (measured 2026-12-14: aa3539df then 8b19167a, same bytes).
    normalised = BUILD_CODE_RE.sub("const BUILD_CODE='<sha>';", normalised)
    h = hashlib.sha256()
    for name, body in modules(normalised):
        h.update(name.encode('utf-8') + b'\0' + body.encode('utf-8') + b'\0')
    return h.hexdigest()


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

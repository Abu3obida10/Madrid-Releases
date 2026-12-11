#!/usr/bin/env python3
"""A merge cycle that says it changed match_channels.json must have landed the file it describes.

Owner 2026-12-11 (parent): on 2026-12-11 the 06:24 cycle wrote match_channels.json, logged that it wrote it, and the
log reached main while the file did not. Nothing noticed, because the numbers agreed - `changes: 0` in that cycle, so
a log describing a file that never landed looked exactly like a log describing a file that did.

The rule that separates the two cases is narrower than "the shas must be equal":

  * a log entry with `changes: 0` may describe a file that has since moved on. A later writer legitimately produces
    a different file than an earlier log describes - measured on 2026-12-11: the log at 09:20:47Z described
    fd45b4df..., the publisher rewrote the file at 09:56:27Z and main carries 6047627a.... That pair is innocent.
  * a log entry with `changes: 1` or more may not. If a cycle says it changed the file and the file on main carries a
    different sha than the one the log recorded, that change did not land.

It reads both files from one revision, `origin/main` by default, because before the push the local file is by
definition the one being sent and the comparison means nothing.

Usage:  python3 scripts/channel_merge_log_agrees.py [--rev origin/main] [--file match_channels.json]
                                                     [--log channel_merge_log.json]
Exit:   0 when the pair agrees or the cycle changed nothing; 1 with both shas when a change did not land.
"""
import argparse
import hashlib
import json
import subprocess
import sys


def read(rev, path):
    """The bytes of `path` at `rev`, or from the working tree when rev is empty."""
    if not rev:
        with open(path, 'rb') as fh:
            return fh.read()
    out = subprocess.run(['git', 'show', '%s:%s' % (rev, path)], capture_output=True)
    if out.returncode != 0:
        raise SystemExit('cannot read %s at %s: %s' % (path, rev, out.stderr.decode('utf-8', 'replace').strip()))
    return out.stdout


def check(file_bytes, log_doc):
    """(ok, message). ok is False only when a cycle that changed the file left it unlanded."""
    described = (log_doc or {}).get('describes_sha256')
    changes = ((log_doc or {}).get('counts') or {}).get('changes')
    actual = hashlib.sha256(file_bytes).hexdigest()
    if not described:
        return True, ('the merge log names no sha, so there is nothing to compare; it says run_at %s'
                      % ((log_doc or {}).get('run_at') or 'nothing'))
    if described == actual:
        return True, 'the merge log describes the file on this revision (%s)' % actual[:12]
    if not changes:
        return True, ('the merge log describes %s and the file is %s, and the cycle reported changes: 0 - a later '
                      'writer legitimately moved the file, so there is nothing to prove here'
                      % (described[:12], actual[:12]))
    return False, ('the merge log says it changed the file (changes: %s) and describes %s, but the file on this '
                   'revision is %s: that change did not land' % (changes, described, actual))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--rev', default='origin/main', help='revision to read both files from (empty for the tree)')
    ap.add_argument('--file', default='match_channels.json')
    ap.add_argument('--log', default='channel_merge_log.json')
    a = ap.parse_args(argv)
    ok, msg = check(read(a.rev, a.file), json.loads(read(a.rev, a.log) or b'{}'))
    print(('ok   ' if ok else '::error::') + msg)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

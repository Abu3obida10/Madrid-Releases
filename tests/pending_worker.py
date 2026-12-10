"""The worker source as it would be if every patch in worker/pending/ were deployed.

`worker/madrid-live.deployed` is the payload the live worker is running, byte for byte - nothing else. A change that
has been written but not deployed is a patch in `worker/pending/`, applied here on the payload. A test that describes
such a change reads the source through this module instead of reading the payload directly, so the payload keeps
matching the worker and the change stays visible as something still to deploy.

Owner 2026-12-10 (parent): the committed file had drifted into a fork of the live worker, and tests pinned the fork's
unpublished code as if it were running. A pending patch may add names and change lines; it may not remove a name the
live worker has, and `tests/test_live_worker_payload_is_the_live_one.py` fails if one does.
"""
import hashlib
import os
import re
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
PENDING = os.path.join(ROOT, 'worker', 'pending')


def patches():
    if not os.path.isdir(PENDING):
        return []
    return [os.path.join(PENDING, f) for f in sorted(os.listdir(PENDING)) if f.endswith('.patch')]


def apply_one(payload, patch):
    """One patch applied to the payload bytes in a scratch tree, or AssertionError naming the patch."""
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, 'worker'))
        target = os.path.join(td, 'worker', 'madrid-live.deployed')
        with open(target, 'wb') as fh:
            fh.write(payload)
        r = subprocess.run(['git', 'apply', '-p1', patch], cwd=td, capture_output=True)
        if r.returncode != 0:
            raise AssertionError('patch does not apply: %s\n%s' % (patch, r.stderr.decode()[:600]))
        with open(target, 'rb') as fh:
            return fh.read()


def payload(with_pending=True):
    with open(PAYLOAD, 'rb') as fh:
        data = fh.read()
    if not with_pending:
        return data
    for p in patches():
        data = apply_one(data, p)
    return data


def source(with_pending=True):
    return payload(with_pending).decode('utf-8', 'replace')


CLOSING = rb'\r?\n--[0-9a-zA-Z]{20,}--\s*$'


def parts(data):
    """[(module name, sha256 of its bytes)] for a multipart worker payload, the way the meta is computed.

    The closing delimiter rides on the last part, and its boundary string is random in every response. Left in, the
    last module's hash moves on every pull of the same code - so the recorded hash could never be compared with the
    worker, and the one module that matters most (worker.js) was the one nobody could check.
    """
    out = []
    for chunk in re.split(rb'(?m)^--[0-9a-zA-Z]{20,}\r?\n', data):
        if b'name="' not in chunk:
            continue
        head, _, body = chunk.partition(b'\r\n\r\n') if b'\r\n\r\n' in chunk else chunk.partition(b'\n\n')
        nm = re.search(rb'name="([^"]+)"', head)
        if not nm:
            continue
        body = re.sub(CLOSING, b'', body).rstrip(b'\r\n')
        out.append((nm.group(1).decode(), hashlib.sha256(body).hexdigest()))
    return out


def names(src):
    """Top-level function and const names - the shape the drift between the fork and the live worker was measured in."""
    return (set(re.findall(r'(?:^|\n)(?:async )?function ([A-Za-z_$][\w$]*)\(', src))
            | set(re.findall(r'(?:^|\n)const ([A-Za-z_$][\w$]*)\s*=', src)))

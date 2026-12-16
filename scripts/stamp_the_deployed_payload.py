"""Stamp the deployed payload's BUILD and BUILD_CODE from its own bytes, and record what the API actually took.

Why this exists (2026-12-15, parent 16:30 Cairo): `BUILD_CODE` was a hand-kept constant, so a rebuilt payload kept the
old code while `BUILD` moved. `/debug` then named a build the payload was not, and the build name is the only thing a
reader has to tell one deploy from the next. The code is now derived from the modules it stamps, so it cannot drift
again, and a payload that carries no `BUILD_CODE` line fails here instead of shipping a lying stamp.

Two jobs, because they are one fact (what is live) recorded twice:

    # 1. stamp a body before uploading it
    python3 scripts/stamp_the_deployed_payload.py --payload IN.bin --out OUT.bin \
        --build-ts 2026-12-15T14:35Z --slug live-count-in-play-now-mirror-300

    # 2. record the body the API accepted, with the etag it returned
    python3 scripts/stamp_the_deployed_payload.py --record-meta --payload OUT.bin \
        --meta worker/madrid-live.meta.json --etag <etag> --taken-at-utc 2026-12-15T14:36:00Z
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

import worker_code_sha

CODE_PLACEHOLDER = b'@BUILD_CODE@'
BUILD_PLACEHOLDER = b'@BUILD@'

# Owner 2026-12-16 18:21 (parent): written into the meta record from here, so the record states the rule the code
# actually applies. The previous text described a worker-module-only sha, which is what made three functions and two
# tests disagree about one payload.
BUILD_TAG_RULE = (
    "the tag is <UTC>#<code sha8>#<commit>#<change name>, and code sha8 is the first eight hex digits of "
    "sha256 over every module body in the payload, in shipping order, with the BUILD and BUILD_CODE lines "
    "normalised out and CRLF folded to LF. It is the code alone: the BUILD line and the metadata part are not in "
    "it, so re-stamping the same code keeps the number and a changed byte of code moves it. "
    "scripts/worker_code_sha.py is the one definition; both stampers call it."
)


def split_parts(raw: bytes):
    """Split a multipart deploy body into [(name, body)], dropping the delimiters and their line endings."""
    boundary = raw.split(b'\n', 1)[0].rstrip(b'\r')
    if not boundary.startswith(b'--'):
        raise SystemExit('not a multipart body: first line is not a delimiter')
    parts = []
    for chunk in raw.split(boundary)[1:]:
        # Owner 2026-12-16 15:34Z, measured: the committed artifact ends with the closing delimiter followed by a
        # bare newline, so the last chunk is a single newline - not `--` - and this loop fell into it and raised
        # "part with no header separator" on worker/madrid-live.deployed itself. The tool could not read the file it
        # exists to stamp. A chunk that carries no header separator and no content is the closing delimiter's tail.
        if chunk.startswith(b'--') or not chunk.strip():
            continue
        if chunk[:2] == b'\r\n':
            chunk = chunk[2:]
        elif chunk[:1] == b'\n':
            chunk = chunk[1:]
        head, sep, body = chunk.partition(b'\n\n')
        if not sep:
            head, sep, body = chunk.partition(b'\r\n\r\n')
        if not sep:
            raise SystemExit('part with no header separator')
        m = re.search(rb'name="([^"]+)"', head)
        if not m:
            raise SystemExit('part with no name: %r' % head[:120])
        if body.endswith(b'\r\n'):
            body = body[:-2]
        elif body.endswith(b'\n'):
            body = body[:-1]
        parts.append((m.group(1).decode(), body))
    return boundary.split(b'\r\n')[0], parts


def join_parts(boundary: bytes, parts) -> bytes:
    """Rebuild the body the way the committed artifact is stored: LF framing, metadata first, one part per module."""
    out = bytearray()
    for name, body in parts:
        out += boundary + b'\n'
        if name == 'metadata':
            out += b'Content-Disposition: form-data; name="metadata"\nContent-Type: application/json\n\n'
        else:
            out += b'Content-Disposition: form-data; name="' + name.encode() + b'"\n\n'
        out += body + b'\n'
    out += boundary + b'--\n'
    return bytes(out)


def build_code(payload: bytes) -> str:
    """The payload's own fingerprint: every module body, with both stamp lines blanked.

    Owner 2026-12-16 18:21 (parent): BUILD_CODE describes the CODE, and the code is the modules - not the BUILD line
    and not the metadata. This used to hash the worker module alone, so it and stamp_worker_build.code_sha named two
    different numbers for one payload and the two tests that read them could not both pass. It calls the one
    definition in scripts/worker_code_sha.py now: measured on the payload deployed at 15:40Z, the module-only sha is
    `f39077ca`, which is exactly the BUILD_CODE that payload carries.
    """
    return worker_code_sha.code_sha(payload.decode('utf-8', 'surrogateescape'))[:8]


def stamp(raw: bytes, build_ts: str, slug: str):
    """Set BUILD and BUILD_CODE in the worker module. Returns (body, build, code)."""
    boundary, parts = split_parts(raw)
    index = [n for n, _ in parts].index('worker.js')
    worker = parts[index][1]
    if worker.count(b'BUILD_CODE=') != 1:
        raise SystemExit('the worker module must carry exactly one BUILD_CODE line, found %d' % worker.count(b'BUILD_CODE='))
    code = build_code(raw)
    build = '%s#%s#%s' % (build_ts, code, slug)
    worker = re.sub(rb"const BUILD='[^']*';", b"const BUILD='" + build.encode() + b"';", worker, count=1)
    worker = re.sub(rb"const BUILD_CODE='[^']*';", b"const BUILD_CODE='" + code.encode() + b"';", worker, count=1)
    parts[index] = ('worker.js', worker)
    return join_parts(boundary, parts), build, code


def module_hashes(parts):
    """The hash the payload test computes: the part body with every trailing CR/LF removed.

    A module whose body ends with a blank line hashes differently under a one-newline strip, and that is exactly how
    `goals_merge.js` came out as 9305bcae in the meta while the payload held b85e9f30 (parent, 2026-12-15 16:47). The
    rule is the one `worker/madrid-live.meta.json` documents in `module_hash_rule`, so both sides strip the same way.
    """
    return [{'name': n, 'sha256': hashlib.sha256(b.rstrip(b'\r\n')).hexdigest()} for n, b in parts if n != 'metadata']


def record_meta(meta: dict, raw: bytes, build: str, etag: str, taken_at_utc: str) -> dict:
    """One entry per deploy: what was uploaded, what the API called it, and the entry it replaced kept as history."""
    _boundary, parts = split_parts(raw)
    out = dict(meta)
    previous = {k: meta.get(k) for k in ('sha256', 'bytes', 'build')}
    previous['recorded_at_utc'] = meta.get('taken_at_utc')
    # Owner 2026-12-16 18:32, measured: five entries in this history carried `deployed_at_utc` and no
    # `recorded_at_utc`, written by an older path, so `test_the_payload_is_not_one_we_already_superseded` raised
    # KeyError instead of checking them. One shape for an entry: the time it was recorded is filled from the deploy
    # time it does carry, and nothing is invented when it carries neither.
    history = []
    for s in (meta.get('superseded') or []):
        s = dict(s)
        if 'recorded_at_utc' not in s and s.get('deployed_at_utc'):
            s['recorded_at_utc'] = s['deployed_at_utc']
        history.append(s)
    # Owner 2026-12-16 18:33, measured: running --record-meta twice on the same payload prepended the entry it had
    # just written, so the live payload's own sha landed in its own `superseded` list and
    # test_the_payload_is_not_one_we_already_superseded read it as "an older worker was put back". A record of what
    # this payload replaced does not include itself.
    own = hashlib.sha256(raw).hexdigest()
    superseded = ([previous] if previous.get('sha256') != own else []) + [h for h in history if h.get('sha256') != own]
    out.update({
        'sha256': hashlib.sha256(raw).hexdigest(),
        'bytes': len(raw),
        'build': build,
        'etag': etag,
        'taken_at_utc': taken_at_utc,
        'deployed_at_utc': taken_at_utc,
        'modules': module_hashes(parts),
        'superseded': superseded,
        'build_tag_rule': BUILD_TAG_RULE,
        'code_sha_rule': 'modules only, see BUILD_TAG_RULE',
    })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    ap.add_argument('--build-ts')
    ap.add_argument('--slug')
    ap.add_argument('--record-meta', action='store_true')
    ap.add_argument('--refresh-modules', action='store_true')
    ap.add_argument('--meta')
    ap.add_argument('--etag')
    ap.add_argument('--taken-at-utc')
    ap.add_argument('--version-number', type=int)
    ap.add_argument('--version-id')
    ap.add_argument('--deployment-id')
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read()

    if a.refresh_modules:
        if not a.meta:
            raise SystemExit('--refresh-modules needs --meta')
        _b, parts = split_parts(raw)
        meta = json.load(open(a.meta))
        before = {m['name']: m['sha256'] for m in meta.get('modules') or []}
        meta['modules'] = module_hashes(parts)
        open(a.meta, 'w').write(json.dumps(meta, indent=2, ensure_ascii=False) + '\n')
        for m in meta['modules']:
            if before.get(m['name']) != m['sha256']:
                print('module %s: %s -> %s' % (m['name'], (before.get(m['name']) or 'absent')[:12], m['sha256'][:12]))
        print('modules refreshed: %d, changed %d' % (len(meta['modules']), sum(1 for m in meta['modules'] if before.get(m['name']) != m['sha256'])))
        return 0

    if a.record_meta:
        if not (a.meta and a.etag and a.taken_at_utc):
            raise SystemExit('--record-meta needs --meta, --etag and --taken-at-utc')
        _b, parts = split_parts(raw)
        worker = dict(parts)['worker.js']
        m = re.search(rb"const BUILD='([^']*)';", worker)
        if not m:
            raise SystemExit('the payload carries no BUILD line')
        build = m.group(1).decode()
        meta = json.load(open(a.meta))
        new = record_meta(meta, raw, build, a.etag, a.taken_at_utc)
        # Owner 2026-12-16 18:21: what the API called the version it took is part of "what is live", and it was being
        # typed into this file by hand and left stale at 405 while 415 was serving. Recorded from the API's answer.
        if a.version_number is not None:
            new['version'] = a.version_number
        if a.version_id:
            new['version_id'] = a.version_id
        if a.deployment_id:
            new['deployment_id'] = a.deployment_id
        open(a.meta, 'w').write(json.dumps(new, indent=2, ensure_ascii=False) + '\n')
        print('meta: build %s | sha256 %s | bytes %d | superseded %d' % (build, new['sha256'][:12], new['bytes'], len(new['superseded'])))
        return 0

    if not (a.out and a.build_ts and a.slug):
        raise SystemExit('stamping needs --out, --build-ts and --slug')
    body, build, code = stamp(raw, a.build_ts, a.slug)
    open(a.out, 'wb').write(body)
    print('stamped: BUILD %s' % build)
    print('stamped: BUILD_CODE %s' % code)
    print('stamped: %d bytes sha256 %s' % (len(body), hashlib.sha256(body).hexdigest()))
    return 0


if __name__ == '__main__':
    sys.exit(main())

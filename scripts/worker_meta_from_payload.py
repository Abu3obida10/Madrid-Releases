"""Generate `worker/madrid-live.meta.json` from the payload, so the record cannot drift from the file.

Owner 2026-12-13 (parent): the meta said `build 2026-12-13T02:12Z#channel-aging` while the payload in the
tree carried `2026-12-13T11:37Z#ml-base-after-__b+cards-merge`. `sha256` and `bytes` were right, because they
are the two a person recomputes; `build` was wrong, because it was typed. Anything reading the meta to answer
"what is deployed" got the wrong answer.

The meta is not deletable: `scripts/feed_gate/validate_feeds.py` measures the payload against it and
`scripts/verify_worker_build.py` reads its build tag. So it is generated here, from the file, on every deploy:
`sha256`, `bytes`, `modules` and `build` are derived; the history fields are carried over. A value that is
derived cannot be stale, and `tests/test_the_worker_meta_matches_the_payload.py` fails if the committed meta
is not what this module produces from the committed payload.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
META = os.path.join(ROOT, 'worker', 'madrid-live.meta.json')

# The closing delimiter rides on the last part, and its boundary string is random in every response. Left in, the
# last module's hash moves on every pull of the same code.
CLOSING = rb'\r?\n--[0-9a-zA-Z]{20,}--\s*$'


def parts(payload):
    """[(module name, sha256 of its bytes)] for a multipart worker payload."""
    out = []
    for chunk in re.split(rb'(?m)^--[0-9a-zA-Z]{20,}\r?\n', payload):
        if b'name="' not in chunk:
            continue
        head, _, body = chunk.partition(b'\r\n\r\n') if b'\r\n\r\n' in chunk else chunk.partition(b'\n\n')
        name = re.search(rb'name="([^"]+)"', head)
        if not name:
            continue
        body = re.sub(CLOSING, b'', body).rstrip(b'\r\n')
        module = name.group(1).decode()
        if module == 'metadata':
            # the metadata part is the upload's own description, not a module the worker runs
            continue
        out.append((module, hashlib.sha256(body).hexdigest()))
    return out


def build_tag(payload):
    """The BUILD constant the worker reports on /debug, read out of the payload itself."""
    found = re.search(rb"const BUILD='([^']+)'", payload)
    return found.group(1).decode() if found else None


def build_meta(payload, meta):
    """The meta this payload implies, with the history fields carried over from `meta`."""
    out = dict(meta)
    out['sha256'] = hashlib.sha256(payload).hexdigest()
    out['bytes'] = len(payload)
    out['modules'] = [{'name': name, 'sha256': digest} for name, digest in parts(payload)]
    tag = build_tag(payload)
    if tag:
        out['build'] = tag
    return out


def dumps(meta):
    return json.dumps(meta, ensure_ascii=False, indent=1) + '\n'


def regenerate(payload_path=PAYLOAD, meta_path=META, now=None):
    """Rewrite the meta from the payload. Returns the meta written."""
    with open(payload_path, 'rb') as handle:
        payload = handle.read()
    with open(meta_path, encoding='utf-8') as handle:
        meta = json.load(handle)
    before = (meta.get('sha256'), meta.get('bytes'), meta.get('build'))
    out = build_meta(payload, meta)
    after = (out['sha256'], out['bytes'], out['build'])
    if before[0] != after[0]:
        # A new payload: the one the file used to describe is history, not the record of what is deployed.
        superseded = list(out.get('superseded') or [])
        superseded.insert(0, {'sha256': before[0], 'bytes': before[1],
                              'recorded_at_utc': now or out.get('taken_at_utc'),
                              'build': before[2],
                              'why': 'replaced by the payload committed at %s' % (now or out.get('taken_at_utc'))})
        out['superseded'] = superseded
    with open(meta_path, 'w', encoding='utf-8') as handle:
        handle.write(dumps(out))
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    meta = regenerate()
    print('worker/madrid-live.meta.json: %d bytes, sha256 %s, build %s, %d module(s)'
          % (meta['bytes'], meta['sha256'][:8], meta.get('build'), len(meta.get('modules') or [])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

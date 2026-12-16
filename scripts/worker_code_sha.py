"""The one fingerprint of a worker payload's code.

Owner 2026-12-16 18:21 (parent): the repo had three functions for this and they gave three numbers for one payload -
`a15ee192`, `60350efe`, `3090c133` - and the two tests that read them could not both pass. The rule the owner set:

    BUILD_CODE describes the CODE. The code is the modules - not the BUILD line and not the metadata.
    The BUILD carries the time and the tag, so a fingerprint that includes it changes when the clock changes
    instead of when the code changes, and re-signing the same code would invent a new code sha.

So: hash every module body, in shipping order, with the BUILD and BUILD_CODE lines normalised out, CRLF folded to LF.
One function, `code_sha`, and both stampers call it instead of computing their own. Two stamps of the same code give
the same number; a changed byte of code gives a different one.
"""
import hashlib
import re

BUILD_RE = re.compile(r"^const BUILD='[^']*';$", re.M)
BUILD_CODE_RE = re.compile(r"^const BUILD_CODE='[^']*';$", re.M)


def modules(payload):
    """[(name, body)] for every module in the multipart payload, in the order it ships, metadata excluded."""
    out = []
    for part in payload.split('\n--'):
        m = re.search(r'name="([^"]+)"', part)
        if not m:
            continue
        body = part.split('\n\n', 1)[1] if '\n\n' in part else ''
        out.append((m.group(1), body))
    return [(n, b) for n, b in out if n != 'metadata']


def normalise(payload):
    """The payload as text with one line ending and both stamp lines held still."""
    payload = payload.replace('\r\n', '\n').replace('\r', '\n')
    payload = BUILD_RE.sub("const BUILD='<stamped>';", payload)
    return BUILD_CODE_RE.sub("const BUILD_CODE='<sha>';", payload)


def code_sha(payload):
    """The sha256 of the module bodies alone, in shipping order."""
    h = hashlib.sha256()
    for name, body in modules(normalise(payload)):
        h.update(name.encode('utf-8') + b'\0' + body.encode('utf-8') + b'\0')
    return h.hexdigest()


def code_sha8(payload):
    return code_sha(payload)[:8]

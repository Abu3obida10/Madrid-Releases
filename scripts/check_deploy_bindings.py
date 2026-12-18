#!/usr/bin/env python3
"""Refuse a worker payload whose own metadata does not carry the bindings the lane runs on.

Owner 2026-12-18 03:01 Cairo, after a measured incident: version c455a47b (2026-12-17T03:22:26Z, source api) was
published with only GH_TOKEN and PUBLISH_KEY - no `HUB` durable object and no `LIVE` kv namespace - and the worker
ran without its schedule and its KV for 118 s until d40522ac replaced it. A deploy that loses a binding is not a
deploy that failed: it is a deploy that succeeded and took the lane's state with it, and the only place to stop it
is before the bytes are sent, not on the dashboard afterwards.

The payload is the multipart body itself (the first line is its boundary, the `metadata` part names the bindings), so
the check reads exactly what is about to be uploaded - not a wrangler file, not a memory of what the bindings were.

Usage: check_deploy_bindings.py [--payload PATH]
Exit: 0 when every required binding is present with its id, 2 with the missing ones named, 3 when the payload cannot
be read at all (an unreadable payload is refused, never assumed good).
"""
import argparse
import json
import os
import sys

# (binding name, binding type, field that must be non-empty). HUB is the durable object that holds the lane's state
# and LIVE is the kv namespace the served files live in; both are named in the payload's own metadata.
REQUIRED = (
    ("HUB", "durable_object_namespace", "namespace_id"),
    ("LIVE", "kv_namespace", "namespace_id"),
)


def payload_metadata(text):
    """The JSON in the multipart part named `metadata`, or raise ValueError saying what was found instead."""
    first = text.split("\n", 1)[0].strip()
    if not first.startswith("--"):
        raise ValueError("the payload's first line is not a multipart boundary: %r" % first[:60])
    boundary = first
    for part in text.split(boundary):
        # The payload on disk is written with LF line endings and a sent body may carry CRLF, so the blank line
        # between a part's headers and its body is looked for in both spellings. A parser that only knows CRLF
        # refuses a good payload, and a check that refuses everything gets switched off.
        for sep in ("\r\n\r\n", "\n\n"):
            head, found, body = part.partition(sep)
            if found:
                break
        if not found:
            continue
        if 'name="metadata"' not in head:
            continue
        try:
            return json.loads(body.strip())
        except ValueError as exc:
            raise ValueError("the metadata part is not JSON: %s" % exc)
    raise ValueError("the payload carries no part named metadata")


def missing_bindings(meta):
    """The required bindings this metadata does not carry, each named with what is missing on it."""
    found = {}
    for b in meta.get("bindings") or []:
        if isinstance(b, dict) and b.get("name"):
            found[str(b["name"])] = b
    missing = []
    for name, kind, field in REQUIRED:
        b = found.get(name)
        if b is None:
            missing.append("%s (%s) is not in the payload" % (name, kind))
            continue
        if b.get("type") != kind:
            missing.append("%s is %r, not %s" % (name, b.get("type"), kind))
        elif not str(b.get(field) or "").strip():
            missing.append("%s carries no %s" % (name, field))
    return missing


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "worker", "madrid-live.deployed"))
    a = ap.parse_args(argv)
    try:
        with open(a.payload, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        meta = payload_metadata(text)
    except (OSError, ValueError) as exc:
        print("deploy: refusing the payload - %s" % exc, file=sys.stderr)
        return 3
    missing = missing_bindings(meta)
    if missing:
        print("deploy: refusing the payload - it would publish a worker without %s" % "; ".join(missing),
              file=sys.stderr)
        return 2
    names = ", ".join("%s=%s" % (b.get("name"), b.get("type")) for b in meta.get("bindings") or []
                      if isinstance(b, dict))
    print("deploy: bindings ok - %s" % names)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

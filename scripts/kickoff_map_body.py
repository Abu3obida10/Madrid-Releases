#!/usr/bin/env python3
"""Decide whether a freshly built kickoff_map is the same map as the one already on the base.

Owner 2026-12-09 (parent): the publish step in .github/workflows/kickoff-map.yml asked "did the
content change?" once, before its push-race retry, and the retry then committed whatever it had
built. At 02:21:50Z the retry rebuilt on the base that had just landed, produced a body
byte-identical to it with a fresh stamp, and committed it. feed-gate's stamp audit failed that
commit at step 4, and because the step that failed came first, step 5 "Validate the served feeds"
was skipped: on that tree the served feeds were never validated at all. A gate that goes red and
skips the check it exists to run is worse than no gate.

The comparison is the one the step already made, not a new one. The map's markers are stripped
with feed_stamp.body(), the same function scripts/stamp_audit.py compares with, so the publisher
and the audit cannot drift apart on what "the same map" means: a stamp that moves while the body
stands still is the same lie as a body that moves under a still stamp, only in the other
direction. Nothing here decides what to publish - it only answers the question, and it is a file
so that both callers run the same rule instead of two copies of it.

Exit: 0 the bodies are the same (nothing to publish), 1 they differ or the base cannot be read
and therefore cannot be called unchanged, 2 the built map could not be read.
"""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402

NEW_DEFAULT = os.path.join("pipeline", "out", "kickoff_map.json")
OLD_DEFAULT = "kickoff_map.json"


def _load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def same(new_path=NEW_DEFAULT, old_path=OLD_DEFAULT):
    """(verdict, line to print). True only when the two bodies are equal."""
    try:
        new = _load(new_path)
    except (IOError, OSError, ValueError) as e:
        return None, "cannot read the built map %s: %s" % (new_path, e)
    try:
        old = _load(old_path)
    except (IOError, OSError):
        # no map on the base is not a no-change run: there is everything to publish
        return False, "content changed (no map on the base)"
    except ValueError as e:
        # a base that does not parse cannot be called unchanged
        return False, "content changed (the map on the base does not parse: %s)" % e
    if feed_stamp.body(new) == feed_stamp.body(old):
        return True, "content unchanged"
    return False, "content changed"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--new", default=NEW_DEFAULT, help="the map this run built")
    ap.add_argument("--old", default=OLD_DEFAULT, help="the map on the base it would replace")
    args = ap.parse_args(argv)
    verdict, line = same(args.new, args.old)
    print(line)
    if verdict is None:
        return 2
    return 0 if verdict else 1


if __name__ == "__main__":
    sys.exit(main())

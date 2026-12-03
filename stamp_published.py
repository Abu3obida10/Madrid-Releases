#!/usr/bin/env python3
"""Stamp every published file with the completion time of the run that writes it.

A published file must describe its own freshness truthfully. Overlay files inherit the top-level stamp of the
file they were built on, so a correct row set can arrive carrying a stamp from the day before; that is what made
a live file look dead for six hours. The rule is one line: the stamp is this run's completion time, or the field
does not exist. Nothing else in the file is touched.
"""
import json
import subprocess
import sys
from datetime import datetime, timezone

STAMP_FIELDS = ("updated", "updated_at", "generated_at")

def _content(data):
    """The file without its stamp fields: what the stamp is supposed to be evidence of."""
    return {k: v for k, v in data.items() if k not in STAMP_FIELDS}


def _committed_content(path: str):
    try:
        raw = subprocess.run(["git", "show", "HEAD:" + path], capture_output=True, text=True, check=True).stdout
        data = json.loads(raw)
        return _content(data) if isinstance(data, dict) else None
    except Exception:
        return None


def stamp(path: str, when: str) -> str:
    """Returns "stamped", "unchanged" or "skipped".

    A commit that only rewrites a stamp is not evidence of anything, so a file whose content did not change is
    left exactly as it is and is not committed. The stamp therefore means: this run produced different content.
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not any(f in data for f in STAMP_FIELDS):
        return "skipped"
    fresh = json.loads(json.dumps(data))
    for field in STAMP_FIELDS:
        if field in fresh:
            fresh[field] = when
    # the comparison is against what is committed, not against the file as it sits on disk: a delivered file
    # that differs from HEAD is new content and earns a stamp, and one that matches HEAD is left alone
    previous = _committed_content(path)
    if previous is not None and _content(fresh) == previous:
        return "unchanged"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(fresh, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return "stamped"

if __name__ == "__main__":
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = {p: stamp(p, when) for p in sys.argv[1:]}
    stamped = [p for p, r in results.items() if r == "stamped"]
    print(when + " stamped: " + (", ".join(stamped) if stamped else "nothing (no content changed)"))

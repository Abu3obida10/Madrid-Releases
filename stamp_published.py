#!/usr/bin/env python3
"""Stamp every published file with the completion time of the run that writes it.

A published file must describe its own freshness truthfully. Overlay files inherit the top-level stamp of the
file they were built on, so a correct row set can arrive carrying a stamp from the day before; that is what made
a live file look dead for six hours. The rule is one line: the stamp is this run's completion time, or the field
does not exist. Nothing else in the file is touched.
"""
import json
import sys
from datetime import datetime, timezone

STAMP_FIELDS = ("updated", "updated_at", "generated_at")

def stamp(path: str, when: str) -> bool:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        return False
    touched = False
    for field in STAMP_FIELDS:
        if field in data:
            data[field] = when
            touched = True
    if touched:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return touched

if __name__ == "__main__":
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed = [p for p in sys.argv[1:] if stamp(p, when)]
    print(when + " stamped: " + ", ".join(changed))

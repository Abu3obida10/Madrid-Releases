#!/usr/bin/env python3
"""canon_unresolved_flag.py - recompute canon_unresolved from the sides, every cycle.

The flag in match_channels was written once, when a side could not be resolved, and
never cleared. Rows whose sides were later filled kept `canon_unresolved: true`, so a
QA gate reading the flag fails on rows that are actually fine (5 rows in the
2026-12-06T03:41 publication, including ajax-amsterdam|fc-utrecht).

The flag must be derived, not remembered:

  canon_unresolved = any side of `canon` still starts with `n:`

A side with an id (ys:, fm:, or any other <source>:<id>) is resolved. A row whose canon
is missing or not three parts keeps whatever it had and is reported separately, so the
flag is never silently invented for a row nobody can read.

Usage:
  python3 scripts/canon_unresolved_flag.py                # report
  python3 scripts/canon_unresolved_flag.py --patch PATH    # write the change set
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rows_of(doc):
    if isinstance(doc, dict):
        for key in ("channels", "matches"):
            if key in doc:
                return doc[key]
    return doc


def compute(canon):
    """True when at least one side is still a name; None when the canon is unreadable."""
    if not isinstance(canon, str):
        return None
    parts = canon.split("|")
    if len(parts) != 3:
        return None
    return any(p.startswith("n:") for p in parts[1:])


def reconcile(row):
    """returns (current, computed) or None when nothing can be decided."""
    got = compute(row.get("canon"))
    if got is None:
        return None
    stored = row.get("canon_unresolved")
    if stored is None:
        stored = False
    return bool(stored), got


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--channels", default=os.path.join(ROOT, "match_channels.json"))
    ap.add_argument("--patch", default=None)
    ap.add_argument("--write", action="store_true",
                    help="apply the change set to the channels file (by match_key, with a precondition on the canon "
                         "the report was computed from); without it the step only reports")
    a = ap.parse_args(argv)

    doc = json.load(open(a.channels, encoding="utf-8"))
    rows = rows_of(doc)

    ops, unreadable = [], []
    for r in rows:
        res = reconcile(r)
        if res is None:
            unreadable.append(r.get("match_key"))
            continue
        stored, computed = res
        if stored != computed:
            ops.append({"match_key": r.get("match_key"), "canon": r.get("canon"),
                        "canon_unresolved_before": stored, "set_canon_unresolved": computed,
                        "why": "derived from the sides: " + ("a side is still n:" if computed else "every side carries an id")})

    still_true = sum(1 for r in rows if reconcile(r) and reconcile(r)[1])
    report = {
        "generated_at": doc.get("updated_at") if isinstance(doc, dict) else None,
        "channels_sha256": hashlib.sha256(open(a.channels, "rb").read()).hexdigest(),
        "summary": {"rows": len(rows), "flag_changes": len(ops),
                    "canon_unresolved_true_after": still_true,
                    "canon_unresolved_true_before": sum(1 for r in rows if r.get("canon_unresolved") is True),
                    "unreadable_canon": len(unreadable)},
        "ops": ops,
        "unreadable_canon": unreadable,
    }
    print(json.dumps(report["summary"], ensure_ascii=False))
    for o in ops:
        print("  CLEAR %-46s %s -> %s" % (o["match_key"][:46], o["canon_unresolved_before"], o["set_canon_unresolved"]))
    if a.patch:
        json.dump(report, open(a.patch, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("wrote", a.patch)
    if a.write and ops:
        by = {r.get("match_key"): r for r in rows}
        applied = refused = 0
        for o in ops:
            r = by.get(o["match_key"])
            if r is None or (r.get("canon") or "") != (o.get("canon") or ""):
                refused += 1
                continue
            r["canon_unresolved"] = o["set_canon_unresolved"]
            applied += 1
        if applied:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import feed_stamp
            feed_stamp.save_feed(a.channels, doc,
                                 scope=feed_stamp.scope_for(a.channels, 'canon_unresolved_flag'))
        print("canon_unresolved_flag: %d flag(s) rewritten, %d refused (canon moved since the report)" % (applied, refused))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

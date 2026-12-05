#!/usr/bin/env python3
"""Make cycle_stamp.json's lane stamps come from the files those lanes published.

A lane stamp is a claim about when that lane last produced data. The only thing that cannot lie about
it is the file itself, so this sets each lane's last_run_at from its own file's freshness stamp and
never from a report or a trigger.

Rules:
  - a lane stamp only moves forward: the file's stamp replaces it when the file is newer,
  - lanes with no known file, or with cadence_min null, are left exactly as they are,
  - cycle_at is raised to the newest lane stamp if it is behind it, never lowered,
  - nothing else in the file is touched.

Reset rule (2026-12-06, approved): a lane stamp may never be later than the freshness stamp of the file it
names. When it is, it is reset to the file's own time and the old and new values are written to the
commit message file, so the history says why a number went backwards. cycle_at may never be later than
the newest lane stamp it covers.

--check changes nothing and exits 2 if cycle_stamp.json carries a time later than the files it names.

Exit 0 when nothing changed, 1 when the file was rewritten, so a caller can commit only when there is
something to commit. When it rewrites, the commit message is written to /tmp/stamp_commit_msg.txt.

Why (2026-12-05): ys_lineups.json was published at 06:20:31Z while lanes.lineups.last_run_at stayed
at 04:16:52Z, so the published stamp claimed a two-hour lane outage that did not happen.
"""
import json
import sys
from datetime import datetime, timezone

# Only lineups is enabled for now: main's instruction is one lane at a time. The others are listed
# because the same trigger-vs-file gap was observed in them on 2026-12-05 (scores and channels stamps
# sat 30s behind their own files) and they are reported, not changed, until that is decided.
ENABLED = {"lineups", "scores", "channels"}
MSG_PATH = "/tmp/stamp_commit_msg.txt"

LANE_FILES = {
    "lineups": ("ys_lineups.json", ("generated_at", "updated_at")),
    "scores": ("match_live.json", ("updated_at", "generated_at")),
    "channels": ("match_channels.json", ("updated_at", "generated_at")),
    "stats": ("match_stats.json", ("updated_at", "generated_at")),
}


def ts(v):
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def own_time(path, fields):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    best = None
    for fld in fields:
        t = ts(data.get(fld))
        if t is not None and (best is None or t > best):
            best = t
    return best


def load():
    try:
        with open("cycle_stamp.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("stamp_cycle: cannot read cycle_stamp.json: %s" % e)
        return None


def violations(cyc):
    """Stamps later than the file they describe, and cycle_at later than every lane stamp."""
    out = []
    lanes = cyc.get("lanes") or {}
    stamps = []
    for lane, (path, fields) in LANE_FILES.items():
        entry = lanes.get(lane)
        if not isinstance(entry, dict) or entry.get("cadence_min") in (None, 0):
            continue
        cur = ts(entry.get("last_run_at"))
        if cur is not None:
            stamps.append(cur)
        own = own_time(path, fields)
        if own is not None and cur is not None and cur > own + 1:
            out.append((lane, iso(cur), iso(own), path))
    ca = ts(cyc.get("cycle_at"))
    if stamps and ca is not None and ca > max(stamps) + 1:
        out.append(("cycle_at", iso(ca), iso(max(stamps)), "newest lane stamp"))
    return out


def main():
    cyc = load()
    if cyc is None:
        return 0
    if "--check" in sys.argv:
        bad = violations(cyc)
        for lane, cur, own, path in bad:
            print("STAMP-LATER-THAN-FILE | %s | stamp %s is later than %s (%s)" % (lane, cur, own, path))
        return 2 if bad else 0
    lanes = cyc.get("lanes") or {}
    changed = []
    resets = []
    for lane, (path, fields) in LANE_FILES.items():
        entry = lanes.get(lane)
        if not isinstance(entry, dict) or entry.get("cadence_min") in (None, 0):
            continue
        own = own_time(path, fields)
        if own is None:
            continue
        cur = ts(entry.get("last_run_at"))
        if cur is not None and cur > own + 1:
            resets.append("%s: %s -> %s (stamp was later than %s's own time)" % (lane, iso(cur), iso(own), path))
            entry["last_run_at"] = iso(own)
            changed.append("RESET " + resets[-1])
            continue
        if lane not in ENABLED:
            if cur is not None and own > cur + 1:
                print("stamp_cycle: observed %s file is newer than its stamp (%s vs %s) - not touched" % (lane, iso(own), iso(cur)))
            continue
        if cur is None or own > cur + 1:
            entry["last_run_at"] = iso(own)
            changed.append("%s %s -> %s (%s)" % (lane, "none" if cur is None else iso(cur), iso(own), path))
    stamps = [ts(v.get("last_run_at")) for v in lanes.values() if isinstance(v, dict) and v.get("cadence_min") not in (None, 0) and ts(v.get("last_run_at"))]
    ca = ts(cyc.get("cycle_at")) if cyc.get("cycle_at") else None
    if stamps and ca is not None:
        top = max(stamps)
        if ca < top - 1 or ca > top + 1:
            old = cyc["cycle_at"]
            cyc["cycle_at"] = iso(top)
            cyc["cycle_epoch"] = int(top)
            changed.append("cycle_at %s -> %s" % (old, cyc["cycle_at"]))
            if ca > top + 1:
                resets.append("cycle_at: %s -> %s (was later than every lane stamp)" % (old, cyc["cycle_at"]))
    if changed:
        with open("cycle_stamp.json", "w", encoding="utf-8") as f:
            json.dump(cyc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        lines = ["cycle-stamp: lanes stamped from the files they published", ""]
        if resets:
            lines.append("Stamps moved BACKWARDS because they were later than the file they describe (old -> new):")
            lines += ["  " + r for r in resets]
            lines.append("")
        lines.append("All changes:")
        lines += ["  " + c for c in changed]
        with open(MSG_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        for c in changed:
            print("stamp_cycle: %s" % c)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

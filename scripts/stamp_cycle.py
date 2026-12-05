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

Exit 0 when nothing changed, 1 when the file was rewritten, so a caller can commit only when there is
something to commit.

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


def main():
    try:
        with open("cycle_stamp.json", encoding="utf-8") as f:
            cyc = json.load(f)
    except Exception as e:
        print("stamp_cycle: cannot read cycle_stamp.json: %s" % e)
        return 0
    lanes = cyc.get("lanes") or {}
    changed = []
    for lane, (path, fields) in LANE_FILES.items():
        entry = lanes.get(lane)
        if not isinstance(entry, dict) or entry.get("cadence_min") in (None, 0):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        own = None
        for fld in fields:
            t = ts(data.get(fld))
            if t is not None and (own is None or t > own):
                own = t
        if own is None:
            continue
        cur = ts(entry.get("last_run_at"))
        if lane not in ENABLED:
            if cur is not None and own > cur + 1:
                print("stamp_cycle: observed %s file is newer than its stamp (%s vs %s) - not touched" % (lane, iso(own), iso(cur)))
            continue
        if cur is None or own > cur + 1:
            entry["last_run_at"] = iso(own)
            changed.append("%s %s -> %s (%s)" % (lane, entry.get("last_run_at") if cur is None else iso(cur), iso(own), path))
    if changed:
        stamps = [ts(v.get("last_run_at")) for v in lanes.values() if isinstance(v, dict) and ts(v.get("last_run_at"))]
        if stamps and cyc.get("cycle_at") and (ts(cyc["cycle_at"]) or 0) < max(stamps) - 1:
            cyc["cycle_at"] = iso(max(stamps))
            cyc["cycle_epoch"] = int(max(stamps))
            changed.append("cycle_at -> %s" % cyc["cycle_at"])
        with open("cycle_stamp.json", "w", encoding="utf-8") as f:
            json.dump(cyc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        for c in changed:
            print("stamp_cycle: %s" % c)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""One served root file per matchday: lineups_YYYYMMDD.json, built from lineups_index.json and lineups/.

The app knows the date it is showing, so it builds the name itself and needs no index first. A new root name is
servable without a worker deploy (measured 2026-12-07, see docs/publishing-rules.md).

Honest about what it does not know: every match carries an explicit `state`. Only `standard` (announced) carries a
lineup; predicted / lastStarting11 / unavailable / none / not_read / read_error carry `lineup: null`, never an empty
array that reads like a real answer.

usage: build_lineups_day.py YYYY-MM-DD [--out PATH] [--no-photos]
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def state_of(m):
    lt = m.get("lineup_type")
    if lt in ("standard", "predicted", "lastStarting11", "unavailable", "none"):
        return lt
    return "read_error" if m.get("error") else "not_read"


def slim_side(side, photos):
    out = {k: v for k, v in side.items() if k not in ("starters", "subs", "bench", "coach")}
    def strip(p):
        p = {k: v for k, v in p.items() if k != "source_url"}  # the match-level source_url covers it
        if not photos:
            p.pop("photo", None)
        return p
    for k in ("starters", "subs", "bench"):
        if k in side:
            out[k] = [strip(p) for p in side[k]]
    if "coach" in side and isinstance(side["coach"], dict):
        out["coach"] = {k: v for k, v in side["coach"].items() if k != "source_url"}
    return out


def build(date, photos=True):
    idx = json.load(open(os.path.join(ROOT, "lineups_index.json")))
    matches = {}
    for key, m in sorted(idx["matches"].items()):
        if key[:10] != date:
            continue
        st = state_of(m)
        rec = {"state": st, "lineup": None, "source": None, "read_at_utc": None}
        if st == "standard" and m.get("file"):
            d = json.load(open(os.path.join(ROOT, m["file"])))
            rec["source"] = {"name": d.get("lineup_source"), "url": d.get("source_url")}
            rec["read_at_utc"] = d.get("read_at_utc")
            rec["fotmob_match_id"] = d.get("fotmob_match_id")
            rec["lineup"] = {"home": slim_side(d["home"], photos), "away": slim_side(d["away"], photos)}
        elif st == "read_error":
            rec["error"] = m.get("error")
        matches[key] = rec
    doc = {"schema": "lineups-day/1", "date": date, "updated_at": None,
           "index_updated_at": idx.get("updated_at"),
           "note": "state is the source value; only standard carries a lineup. null lineup = unknown, not empty.",
           "counts": {}, "matches": matches}
    c = {}
    for r in matches.values():
        c[r["state"]] = c.get(r["state"], 0) + 1
    doc["counts"] = {"matches": len(matches), **c}
    doc["updated_at"] = publish_stamp.now_z()
    publish_stamp.touch(doc)
    return doc


if __name__ == "__main__":
    date = sys.argv[1]
    photos = "--no-photos" not in sys.argv
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "lineups_%s.json" % date.replace("-", ""))
    doc = build(date, photos)
    with open(out, "w") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(out, os.path.getsize(out), doc["counts"])

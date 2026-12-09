#!/usr/bin/env python3
"""One served root file per matchday: lineups_YYYYMMDD.json, built from lineups_index.json and lineups/.

Note for anyone auditing which files are generated (2026-12-07): the per-day name is composed at the call
site, never written as a literal, so a scan that greps scripts and workflows for filenames reports all seven
lineups_YYYYMMDD.json files as orphans with no builder. They are built here, they are in the worker servable
list, and the app reads today and tomorrow from them. A composed filename is invisible to a literal scan.

The app knows the date it is showing, so it builds the name itself and needs no index first. A new root name is
servable without a worker deploy (measured 2026-12-07, see docs/publishing-rules.md).

Honest about what it does not know: every match carries an explicit `state`. Only `standard` (announced) carries a
lineup; predicted / lastStarting11 / unavailable / none / not_read / read_error carry `lineup: null`, never an empty
array that reads like a real answer.

Provenance lives inside the file: `index_updated_at` (the lineups_index.json this was built from), `generated_at` /
`updated_at` (when these bytes were written) and `counts` (matches by state). A reader, and the feed gate, can tell a
stale shard from a quiet day without trusting a filename.

The served window is today plus the next six days, seven files, dated in Africa/Cairo (the date in every match key).
A day with no fixtures is still a file with zero matches, so a TV that has been off for two days never asks for a
missing name. History is backfilled to 2026-11-29 (owner 2026-12-08) and otherwise left as it was: the window rewrites
today plus six days, and --backfill writes the past days whose bytes would change.

The coach is joined from match_details/ where the lineup source is silent (365scores carries none, 2026-12-08).

A predicted XI is data worth keeping and a team sheet it is not. It rides in a separate `predicted` object per match
(checked_at, first_seen_utc, source, both sides with formation, status_label_ar, starters, bench, photos), while `lineup`
stays announced-only, so a predicted XI can never render as a team sheet. The predicted source is expected_lineups.json
(a `fixtures` list keyed by match_key, written by the 365scores lane); `--predicted PATH` points at another copy. When a
match is predicted and no source row is available the state is `predicted_not_carried`, never `predicted` with nothing in
it: throwing the XI away at the last step and still calling it predicted is the defect this prevents.

The fixture list is the feed's (match_center.json), not the index's: an index entry whose key the feed no longer uses
(old team-id forms left by an identity correction) cannot reach a shard, and is counted in `dropped_index_keys`. A
feed fixture the index has never seen is `not_read`.

usage: build_lineups_day.py --window [N] [--today YYYY-MM-DD] [--predicted PATH]     the lane's last step; rewrites only shards that changed
       build_lineups_day.py YYYY-MM-DD [--out PATH] [--no-photos]    one day
"""
import datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: F401  (the one rule: feed_stamp.save_feed decides the marker)
import lineup_names  # noqa: E402  (Arabic names, only from two witnesses in the corpus)
import pitch_coords  # noqa: E402  (the one pitch: x is the width, y the depth, both 0..100)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


CLOSED = {"postponed": "postponed", "cancelled": "cancelled", "canceled": "cancelled", "abandoned": "abandoned"}


def state_of(m):
    lt = m.get("lineup_type")
    if lt == "standard" and not m.get("file"):
        return "no_starters"  # the source says announced but carries no starters (the index note says so): not an XI
    if lt in ("standard", "predicted", "lastStarting11", "unavailable", "not_covered", "none"):
        return lt
    return "read_error" if m.get("error") else "not_read"


def predicted_block(row, names=None):
    def side(s):
        s = s or {}
        block = {
            "team_name_ar": s.get("team_name_ar"), "status": s.get("status"),
            "source": s.get("source"),
            "status_label_ar": s.get("status_label_ar") or "متوقعة", "status_source_ar": s.get("status_source_ar"),
            "formation": s.get("formation"), "single_source": s.get("single_source"), "sources_seen": s.get("sources_seen"),
            "starters": [pitch_coords.starter(p, ("player_id", "shirt_number", "name_ar", "name_latin", "position",
                                                  "position_ar", "photo"))
                         for p in s.get("starters") or []],
            "bench": [{k: p.get(k) for k in ("player_id", "shirt_number", "name_ar", "name_latin", "position", "photo")}
                      for p in s.get("bench") or []],
        }
        lineup_names.fill(block, names)   # the same stopgap the announced sides get, and the same witness rule
        return block
    h, a = row.get("home") or {}, row.get("away") or {}
    src = row.get("source") or h.get("source") or a.get("source") or "365scores"
    # Owner 2026-12-07 (parent): the sides are merged independently - SofaScore fills a side only where 365 has
    # none - so one block can carry one side from each source. The block keeps the row's source and each side
    # names its own, and a mixed block says so in its note rather than wearing one source's label for both.
    h_src, a_src = h.get("source") or src, a.get("source") or src
    if h_src != a_src:
        # Owner 2026-12-07 (parent): named plainly in Arabic, not with a third source label.
        note = ("التشكيل من مصدرين: %s للفريق المستضيف و%s للفريق الضيف، وليس قائمة الفريق"
                % (h_src, a_src))
    elif src == "sofascore":
        note = "predicted XI from SofaScore, not the team sheet; SofaScore carries no pitch coordinates"
    else:
        note = "predicted XI, not the team sheet: it can change on the same source hours before kickoff"
    return {"checked_at": row.get("checked_at"), "first_seen_utc": h.get("first_seen_utc") or a.get("first_seen_utc"),
            "source": src, "source_url": h.get("source_url") or a.get("source_url"),
            "note": note,
            "home": side(h), "away": side(a)}


def load_predicted(path):
    """match_key -> source row, only rows that carry starters. Missing file: empty (and the state says so)."""
    try:
        doc = json.load(open(path))
    except Exception:                      # noqa: BLE001
        return {}
    out = {}
    for r in doc.get("fixtures") or []:
        if r.get("match_key") and ((r.get("home") or {}).get("starters") or (r.get("away") or {}).get("starters")):
            out[r["match_key"]] = r
    return out


def load_coaches(root):
    """match_key -> {home: coach, away: coach} from match_details/, for the fixtures a lineup sheet cannot name a coach for.

    Owner 2026-12-08 (parent): the daily sheet is built from 365scores, which carries no coach at all (20 of 20 365
    sheets, 0 coaches), while match_details/ holds the fixture's coach for 595 matches - 8 of the 20 published 365
    fixtures and 23 of the 40 predicted ones. The field was not missing, it was unwired, and المدرب is a named block
    on the screen. Filled only where the lineup source is silent, so a coach a lineup sheet did state is never replaced.
    """
    out = {}
    folder = os.path.join(root, "match_details")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out                      # no match_details tree: every fixture keeps whatever its sheet said
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            doc = json.load(open(os.path.join(folder, name), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        key, found = doc.get("match_key"), doc.get("coaches") or {}
        if not key or not isinstance(found, dict):
            continue
        sides = {}
        for side in ("home", "away"):
            c = found.get(side) or {}
            if not (c.get("name_ar") or c.get("name_latin")):
                continue                # a side match_details cannot name is left absent, never filled with a blank
            coach = {k: c.get(k) for k in ("name_latin", "name_ar", "name_ar_source") if c.get(k)}
            src = (c.get("sources") or [{}])[0]
            if src.get("source_url"):
                coach["source_url"] = src["source_url"]
            if src.get("source"):
                coach["source"] = src["source"]
            sides[side] = coach
        if sides:
            out[key] = sides
    return out


def attach_coach(sides, found):
    """Put the fixture's coach beside a side that names none. Never overwrites a coach the sheet itself stated."""
    if not found or not isinstance(sides, dict):
        return 0
    filled = 0
    for side in ("home", "away"):
        c = found.get(side)
        block = sides.get(side)
        if c and isinstance(block, dict) and not block.get("coach"):
            block["coach"] = c
            filled += 1
    return filled


def slim_side(side, photos, names=None):
    out = {k: v for k, v in side.items() if k not in ("starters", "subs", "bench", "coach")}
    def strip(p):
        p = {k: v for k, v in p.items() if k != "source_url"}  # the match-level source_url covers it
        if not photos:
            p.pop("photo", None)
        if "x" in p or "y" in p:  # one pitch for every reader, whichever lane the side came from
            p["x"], p["y"] = pitch_coords.normalise(p.get("x"), p.get("y"))
        return p
    for k in ("starters", "subs", "bench"):
        if k in side:
            out[k] = [strip(p) for p in side[k]]
    if "coach" in side and isinstance(side["coach"], dict):
        out["coach"] = {k: v for k, v in side["coach"].items() if k != "source_url"}
    # Stopgap (owner 2026-12-08): a name another document of the same club already carries twice travels with the
    # shard, marked unverified. The real fix belongs to the lane that writes the per-match documents.
    lineup_names.fill(out, names)
    return out


def build(date, photos=True, root=None, predicted_path=None):
    root = root or ROOT
    idx = json.load(open(os.path.join(root, "lineups_index.json")))
    feed = json.load(open(os.path.join(root, "match_center.json")))
    feed_rows = {m.get("match_key"): m for m in feed.get("matches") or [] if m.get("match_key")}
    feed_keys = set(feed_rows)
    feed_status = {k: (m.get("status") or "").strip().lower() for k, m in feed_rows.items()}

    def day_of(key):
        """The day a fixture belongs to, from the row rather than from the key.

        Owner 2026-12-07 (parent): a postponed fixture is keyed `postponed|ys:HOME|ys:AWAY`, which names no date,
        so reading the day off the key's first ten characters dropped it out of every shard and its lineups never
        attached - a dead key in the gate and nothing on the screen for that match. The row's own date is the
        fact; the key is only the fallback for a row that carries none.
        """
        return str((feed_rows.get(key) or {}).get("date") or key[:10])
    pred = load_predicted(predicted_path or os.path.join(root, "expected_lineups.json"))
    names = lineup_names.index_of(root)
    coaches = load_coaches(root)
    ent = idx["matches"]
    matches = {}
    for key in sorted(k for k in feed_keys if day_of(k) == date):
        m = ent.get(key) or {}
        st = state_of(m)
        if feed_status.get(key) in CLOSED:
            st = CLOSED[feed_status[key]]     # the feed says so itself; a closed fixture has no XI to wait for
        elif key not in ent:
            st = "not_indexed"                # the index never saw this fixture: a disagreement, not an empty read
        rec = {"state": st, "lineup": None, "source": None, "read_at_utc": None}
        if st == "standard" and m.get("file"):
            # a per-match file the index points at but the tree does not carry is a state this builder has to
            # say, not die on. One missing file raised out of the whole 7-day window, so that shard could never
            # be rebuilt with a newer index stamp and the gate reported it as behind forever.
            try:
                d = json.load(open(os.path.join(root, m["file"])))
            except (OSError, ValueError):
                d = None
            if d is None:
                rec["state"] = st = "unavailable"
                rec["note"] = "the index points at %s, which is not in the tree" % m["file"]
                matches[key] = rec
                continue
            rec["source"] = {"name": d.get("lineup_source"), "url": d.get("source_url")}
            rec["read_at_utc"] = d.get("read_at_utc")
            rec["fotmob_match_id"] = d.get("fotmob_match_id")
            rec["lineup"] = {"home": slim_side(d["home"], photos, names),
                             "away": slim_side(d["away"], photos, names)}
            attach_coach(rec["lineup"], coaches.get(key))
        elif st == "predicted":
            if key in pred:
                rec["predicted"] = predicted_block(pred[key], names)
                attach_coach(rec["predicted"], coaches.get(key))
            else:
                rec["state"] = st = "predicted_not_carried"
                rec["note"] = "the index says predicted but no predicted XI was available to this build"
        elif st == "not_indexed":
            rec["note"] = "match_center carries this fixture but lineups_index.json has no entry for it"
        elif st == "no_starters":
            rec["note"] = m.get("note")
        elif st == "read_error":
            rec["error"] = m.get("error")
        matches[key] = rec
    # Owner 2026-12-07 (parent): the document stamp must never be newer than the oldest entry it vouches for
    # without saying so. Every match carries its own `checked_at` - the read that produced it, never inherited -
    # and the document states the oldest of them plus how many matches carry no read time at all. A shard rebuilt
    # at 14:15 from a read at 07:53 now says 07:53 instead of implying it is fresh.
    def _instant(value):
        try:
            return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None

    for r in matches.values():
        r["checked_at"] = r.get("read_at_utc") or (r.get("predicted") or {}).get("checked_at")
    _known = sorted(t for t in (_instant(r.get("checked_at")) for r in matches.values()) if t)
    dropped = sorted(k for k in ent if k[:10] == date and k not in feed_keys)
    doc = {"schema": "lineups-day/1", "schema_version": 1, "date": date, "updated_at": None, "generated_at": None,
           "index_updated_at": idx.get("updated_at"),
           "note": "state is the source value; only standard carries a lineup (`lineup`). A predicted XI rides in "
                   "`predicted`, never in `lineup`. null lineup = unknown, not empty.",
           "counts": {}, "dropped_index_keys": len(dropped), "matches": matches}
    c = {}
    for r in matches.values():
        c[r["state"]] = c.get(r["state"], 0) + 1
    doc["counts"] = {"matches": len(matches), **c}
    doc["oldest_read_at"] = _known[0].strftime("%Y-%m-%dT%H:%M:%SZ") if _known else None
    doc["newest_read_at"] = _known[-1].strftime("%Y-%m-%dT%H:%M:%SZ") if _known else None
    doc["matches_without_read_at"] = len(matches) - len(_known)
    return doc


def cairo_today():
    from zoneinfo import ZoneInfo
    return datetime.datetime.now(ZoneInfo("Africa/Cairo")).date()


def shard_name(date):
    return "lineups_%s.json" % date.replace("-", "")


def window_dates(today, days=7):
    d0 = datetime.date.fromisoformat(today)
    return [(d0 + datetime.timedelta(days=i)).isoformat() for i in range(days)]


def same_content(a, b):
    """Equal ignoring only the write stamps: a rebuild that changed nothing must not rewrite the file.

    Owner 2026-12-07 (parent): this stripped `updated_at` and `generated_at` by hand and missed `updated`, the third
    name the marker carries. So every run compared a file that had it against a document that did not, decided the
    content had changed, and rewrote the shard - a diff every quarter of an hour with nothing in it. The stamps are
    now stripped by feed_stamp.body(), the one place that knows which fields are markers.
    """
    return feed_stamp.body(a) == feed_stamp.body(b)


def write_day(date, root=ROOT, predicted_path=None):
    """Write one day's shard, or leave the file alone when its content would not change. Returns (path, changed)."""
    path = os.path.join(root, shard_name(date))
    doc = build(date, root=root, predicted_path=predicted_path)
    if os.path.exists(path):
        try:
            if same_content(json.load(open(path)), doc):
                return path, False
        except Exception:
            pass                          # unreadable shard: rewrite it
    # owner 2026-12-07: the marker is the content, not the clock. same_content() above already refuses a no-op
    # rewrite; save_feed decides the marker for the write that does happen, and generated_at mirrors it.
    _changed_now, marker = feed_stamp.save_feed(path, doc)
    if _changed_now:
        doc["generated_at"] = marker
        with open(path, "w") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(path, os.path.getsize(path), doc["counts"])
    return path, _changed_now


def write_window(today, days=7, root=ROOT, predicted_path=None):
    changed = []
    for date in window_dates(today, days):
        path, did = write_day(date, root=root, predicted_path=predicted_path)
        if did:
            changed.append(path)
    return changed


def write_backfill(start, root=ROOT, predicted_path=None):
    """Write a shard for every past day from start to yesterday, so a finished match's XI reaches the screen.

    Owner 2026-12-08 (parent): the window only ever built today plus six days, so 266 finished matches that had a
    full XI, formation, both coaches and both benches in the tree had no shard at all - a whole week of matches
    invisible to the screen, and the gap followed the calendar rather than the competition. A day whose bytes would
    not change is left alone, so running this again after a re-read only rewrites the days that really moved.
    """
    changed = []
    day = datetime.date.fromisoformat(start)
    stop = cairo_today()
    while day < stop:
        path, did = write_day(day.isoformat(), root=root, predicted_path=predicted_path)
        if did:
            changed.append(path)
        day += datetime.timedelta(days=1)
    return changed


if __name__ == "__main__":
    if "--backfill" in sys.argv:
        start = sys.argv[sys.argv.index("--backfill") + 1]
        pp = sys.argv[sys.argv.index("--predicted") + 1] if "--predicted" in sys.argv else None
        ch = write_backfill(start, predicted_path=pp)
        print("backfill %s..yesterday: %d shard(s) written" % (start, len(ch)))
        sys.exit(0)
    if "--window" in sys.argv:
        i = sys.argv.index("--window")
        days = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) and sys.argv[i + 1].isdigit() else 7
        today = sys.argv[sys.argv.index("--today") + 1] if "--today" in sys.argv else cairo_today().isoformat()
        pp = sys.argv[sys.argv.index("--predicted") + 1] if "--predicted" in sys.argv else None
        ch = write_window(today, days, predicted_path=pp)
        print("window %s +%d: %d shard(s) written" % (today, days, len(ch)))
        sys.exit(0)
    date = sys.argv[1]
    photos = "--no-photos" not in sys.argv
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, shard_name(date))
    pp = sys.argv[sys.argv.index("--predicted") + 1] if "--predicted" in sys.argv else None
    doc = build(date, photos, predicted_path=pp)
    _changed_now, marker = feed_stamp.save_feed(out, doc)
    if _changed_now:
        doc["generated_at"] = marker
        with open(out, "w") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(out, os.path.getsize(out), doc["counts"], "changed", _changed_now)

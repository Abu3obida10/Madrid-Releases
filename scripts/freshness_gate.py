#!/usr/bin/env python3
"""freshness_gate.py - one table, one declared life field per published file.

What it costs the worker (2026-12-12, parent): ONE request per run. Six distinct urls are read, and five of them are
raw.githubusercontent, which costs the worker nothing; the sixth is /live_ticks.json. It runs in guards-worker.yml,
the lane for guards that read the worker, and never on a push.

Why this exists
---------------
A file that does not republish when nothing changed is healthy. A gate that measures
`updated_at` calls it dead and produces a false alarm, and false alarms are how real
ones stop being read. So every file declares the field that means "still alive" for
it, and the gate reads only that field. It never guesses.

Two clocks, two names, never merged:
    last read     - the reader is still looking at the source
    last publish  - the writer put a new file out
A file can be alive on the first and quiet on the second, and that is not a fault: a
reader that finds nothing new has nothing to publish, and a gate that fires on it is a
gate people learn to ignore. The publish clock is recorded, never judged.

Rules
-----
1. The age of a file is measured from its declared life field. No fallback.
2. A file with no declared life field is REFUSED (exit 2), not defaulted. Guessing is
   how the gate ends up lying.
3. A published file the registry does not know is REFUSED too, so a new file cannot
   ship silently unwatched.
4. The alarm names which clock it read: last read or last publish.

REMOVED 2026-12-11 (owner): a "reading but not publishing" row was tried and taken out.
At 01:31 with no live match, match_live reads every half hour and publishes only when
the read finds a change, so its publish clock stands still while the reader is healthy -
the safest file in the set was the one the row fired on. A rule that cannot tell "found
nothing" from "could not write" must not be in the gate: the alarm would be learned as
noise. Measuring it needs what the reader read, which is not in the published file.

Usage
-----
    python3 freshness_gate.py                       # live check, human table
    python3 freshness_gate.py --json                # machine output
    python3 freshness_gate.py --as-of 2026-12-10T22:00:00Z --stamp 2026-12-10T09:36:39Z
                                                    # arithmetic check against a known stamp
    python3 freshness_gate.py --manifest names.txt  # refuse published files not in the table

Exit: 0 all alive, 1 at least one red, 2 at least one refused.
"""

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timezone

RAW = "https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main"

# ---------------------------------------------------------------------------
# THE THREE STATES THAT ARE NOT FRESH, named.
#
# Owner 2026-12-15: a life field can be missing, present and null, or present with the newest read having failed.
# None of the three is "fresh", and a rule that only says so in a comment is a rule a later edit can delete without
# anything going red. They are tokens on the row now, so a test asserts the state itself and not a sentence.
# ---------------------------------------------------------------------------
NOT_FRESH_ABSENT = "absent"            # the key is not in the document at all: this writer does not publish it
NOT_FRESH_NULL = "null"                # the key is there and says null: nothing has been read since it started
NOT_FRESH_READ_FAILED = "read_failed"  # the stamp is the last SUCCESS, and the newest attempt failed beside it
WORKER = "https://madrid-live.mostafahassan1582000.workers.dev"

# ---------------------------------------------------------------------------
# THE TABLE. One row per published file. `life` is the field that means "alive".
# `publish` is the write clock, recorded for the reader and never judged.
# `threshold_h` is the age at which the row turns red. The 2.0 entries are the
# number that was asked for; the others are proposals to be agreed, not facts.
# ---------------------------------------------------------------------------
REGISTRY = [
    {
        "name": "match_live",
        "url": RAW + "/match_live.json",
        "life": "last_read_utc",          # the live lane reads continuously; it publishes only on change
        "publish": "updated_at",
        "label": "last read",
        "threshold_h": 2.0,
        "note": "2026-12-10 23:28Z: read 0.50 h, publish 1.35 h - quiet, not broken: the read found nothing new",
    },
    {
        "name": "match_center",
        "url": RAW + "/match_center.json",
        "life": "updated_at",
        "publish": "updated_at",
        "label": "last publish",
        "threshold_h": 2.0,
        "note": "rebuilt every few minutes; publish age and read age are the same clock here",
    },
    {
        "name": "match_stats",
        "url": RAW + "/match_stats.json",
        "life": "updated_at",
        "publish": "updated_at",
        "label": "last publish",
        "threshold_h": 2.0,
        "note": "the fault the gate exists for: 13.87 h on 2026-12-10 23:28Z",
    },
    {
        "name": "match_scorers",
        "url": RAW + "/match_scorers.json",
        "life": "updated_at",
        "publish": "updated_at",
        "label": "last publish",
        "threshold_h": 2.0,
        "note": "crosses 2 h at 23:59:36Z if nothing rebuilds it",
    },
    {
        "name": "live_ticks",
        "url": WORKER + "/live_ticks.json",
        # 2026-12-14 (parent): this read `served_at_utc`, which is when THIS COPY was handed out. The document is
        # rebuilt on every request, so that clock moves even when not one row behind it was re-read: the gate was
        # measuring the age of the file and calling it the age of the match. `source_read_utc` is the worker's own
        # stamp of the last SUCCESSFUL source read, and `source_read_ok` says whether the newest attempt worked.
        "life": "source_read_utc",
        "publish": "generated_utc",
        "read_ok": "source_read_ok",
        "label": "last read",
        "threshold_h": 2.0,
        # the app's own gate, measured on the rows instead of on the header: LiveMatch.kt MINUTE_MAX_AGE_SECONDS.
        # A row is fresh when its own read is inside this many seconds; the file's age says nothing about it.
        "rows": {"status": "status", "in_play": ["LIVE", "HT", "1H", "2H"],
                 "age_field": "score_read_age_s", "read_field": "read_at_utc", "gate_s": 120},
        "note": "polls about every 12.5 s; source_read_utc is the honest life field, and the rows carry their own",
    },
    {
        "name": "match_details/index",
        "url": RAW + "/match_details/index.json",
        "life": "updated_at",
        "publish": "updated_at",
        "label": "last publish",
        "threshold_h": 2.0,
        "note": "carries centre_updated_at too; the index is normally newer than the centre it describes",
    },
    {
        # A field inside another file, not a file of its own. It is in the table because
        # nobody was watching it: 127.48 h (5.3 days) on 2026-12-10 23:28Z, and it had
        # gone backwards from 2026-12-10T11:27:50Z earlier the same day.
        "name": "commentators_checked_at",
        "url": RAW + "/match_center.json",
        "field": "commentators_checked_at",
        "life": "commentators_checked_at",
        "publish": None,
        "label": "last confirmed",
        "threshold_h": 24.0,
        "note": "proposal: 24 h. If the field means 'last time the commentators were confirmed', 5.3 days is a finding of its own",
    },
]


def parse_instant(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "freshness-gate/1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def age_hours(now, stamp):
    return round((now - stamp).total_seconds() / 3600.0, 2)


def evaluate(entry, doc, now):
    """One row of the answer. Refuses instead of guessing."""
    if doc is None:
        return {"name": entry["name"], "state": "REFUSED", "why": "file unreachable"}
    key = entry.get("field") or entry["life"]
    # 2026-12-14 (parent): "the key is not there" and "the key is there and says null" are different facts - the
    # first is a writer that does not publish the field, the second is a writer that publishes it and has nothing
    # to put in it - and neither is "fresh". They used to be one branch, so both read as a refusal of the same
    # shape; now each says which it is.
    if key not in doc:
        return {"name": entry["name"], "state": "REFUSED", "not_fresh": NOT_FRESH_ABSENT,
                "why": "no declared life field %r in the published file: the key is absent, so this writer does "
                       "not publish it" % entry["life"]}
    value = doc.get(key)
    if value is None:
        return {"name": entry["name"], "state": "REFUSED", "not_fresh": NOT_FRESH_NULL,
                "why": "declared life field %r is present and null: nothing has been read since the writer "
                       "started" % entry["life"]}
    stamp = parse_instant(value)
    if stamp is None:
        return {"name": entry["name"], "state": "REFUSED",
                "why": "life field %r is not an instant: %r" % (entry["life"], value)}
    age = age_hours(now, stamp)
    # 2026-12-14 (parent): `source_read_utc` keeps the last SUCCESS, so it stands still while reads are failing -
    # which is exactly the state in which the field looks young. The flag beside it is the fact, and a failed read
    # is never a green row whatever the age arithmetic says.
    read_ok = entry.get("read_ok")
    if read_ok and doc.get(read_ok) is False:
        return {"name": entry["name"], "state": "RED", "not_fresh": NOT_FRESH_READ_FAILED,
                "field": entry["life"], "label": "last read attempt",
                "stamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), "age_h": age, "threshold_h": entry["threshold_h"],
                "publish": None, "note": entry.get("note"),
                "why": "the newest read attempt failed (%s is false): the stamp above is the last success, and the "
                       "data behind it may be older than it looks" % read_ok}
    pub_key = entry.get("publish")
    # The label is derived from the fields that were read, never copied from the table:
    # an alarm that names the wrong clock is worse than no alarm.
    if entry.get("field"):
        label = entry.get("label") or "last confirmed"
    elif pub_key and pub_key != key:
        label = "last read"
    else:
        label = "last publish"
    row = {
        "name": entry["name"],
        "state": "RED" if age > entry["threshold_h"] else "ok",
        "field": entry["life"],
        "label": label,
        "stamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_h": age,
        "threshold_h": entry["threshold_h"],
        "publish": None,
        "note": entry.get("note"),
    }
    # The publish clock is recorded so a reader can see the gap, and it is never a verdict.
    if pub_key and pub_key != key:
        pub_stamp = parse_instant(doc.get(pub_key))
        if pub_stamp is not None:
            row["publish"] = {"field": pub_key, "stamp": pub_stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                              "age_h": age_hours(now, pub_stamp)}
    return row


def evaluate_rows(entry, doc, now):
    """The rows' own age, for a file whose header age is not the data's age.

    One row of the answer per declared `rows` spec. A row that is in play and carries no read of its own is
    UNMEASURED and refuses the gate, because "we cannot tell how old this score is" is not "this score is fresh";
    a row older than the app's gate turns the entry red. Rows that are not in play are not counted at all: a
    finished match is not stale, it is over.
    """
    spec = entry.get("rows")
    if not spec or not isinstance(doc, dict):
        return None
    matches = doc.get("matches")
    if not isinstance(matches, dict):
        return {"name": entry["name"] + " rows", "state": "REFUSED",
                "why": "the file carries no matches object to read the rows from"}
    in_play = [r for r in matches.values()
               if isinstance(r, dict) and str(r.get(spec["status"]) or "").upper() in spec["in_play"]]
    gate = int(spec["gate_s"])
    ages, unmeasured = [], 0
    for r in in_play:
        age = r.get(spec["age_field"])
        if isinstance(age, bool) or not isinstance(age, (int, float)):
            age = None
        if age is None:
            at = parse_instant(r.get(spec["read_field"]))
            age = None if at is None else int((now - at).total_seconds())
        if age is None:
            unmeasured += 1
        else:
            ages.append(max(0, int(age)))
    over = [a for a in ages if a > gate]
    row = {"name": entry["name"] + " rows", "field": spec["age_field"], "label": "row read age",
           "in_play": len(in_play), "measured": len(ages), "unmeasured": unmeasured,
           "oldest_age_s": (max(ages) if ages else None), "gate_s": gate, "over_gate": len(over)}
    if unmeasured:
        row["state"] = "REFUSED"
        row["why"] = ("%d in-play row(s) carry no read age at all: %s is absent or null on them, so their score "
                      "cannot be called fresh" % (unmeasured, spec["age_field"]))
    elif over:
        row["state"] = "RED"
        row["why"] = ("%d in-play row(s) older than the app's %d s gate (oldest %d s)" % (len(over), gate, max(over)))
    else:
        row["state"] = "ok"
    return row


def evaluate_all(registry, docs, now):
    return [evaluate(entry, docs.get(entry["url"]), now) for entry in registry]


def line_for(row):
    if row["state"] == "REFUSED":
        return "REFUSED  %-24s %s" % (row["name"], row["why"])
    if "age_h" not in row:
        base = "%-7s  %-24s %-22s in play %d, measured %d, oldest %s s (gate %s s)" % (
            row["state"], row["name"], row["label"], row.get("in_play") or 0, row.get("measured") or 0,
            row.get("oldest_age_s"), row.get("gate_s"))
    else:
        base = "%-7s  %-24s %-22s %8.2f h  (limit %.2f)  from %s" % (
            row["state"], row["name"], row["label"], row["age_h"], row["threshold_h"], row["stamp"])
    if row.get("why"):
        base += "\n         " + row["why"]
    return base


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--as-of", help="evaluate against this instant instead of now (YYYY-MM-DDTHH:MM:SSZ)")
    ap.add_argument("--stamp", help="with --as-of: report the age of one known stamp at that instant")
    ap.add_argument("--manifest", help="file with one published file name per line; unknown names are refused")
    args = ap.parse_args(argv)

    now = parse_instant(args.as_of) if args.as_of else datetime.now(timezone.utc)
    if now is None:
        print("bad --as-of", file=sys.stderr)
        return 2

    if args.stamp:
        # Arithmetic check: what the gate would have printed at --as-of for a stamp we know.
        stamp = parse_instant(args.stamp)
        if stamp is None:
            print("bad --stamp", file=sys.stderr)
            return 2
        print("at %s the age of %s is %.2f h" % (
            now.strftime("%Y-%m-%dT%H:%M:%SZ"), args.stamp, age_hours(now, stamp)))
        return 0

    docs = {}
    for entry in REGISTRY:
        url = entry["url"]
        if url not in docs:
            try:
                docs[url] = fetch(url)
            except Exception as exc:                     # noqa: BLE001 - any failure is "unreachable"
                docs[url] = None
                print("fetch failed %s: %s" % (url, str(exc)[:80]), file=sys.stderr)

    rows = evaluate_all(REGISTRY, docs, now)
    # the row gate rides on its file's row: one entry in the table, two facts measured from it
    for entry in REGISTRY:
        got = evaluate_rows(entry, docs.get(entry["url"]), now)
        if not got:
            continue
        for r in rows:
            if r["name"] == entry["name"]:
                r["rows"] = got
                break

    undeclared = []
    if args.manifest:
        known = {e["name"] for e in REGISTRY}
        with open(args.manifest, encoding="utf-8") as fh:
            for name in (ln.strip() for ln in fh):
                if name and name not in known:
                    undeclared.append({"name": name, "state": "REFUSED",
                                       "why": "published file with no declared life field"})

    refused = [r for r in rows if r["state"] == "REFUSED"] + undeclared
    refused += [r["rows"] for r in rows if r.get("rows") and r["rows"]["state"] == "REFUSED"]
    red = [r for r in rows if r["state"] == "RED"]
    red += [r["rows"] for r in rows if r.get("rows") and r["rows"]["state"] == "RED"]

    if args.json:
        print(json.dumps({"as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows,
                          "undeclared": undeclared}, ensure_ascii=False, indent=1))
    else:
        print("as of %s" % now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        print("%-7s  %-24s %-22s %10s  %s" % ("state", "file", "clock", "age", "limit"))
        print("-" * 92)
        for row in rows:
            print(line_for(row))
            sub = row.get("rows")
            if sub and sub["state"] != "ok":
                print("         " + line_for(sub).replace("\n", "\n         "))
        for row in undeclared:
            print(line_for(row))
        print()
        print("red: %d of %d | refused: %d" % (len(red), len(rows), len(refused)))

    if refused:
        return 2
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())

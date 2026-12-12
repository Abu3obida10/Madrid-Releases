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
        "life": "served_at_utc",          # when this copy was handed out; generated_utc is the build
        "publish": "generated_utc",
        "label": "last read",
        "threshold_h": 2.0,
        "note": "polls about every 12.5 s; served_at_utc is the honest life field",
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
    value = doc.get(key)
    if value is None:
        return {"name": entry["name"], "state": "REFUSED",
                "why": "no declared life field %r in the published file" % entry["life"]}
    stamp = parse_instant(value)
    if stamp is None:
        return {"name": entry["name"], "state": "REFUSED",
                "why": "life field %r is not an instant: %r" % (entry["life"], value)}
    age = age_hours(now, stamp)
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


def evaluate_all(registry, docs, now):
    return [evaluate(entry, docs.get(entry["url"]), now) for entry in registry]


def line_for(row):
    if row["state"] == "REFUSED":
        return "REFUSED  %-24s %s" % (row["name"], row["why"])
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

    undeclared = []
    if args.manifest:
        known = {e["name"] for e in REGISTRY}
        with open(args.manifest, encoding="utf-8") as fh:
            for name in (ln.strip() for ln in fh):
                if name and name not in known:
                    undeclared.append({"name": name, "state": "REFUSED",
                                       "why": "published file with no declared life field"})

    refused = [r for r in rows if r["state"] == "REFUSED"] + undeclared
    red = [r for r in rows if r["state"] == "RED"]

    if args.json:
        print(json.dumps({"as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows,
                          "undeclared": undeclared}, ensure_ascii=False, indent=1))
    else:
        print("as of %s" % now.strftime("%Y-%m-%dT%H:%M:%SZ"))
        print("%-7s  %-24s %-22s %10s  %s" % ("state", "file", "clock", "age", "limit"))
        print("-" * 92)
        for row in rows:
            print(line_for(row))
        for row in undeclared:
            print(line_for(row))
        print()
        print("red: %d of %d | refused: %d" % (len(red), len(rows), len(refused)))

    if refused:
        return 2
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())

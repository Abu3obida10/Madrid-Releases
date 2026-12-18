#!/usr/bin/env python3
"""Rebuild a row per fixture from live_history - the reader that gives the 14 days a purpose.

Owner 2026-12-18 03:05 Cairo: "a file that is written and never read is a dead file; if live_ticks goes empty again,
what reads the series and gives the rows back?" This is that reader. The lane's store lost 415 rows on 2026-12-16
between 03:32Z and 20:12Z and no rule in the payload deletes a row like that, so the state can go; the history is
the only copy of what those rows said, and this turns it back into rows.

It takes the newest line per match_key across every day file in the window - the last thing the lane said about that
fixture - and writes a document shaped like live_ticks.json's `matches`, with `restored_from` on every row naming the
day file and the ts it came from, so a restored row never reads as a live read.

Usage: restore_ticks_from_history.py [--root DIR] [--out PATH] [--since YYYY-MM-DD] [--only-key KEY] [--json]
Exit: 0 when it wrote or printed a document, 2 when there is no history to read.
"""
import argparse
import datetime as dt
import json
import os
import sys


def load_latest(directory, since=None, only_key=None):
    """{match_key: row} from the newest line per key; a later ts wins, and the file it came from is kept."""
    latest = {}
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".jsonl"):
            continue
        day = name[:-6]
        try:
            if since and dt.date.fromisoformat(day) < dt.date.fromisoformat(since):
                continue
        except ValueError:
            continue
        path = os.path.join(directory, name)
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                key = rec.get("match_key")
                if not key or (only_key and key != only_key):
                    continue
                ts = rec.get("ts") or ""
                prev = latest.get(key)
                if prev is None or ts >= (prev.get("ts") or ""):
                    latest[key] = rec
    out = {}
    for key, rec in latest.items():
        out[key] = {
            "status": rec.get("status"),
            "status_text": rec.get("status_text"),
            "minute": rec.get("minute"),
            "home_goals": rec.get("score_home"),
            "away_goals": rec.get("score_away"),
            "score_source": rec.get("score_source"),
            "read_at_utc": rec.get("ts"),
            "restored_from": {"history_day": (rec.get("ts") or "")[:10], "ts": rec.get("ts")},
            "restored": True,
        }
    return out


def main(argv=None):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=here)
    ap.add_argument("--out", default="")
    ap.add_argument("--since", default="")
    ap.add_argument("--only-key", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    directory = os.path.join(a.root, "live_history")
    if not os.path.isdir(directory):
        print("restore: no live_history directory at %s" % directory, file=sys.stderr)
        return 2
    rows = load_latest(directory, a.since or None, a.only_key or None)
    if not rows:
        print("restore: the history holds no row%s" % (" for " + a.only_key if a.only_key else ""),
              file=sys.stderr)
        return 2
    doc = {"schema": 1, "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "note": "restored from live_history, not read from a source: every row carries restored_from",
           "matches": rows}
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("restore: %d row(s) written to %s" % (len(rows), a.out))
    if a.json or not a.out:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

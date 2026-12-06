#!/usr/bin/env python3
"""Carry the fields another lane owns into the local match_live.json before it is published.

Why this exists (2026-12-06 01:53Z): match_live.json has two writers on disjoint fields. The live lane's
workflow refreshes commentator_ar (and commentators_checked_at); this lane rebuilds scores, minutes and
status. When the two race, the scores lane can publish a build made before the commentator refresh and
drop those values - which is exactly what happened at 23:51Z and had to be reverted in 892593ae.

The publisher's shrink guard now refuses such a push, which is correct but would also block a live score
publish during a match. So the fields this lane does not own are carried over from the live copy before
the publish instead: a row that has a commentator on main keeps it locally, even if the local rebuild
was made before that refresh.

Only fields this lane does NOT own are carried. Scores, minutes, status, scorers and channels are never
touched here.

Usage: python3 carry_live_fields.py [--dry-run]
"""
import json
import sys
import urllib.request

PATH = "/downloads/match_live.json"
API = "https://api.github.com/repos/Abu3obida10/Madrid-Releases/contents/match_live.json?ref=main"
CARRY = ("commentator_ar", "commentators_checked_at")


def token():
    return open("/home/sandbox/.vault/github-token-abu3obida10-cc7bdf/password").read().strip()


def live_doc():
    r = urllib.request.Request(API)
    r.add_header("Authorization", "Bearer " + token())
    r.add_header("Accept", "application/vnd.github.raw")
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


def main():
    dry = "--dry-run" in sys.argv
    local = json.load(open(PATH))
    try:
        live = live_doc()
    except Exception as e:
        print("CARRY skipped: live copy unreadable (%s)" % e)
        return 0
    by_key = {r.get("match_key"): r for r in live.get("rows", [])}
    carried = []
    for row in local.get("rows", []):
        ref = by_key.get(row.get("match_key"))
        if not ref:
            continue
        for f in CARRY:
            if not row.get(f) and ref.get(f):
                row[f] = ref[f]
                carried.append("%s %s" % (row.get("match_key"), f))
    if local.get("commentators_checked_at") is None and live.get("commentators_checked_at"):
        local["commentators_checked_at"] = live["commentators_checked_at"]
    print("CARRY %d value(s) from the live copy%s" % (len(carried), " (dry run)" if dry else ""))
    for c in carried[:10]:
        print("  " + c)
    if carried and not dry:
        json.dump(local, open(PATH, "w"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())

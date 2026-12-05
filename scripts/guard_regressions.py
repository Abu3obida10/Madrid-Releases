#!/usr/bin/env python3
"""Publish guard: a data file may not go out as a regression of the live copy.

Runs before state.json is regenerated (see scripts/publish.sh). For every *.json the working tree
changes relative to origin/main, this compares the local rebuild with the live bytes and restores
the live copy when the rebuild is a regression:

  - the local freshness stamp is older than the live file's,
  - a collection (matches / items / rows / competitions / alerts / files / teams / events) is
    smaller than the live one, or
  - any field the live copy carries is missing from the local rebuild at any depth (a block can
    disappear from inside one entry without changing any count).

Everything else is left exactly as it is. state.json is exempt: it is the builder's output and is
regenerated after this runs. A file that is new, or that cannot be parsed, is not touched.

A file whose rebuild legitimately prunes rows can be exempted for one run with
GUARD_ALLOW="a.json:why it is allowed,b.json:...". Every skip prints a line, so a forgotten
override is visible in the cycle log instead of invisible in an environment variable.

Why: on 2026-12-05 a local rebuild silently dropped a whole team-stats block (98 matches -> 97) and
carried an older stamp than the live file. Nothing in the pipeline would have said so; it was caught
by a lane that happened to diff against the live copy before pushing. That check belongs here, where
every publisher gets it, not in one lane's head.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

STAMP_FIELDS = ("updated_at", "generated_at", "updated", "cycle_at")
COLLECTIONS = ("matches", "items", "rows", "competitions", "alerts", "files", "teams", "events")
EXEMPT = {"state.json"}
MAX_REPORTS = 6      # per file, keep the message readable
MAX_DEPTH = 8        # recursion guard on deep files
ID_FIELDS = ("match_key", "id", "key", "file", "sha256", "competition_id", "name")


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)


def ts(v):
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def stamp(d):
    best = None
    for f in STAMP_FIELDS:
        t = ts(d.get(f))
        if t is not None and (best is None or t > best):
            best = t
    return best


def counts(d):
    out = {}
    for k in COLLECTIONS:
        v = d.get(k)
        if isinstance(v, (list, dict)):
            out[k] = len(v)
    return out


def missing_paths(live, local, path="", out=None, depth=0):
    """Every field the live copy carries that the local rebuild does not, at any depth."""
    if out is None:
        out = []
    if depth > MAX_DEPTH or len(out) >= MAX_REPORTS:
        return out
    if isinstance(live, dict):
        if not isinstance(local, dict):
            out.append(path + " (was an object, now %s)" % type(local).__name__)
            return out
        for k, v in live.items():
            if k not in local:
                out.append(path + "/" + k + " missing")
            else:
                missing_paths(v, local[k], path + "/" + k, out, depth + 1)
            if len(out) >= MAX_REPORTS:
                break
    elif isinstance(live, list):
        if not isinstance(local, list):
            out.append(path + " (was a list, now %s)" % type(local).__name__)
            return out
        if len(local) < len(live):
            idf = next((f for f in ID_FIELDS if live and isinstance(live[0], dict) and f in live[0]), None)
            if idf:
                have = {str(x.get(idf)) for x in local if isinstance(x, dict)}
                gone = [str(x.get(idf)) for x in live if isinstance(x, dict) and str(x.get(idf)) not in have]
                if gone:
                    out.append(path + " missing %d entr(ies) by %s: %s" % (len(gone), idf, ", ".join(gone[:4])))
            else:
                out.append(path + " shorter (%d < %d)" % (len(local), len(live)))
    return out


def live_json(path):
    r = sh("git", "show", "origin/main:" + path)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def main():
    sh("git", "fetch", "--quiet", "origin", "main")
    r = sh("git", "diff", "--name-only", "origin/main", "--", "*.json")
    changed = [p for p in r.stdout.split() if p.endswith(".json") and p not in EXEMPT]
    allow = {}
    for item in os.environ.get("GUARD_ALLOW", "").split(","):
        item = item.strip()
        if not item:
            continue
        name, _, why = item.partition(":")
        allow[name.strip()] = why.strip() or "no reason given"
    for p in changed:
        if p in allow:
            print("GUARD: %s NOT checked, GUARD_ALLOW skips it (%s)" % (p, allow[p]))
    changed = [p for p in changed if p not in allow]
    restored = []
    for p in changed:
        try:
            with open(p, encoding="utf-8") as f:
                loc = json.load(f)
        except Exception:
            continue
        ref = live_json(p)
        if not isinstance(loc, dict) or not isinstance(ref, dict):
            continue
        why = []
        ls, rs = stamp(loc), stamp(ref)
        if ls is not None and rs is not None and ls < rs - 1:
            why.append("stamp older than live")
        a, b = counts(loc), counts(ref)
        for k, n in b.items():
            if a.get(k, 0) < n:
                why.append("%s shrank (%d < %d)" % (k, a.get(k, 0), n))
        for m in missing_paths(ref, loc)[:MAX_REPORTS]:
            why.append("field gone" + m)
        if not why:
            continue
        if sh("git", "checkout", "origin/main", "--", p).returncode == 0:
            restored.append((p, "; ".join(why)))
        else:
            print("GUARD: could not restore %s (%s)" % (p, "; ".join(why)))
    for p, w in restored:
        print("GUARD: %s kept the live copy, the local rebuild was a regression: %s" % (p, w))
    if restored:
        print("GUARD: %d file(s) restored from origin/main; publish the live copy unchanged and report which" % len(restored))
    return 0


if __name__ == "__main__":
    sys.exit(main())

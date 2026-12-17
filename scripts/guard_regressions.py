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

from stamp_fields import STAMP_FIELDS
COLLECTIONS = ("matches", "items", "rows", "competitions", "alerts", "files", "teams", "events")
EXEMPT = {"state.json"}
# Owner 2026-12-08 (parent): health/ is the gate's own record, not a published feed. health.json says what
# the last run found, baseline.json is the reference that run compared against, history.json is the series.
# The guards run at 10:59:53Z "restored" health/baseline.json over a checkout nobody had touched: the new
# baseline was on origin/main and the checkout was simply older, so the guard read a newer reference as a
# regression and rewrote the measurement with an older one. A guard that repairs a file nobody rebuilt is
# worse than no guard, because the line it prints looks like a real finding.
EXEMPT_DIRS = ("health/",)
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


def dirty_paths():
    """The files this working tree has changed and not committed: what a rebuild leaves behind."""
    r = sh("git", "status", "--porcelain")
    return [line[3:].strip() for line in r.stdout.splitlines() if line.strip()]


def main():
    sh("git", "fetch", "--quiet", "origin", "main")
    r = sh("git", "diff", "--name-only", "origin/main", "--", "*.json")
    differ = [p for p in r.stdout.split() if p.endswith(".json") and p not in EXEMPT]
    # Owner 2026-12-08 (parent): the guard's subject is a file this tree REBUILT, and a rebuild is an
    # uncommitted change. Diffing against origin/main asks a different question - "does this tree match the
    # newest published commit" - and every lane push makes the answer no, so the guard repaired files nobody
    # had touched (health/baseline.json at 10:59:53Z, three data files at 11:01Z) and printed it as a
    # regression. The subject is now the uncommitted set; the live copy it is compared with is still
    # origin/main's, so the rule itself is unchanged.
    changed = [p for p in dirty_paths()
               if p.endswith(".json") and p not in EXEMPT and not p.startswith(EXEMPT_DIRS)]
    if not changed:
        print("GUARD: nothing to check - no uncommitted change to a published json file (health/ and "
              "state.json are the gate's own record, never a feed); %d json file(s) differ from origin/main "
              "because this checkout is behind" % len(differ))
        return 0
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
            print("WARN guard_regressions: an input could not be read; nothing measured here, and the run continues")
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

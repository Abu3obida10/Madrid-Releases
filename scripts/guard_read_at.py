#!/usr/bin/env python3
"""Guard: a published file that is written from a source read must carry the stamp of that read.

Why this exists
---------------
Nine of the published files carry the time their source was read. Some do not, and the index still
calls them current. Four spellings are in use for the same fact (`last_read_utc`, `read_at_utc`,
`last_read_at`, `read_at`), so the check accepts all of them and reports the file, not the spelling.

Three rules the counter learned the hard way on 2026-12-13
---------------------------------------------------------
1. Read what the reader sees. The first version of this check read the repo copy; the route serves a
   response that can differ from it, so the number described a file nobody opens. This guard takes a
   loader and defaults to the served URL.
2. `null` is not zero. A count of zero problems out of zero files read reads as clean, and that is
   the one answer that must never be wrong. When nothing was measured the count is `None`.
3. A missing file and an unstamped file are different states with different messages. A file that is
   not there has no read to stamp; saying "no read stamp" about it hides the real fault.

`grep` is not a measurement
---------------------------
A `grep` over the first 400 KB of a 7 MB file reported `read_at_utc` present when the key was not
there. Ask the parsed object: `"read_at_utc" in payload`, never a substring of its text.

Usage
-----
    python3 scripts/guard_read_at.py --base-url https://madrid-live.example.workers.dev
    python3 scripts/guard_read_at.py --base-url ... --json

Exit status is 1 when at least one published file is unstamped, so a publish step can gate on it.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

# The spellings in use for "when the source behind this file was read". One fact, four names.
# 2026-12-13 (parent): `generated_utc`, `generated_at_utc` and `cycle_at` came off this list. They are the clock of
# the WRITE, not of the read: a build that read nothing still writes them, so accepting them let a file pass a guard
# named after the read while carrying no read at all - which is exactly how team_crests.json passed for weeks. A file
# written from a source read writes `last_read_at`; a file derived from other files carries no read and goes in
# scripts/read_at_baseline.json with a written reason.
# 2026-12-17 (parent 10:22 Cairo): `state_as_of` is the read stamp match_channels.json writes on its rows.
# Without it in this tuple the guard asks a file full of stamps for a key it never carries and answers
# "missing_read_at" - the same defect as a counter that says nothing was read. Adding the name here is the
# whole change: whether a ROW-level stamp counts as the file's read is a separate decision, and
# tests/test_guard_read_at.py::test_a_substring_in_the_text_is_not_a_key pins the current answer (it does not).
READ_KEYS = ("last_read_utc", "read_at_utc", "last_read_at", "read_at", "source_read_utc", "state_as_of")

# Built from other files. A read stamp on one of these would claim a read that never happened.
DERIVED_FROM_FILES = ("match_satellite_verified.json",)

# Built per request by the worker. There is no file on disk to stamp.
GENERATED_PER_REQUEST = ("live_ticks.json",)

# The published files that are written from a source read.
PUBLISHED = (
    "match_live.json",
    "match_stats.json",
    "sat_feeds.json",
    "match_center.json",
    "live_ticks.json",
    "channels_frequencies.json",
    "match_events.json",
    "match_scorers.json",
    "match_channels.json",
    "team_crests.json",
    "expected_lineups.json",
    # 2026-12-13 (parent): served on the path and absent from this list. A file the worker serves is in the
    # counter whether or not data/app_readers.json records a reader for it - a file in a table and not in a
    # counter is a number someone will trust, and it will be short.
    "live_digest.json",
)

# Where each published file's read stamp lives. Declared, never searched.
#
# Owner 2026-12-17 (parent 10:25 Cairo): a file says where its read is and the guard reads that path. Searching for a
# key - at the root or inside the rows - is the text grep this guard was written against: it finds the name in a
# sentence and calls it a read. `match_channels.json` writes `state_as_of` on all 1,285 of its rows and carries no
# root stamp at all, so its rule is `rows[].state_as_of`; every other file writes its read at the root.
#
# A published file with no rule here is red ("no read rule is known for it"), not "no read": the difference between a
# file nobody declared and a file that was never read is the whole reason the rules are written down.
READ_RULE = dict((name, "root") for name in PUBLISHED)
READ_RULE["match_channels.json"] = "rows[].state_as_of"


def http_loader(base_url, timeout=30):
    """Load a published file the way a reader does: over HTTP, from the served response."""

    def load(name):
        url = base_url.rstrip("/") + "/" + name
        # the origin answers 403 to the default Python-urllib agent, so identify the reader
        req = urllib.request.Request(url, headers={"user-agent": "madrid-read-at-guard"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise LookupError("http %d" % e.code)
        except urllib.error.URLError as e:
            raise LookupError(str(e.reason))

    return load



def read_at_the_declared_path(payload, rule):
    """(stamp, key) for a declared rule, or (None, None). No searching: the path is the rule.

    "root" answers the first READ_KEY at the top level. "rows[].<key>" answers the newest value of that one key across
    the document's row collections, and only that key - a file whose rows carry a different stamp does not pass on the
    strength of it.
    """
    if rule == "root":
        for k in READ_KEYS:
            v = payload.get(k)
            if isinstance(v, str) and v:
                return v, k
        return None, None
    if not str(rule).startswith("rows[]."):
        return None, None
    key = str(rule)[len("rows[]."):]
    newest = None
    for value in payload.values():
        rows = value if isinstance(value, list) else (list(value.values()) if isinstance(value, dict) else [])
        for row in rows:
            if not isinstance(row, dict):
                continue
            v = row.get(key)
            if isinstance(v, str) and v and (newest is None or v > newest):
                newest = v
    return newest, key


def check(load, names=PUBLISHED):
    """Return what the guard saw. `count` is None when nothing was measured, never 0."""
    stamped, missing, absent, derived, generated = [], [], [], [], []
    row_stamped, undeclared = [], []
    for name in names:
        if name in DERIVED_FROM_FILES:
            derived.append(name)
            continue
        if name in GENERATED_PER_REQUEST:
            generated.append(name)
            continue
        try:
            payload = load(name)
        except LookupError:
            absent.append(name)
            continue
        if not isinstance(payload, dict):
            absent.append(name)
            continue
        rule = READ_RULE.get(name)
        if rule is None:
            undeclared.append(name)
            continue
        stamp, key = read_at_the_declared_path(payload, rule)
        if stamp:
            stamped.append(name)
            if rule != "root":
                row_stamped.append({'file': name, 'rule': rule, 'key': key, 'newest': stamp})
            continue
        missing.append(name)
    # an undeclared file counts as a failure, not as an absence: the guard cannot read it, and "no rule" is a fact
    # about this table rather than about the file
    checked = len(stamped) + len(missing) + len(undeclared)
    return {
        "checked": checked,
        "count": (len(missing) + len(undeclared)) if checked else None,
        "stamped": stamped,
        "missing_read_at": missing,
        "absent": absent,
        "derived_from_files": derived,
        "generated_per_request": generated,
        "row_stamped": row_stamped,
        "undeclared": undeclared,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", help="served origin, e.g. https://madrid-live.example.workers.dev")
    ap.add_argument("--dir", help="read the files from a directory instead of the served origin")
    ap.add_argument("--ratchet", action="store_true",
                    help="fail only on a name that is not in the baseline, and pass when the set shrinks")
    ap.add_argument("--baseline", default="scripts/read_at_baseline.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.base_url:
        load = http_loader(args.base_url)
    elif args.dir:
        import os

        def load(name):
            path = os.path.join(args.dir, name)
            if not os.path.exists(path):
                raise LookupError("missing")
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)

    else:
        ap.error("one of --base-url or --dir is required")

    result = check(load)

    if args.ratchet:
        import os
        base_path = args.baseline
        if not os.path.exists(base_path):
            print("read_at guard: no baseline at %s - a ratchet with no baseline cannot judge" % base_path)
            return 2
        with open(base_path, encoding="utf-8") as fh:
            baseline = json.load(fh)
        accepted = baseline.get("accepted") or {}
        unsigned = [n for n, v in accepted.items() if not (v.get("decided_by") and v.get("decided_at"))]
        new = [n for n in result["missing_read_at"] if n not in accepted]
        fixed = [n for n in accepted if n not in result["missing_read_at"]]
        if result["count"] is None:
            print("read_at guard: nothing measured - a ratchet cannot pass on no measurement")
            return 2
        if unsigned:
            print("read_at guard: %d baseline entries carry no signature: %s" % (len(unsigned), ", ".join(unsigned)))
            return 2
        if new:
            print("read_at guard: %d published file(s) lost their read stamp and are not in the baseline:" % len(new))
            for n in new:
                print("  new: %s" % n)
            return 1
        print("read_at guard: ratchet holds - %d accepted without a stamp, %d new, %d fixed"
              % (len(accepted), len(new), len(fixed)))
        for n in fixed:
            print("  fixed, remove it from the baseline: %s" % n)
        return 0

    if args.json:
        print(json.dumps(result, indent=1, ensure_ascii=False))
    else:
        if result["count"] is None:
            print("UNMEASURED read_at guard: nothing measured (%d absent, %d derived, %d generated)"
                  % (len(result["absent"]), len(result["derived_from_files"]), len(result["generated_per_request"])))
        else:
            print("FAIL     read_at guard: %d of %d published files carry no read stamp"
                  % (result["count"], result["checked"]))
            for name in result["missing_read_at"]:
                print("  no read stamp: %s" % name)
            for name in result.get("undeclared") or []:
                print("  no read rule is known for it: %s" % name)
        for name in result["absent"]:
            print("  not served at all: %s" % name)
    return 1 if result["count"] else 0


if __name__ == "__main__":
    sys.exit(main())

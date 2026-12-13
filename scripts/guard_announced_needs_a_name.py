#!/usr/bin/env python3
"""A row that says a commentator is announced must name somebody, counted on the served file.

Why this is a contradiction and not a preference
------------------------------------------------
`commentator_state: announced` is a sentence about the card: this fixture has a commentator and here he is.
A row that carries that word with no name anywhere on it tells the reader two things at once - somebody is
announced, and nobody is. The card draws the empty field, so the reader sees a blank where the state promised
a man.

Measured 2026-12-13 on the served file: one row, `2026-12-10|17:45|ys:9754|ys:9885`. Its `commentator_ar`
held «تعليق انجليزي» - a description of the broadcast, not a person - and `a_language_is_not_a_name` moved
that string to `commentator_language_note` and emptied the name field, but wrote the state only when the row
carried no state at all, so the row kept `announced`. The builder now moves the state in the same step that
empties the field. This guard is the measurement that says it stays moved.

Where a name may be
-------------------
`commentator_ar` is what the card draws, but a row can carry its name in a `commentators[]` entry instead -
the state is derived from either. So the guard asks whether ANY name is readable on the row, and prints the
narrower count (announced, `commentator_ar` empty) beside it, because the two are not the same question.

A ratchet, not a rule
---------------------
The accepted count is signed in scripts/announced_name_baseline.json. Today it is zero: this is a state that
cannot be true, so nothing is accepted. A ratchet rather than a plain assertion because the day it goes red
the fix is a decision about the row, and the file says who accepted what - a guard that stays red for ever
teaches people to skip it.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

FILE = "match_center.json"


def http_loader(base_url, timeout=60):
    def load(name):
        req = urllib.request.Request(base_url.rstrip("/") + "/" + name,
                                     headers={"user-agent": "madrid-announced-name-guard"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise LookupError("http %d" % e.code)
        except urllib.error.URLError as e:
            raise LookupError(str(e.reason))

    return load


def _name(value):
    return str(value or "").strip()


def _row_names(rec):
    """Every name readable on the row: the card's field and the per-channel entries."""
    names = [_name(rec.get("commentator_ar"))]
    for c in rec.get("commentators") or ():
        if isinstance(c, dict):
            names.append(_name(c.get("commentator_ar")))
    return [n for n in names if n]


def check(payload):
    rows = (payload or {}).get("matches") or []
    announced = [r for r in rows if isinstance(r, dict)
                 and str(r.get("commentator_state") or "").strip().lower() == "announced"]
    no_name = [r for r in announced if not _row_names(r)]
    empty_field = [r for r in announced if not _name(r.get("commentator_ar"))]
    return {
        "rows": len(rows),
        "announced": len(announced),
        "no_name_anywhere": len(no_name),
        "empty_field": len(empty_field),
        "keys": [r.get("match_key") for r in no_name],
        "empty_field_keys": [r.get("match_key") for r in empty_field],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url")
    ap.add_argument("--dir")
    ap.add_argument("--ratchet", action="store_true")
    ap.add_argument("--baseline", default="scripts/announced_name_baseline.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.base_url:
        load = http_loader(args.base_url)
    elif args.dir:
        def load(name):
            path = os.path.join(args.dir, name)
            if not os.path.exists(path):
                raise LookupError("missing")
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
    else:
        ap.error("one of --base-url or --dir is required")

    try:
        payload = load(FILE)
    except LookupError as e:
        print("announced-name guard: %s could not be read (%s) - nothing measured" % (FILE, e))
        return 2

    r = check(payload)
    if args.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
        return 0 if not r["no_name_anywhere"] else 1

    print("announced-name guard: %d row(s) walked, %d say announced, %d with no name anywhere, "
          "%d with an empty commentator_ar" % (r["rows"], r["announced"], r["no_name_anywhere"], r["empty_field"]))
    if r["empty_field"] != r["no_name_anywhere"]:
        print("  (%d of the empty-field rows carry their name in commentators[] - a different question, not a fault)"
              % (r["empty_field"] - r["no_name_anywhere"]))
    for k in r["keys"][:20]:
        print("  announced and nobody: %s" % k)

    if not args.ratchet:
        return 1 if r["no_name_anywhere"] else 0

    if not os.path.exists(args.baseline):
        print("announced-name guard: no baseline at %s - a ratchet with no baseline cannot judge" % args.baseline)
        return 2
    with open(args.baseline, encoding="utf-8") as fh:
        baseline = json.load(fh)
    if not (baseline.get("decided_by") and baseline.get("decided_at")):
        print("announced-name guard: the baseline carries no signature - an accepted count nobody signed is not a "
              "decision")
        return 2
    accepted = int(baseline.get("accepted_total") or 0)
    signed = baseline.get("accepted_keys") or {}
    unknown = [k for k in r["keys"] if k not in signed]
    if unknown:
        # a count alone would accept any row: the row the baseline names is the row that is accepted, and a
        # different fixture arriving at the same total is a new contradiction, not the old one continuing.
        print("announced-name guard: %d row(s) say announced with no name and are not in the baseline: %s"
              % (len(unknown), ", ".join(unknown)))
        return 1
    if r["no_name_anywhere"] > accepted:
        print("announced-name guard: %d row(s) say announced with no name, baseline accepts %d"
              % (r["no_name_anywhere"], accepted))
        return 1
    if r["no_name_anywhere"] < accepted:
        print("announced-name guard: %d row(s) left, the baseline accepts %d - lower it"
              % (r["no_name_anywhere"], accepted))
    print("announced-name guard: ratchet holds - %d accepted, %d measured"
          % (accepted, r["no_name_anywhere"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

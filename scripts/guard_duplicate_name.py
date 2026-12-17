#!/usr/bin/env python3
"""A name whose first word is its last word, counted on the published files and ratcheted.

Why a ratchet and not a rule
----------------------------
`Amer Amer` sits in this repo's own `names_still_needing_arabic` list: a real Latin name whose given
name and family name are the same word. `علي محمد علي` can be a real Arabic name too - the grandfather's
name is part of it. So "first word equals last word" is not by itself a fault, and a guard that fails on
it would be wrong about real people.

What it catches instead is a count that grows. Three names carry a repeat today, forty-one places in the
served files. If a builder starts duplicating a surname, the number moves and this says so, without
telling anyone their name is wrong.

Where the repeats come from
---------------------------
Not from a first+last concatenation in a builder: the whole string is already in the source. The entry
for محمود بلحاج محمود in data/arabic_names_by_id.json records source "lineup page" and the 365scores game
URL it was read from, matched by id, with no transformation. Fixing the builder would leave the repeat in
the map and it would come back on the next cycle.

Fields, not text
----------------
An Arabic sentence can start and end with the same word - three of those turned up in match_details and
matched a naive first==last scan. Only fields that hold a person's name are read here.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

# Fields that hold a person. A repeat in one of these is a name; a repeat in a sentence is grammar.
NAME_FIELDS = ("player", "player_name_ar", "player_ar", "commentator_ar", "referee_ar", "coach_ar",
               "assist_ar", "scorer_ar", "name_ar", "name", "player_out", "player_in", "assist",
               "referee", "coach")

FILES = ("match_center.json", "match_live.json", "match_scorers.json", "live_ticks.json",
         "match_stats.json", "expected_lineups.json")


def http_loader(base_url, timeout=45):
    def load(name):
        req = urllib.request.Request(base_url.rstrip("/") + "/" + name,
                                     headers={"user-agent": "madrid-duplicate-name-guard"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise LookupError("http %d" % e.code)
        except urllib.error.URLError as e:
            raise LookupError(str(e.reason))

    return load


def _is_name(field):
    return field is not None and field in NAME_FIELDS


def scan(payload, field=None, out=None, path=""):
    """Collect (path, name) for every name-shaped value whose first word equals its last."""
    if out is None:
        out = []
    if isinstance(payload, dict):
        for k, v in payload.items():
            scan(v, k, out, path + "/" + str(k))
    elif isinstance(payload, list):
        for i, v in enumerate(payload):
            scan(v, field, out, path + "[%d]" % i)
    elif isinstance(payload, str) and _is_name(field):
        tokens = payload.split()
        if 2 <= len(tokens) <= 4 and tokens[0] == tokens[-1] and not any(len(t) > 14 for t in tokens):
            out.append((path, payload))
    return out


def check(load, files=FILES):
    counts, where, absent = {}, {}, []
    for name in files:
        try:
            payload = load(name)
        except LookupError:
            absent.append(name)
            continue
        for path, value in scan(payload):
            counts[value] = counts.get(value, 0) + 1
            where.setdefault(value, []).append("%s%s" % (name, path))
    checked = len(files) - len(absent)
    return {"checked": checked, "absent": absent, "counts": counts,
            "total": sum(counts.values()) if checked else None, "where": where}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url")
    ap.add_argument("--dir")
    ap.add_argument("--ratchet", action="store_true")
    ap.add_argument("--baseline", default="scripts/duplicate_name_baseline.json")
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

    if args.json:
        print(json.dumps({k: v for k, v in result.items() if k != "where"}, indent=1, ensure_ascii=False))
        return 0 if not result["total"] else 1

    if result["total"] is None:
        print("duplicate-name guard: nothing measured (%d absent)" % len(result["absent"]))
        return 2

    if not args.ratchet:
        print("duplicate-name guard: %d name(s) carry a repeat, %d place(s) across %d file(s)"
              % (len(result["counts"]), result["total"], result["checked"]))
        for name, n in sorted(result["counts"].items(), key=lambda kv: -kv[1]):
            print("  %-24s %d" % (name, n))
        return 1 if result["total"] else 0

    import os
    if not os.path.exists(args.baseline):
        print("duplicate-name guard: no baseline at %s - a ratchet with no baseline cannot judge" % args.baseline)
        return 2
    with open(args.baseline, encoding="utf-8") as fh:
        baseline = json.load(fh)
    accepted = baseline.get("accepted") or {}
    unsigned = [n for n, v in accepted.items() if not (v.get("decided_by") and v.get("decided_at"))]
    if unsigned:
        print("duplicate-name guard: %d baseline entries carry no signature: %s" % (len(unsigned), ", ".join(unsigned)))
        return 2
    grew = []
    for name, n in result["counts"].items():
        was = (accepted.get(name) or {}).get("count")
        if was is None:
            grew.append((name, 0, n))
        elif n > was:
            grew.append((name, was, n))
    fixed = [n for n in accepted if n not in result["counts"]]
    if grew:
        print("GREW     duplicate-name guard: %d name(s) gained a repeat and are not in the baseline:" % len(grew))
        for name, was, now in grew:
            print("  %s: %d -> %d" % (name, was, now))
        return 1
    print("OK       duplicate-name guard: ratchet holds - %d accepted, %d new, %d fixed, %d place(s) total"
          % (len(accepted), len(grew), len(fixed), result["total"]))
    for name in fixed:
        print("  fixed, remove it from the baseline: %s" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

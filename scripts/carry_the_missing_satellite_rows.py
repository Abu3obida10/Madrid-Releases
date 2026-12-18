"""Carry a satellite row origin/main has and this tree does not, when the match is in the followed list.

Owner 2026-12-18 (parent 13:02 EET): match-channels-file refused twice on the same row -
`match_key=2026-12-18|17:30|ys:205686|ys:205687`, a Saudi-league fixture hours away and inside the 34 followed
competitions - and the row was on main both times. The guard is right that the row would leave; the answer is that
it does not leave, not that it leaves with a `removed:` line. The derive is not this lane's writer (no step built
the file in either run), so the carry has to sit in the lane, after every builder and before the commit.

A row is carried only when it is in the followed list. A row the build keeps out on purpose stays out: it is named
in `out_of_scope`, and a stated reason is not a loss.
"""
import argparse
import json
import subprocess
import sys

FOLLOWED = "data/competition_alias_table.json"


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def base_document(ref, path):
    try:
        raw = subprocess.run(["git", "show", "%s:%s" % (ref, path)], check=True, capture_output=True, text=True).stdout
    except (subprocess.CalledProcessError, OSError) as exc:
        print("carry: %s:%s could not be read (%s), so nothing is carried" % (ref, path, exc))
        return None
    try:
        return json.loads(raw)
    except ValueError as exc:
        print("carry: %s:%s is not JSON (%s), so nothing is carried" % (ref, path, exc))
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="match_satellite_verified.json")
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--followed", default=FOLLOWED)
    args = ap.parse_args(argv)

    base = base_document(args.base, args.file)
    if base is None:
        return 0
    try:
        local = read_json(args.file)
    except (OSError, ValueError) as exc:
        print("carry: %s could not be read (%s), so nothing is carried" % (args.file, exc))
        return 0

    try:
        followed = set(read_json(args.followed).get("followed") or [])
    except (OSError, ValueError):
        followed = set()

    local_rows = local.get("matches") or []
    have = {r.get("match_key") for r in local_rows}
    scoped = {m.get("match_key") for m in ((local.get("out_of_scope") or {}).get("matches") or [])
              if isinstance(m, dict)}
    carried, left_out = [], []
    for row in base.get("matches") or []:
        key = row.get("match_key")
        if not key or key in have:
            continue
        if key in scoped:
            left_out.append(key)
            continue
        name = row.get("competition") or row.get("competition_ar") or ""
        if followed and name not in followed:
            left_out.append(key)
            continue
        copy = dict(row)
        copy["carried_not_derived"] = True
        copy["carried_reason"] = ("origin/main carries this row, this build derived nothing for it, and its "
                                  "competition is in the followed list, so it is kept as it was")
        carried.append(copy)

    if left_out:
        print("carry: %d row(s) on %s are not carried - not in the followed list, or named in out_of_scope: %s"
              % (len(left_out), args.base, ", ".join(sorted(left_out)[:6])))
    if not carried:
        print("carry: nothing to carry - every row %s carries is in this tree" % args.base)
        return 0

    local["matches"] = local_rows + carried
    with open(args.file, "w", encoding="utf-8") as f:
        json.dump(local, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("carried %d row(s) this build derived nothing for: %s"
          % (len(carried), ", ".join(sorted(str(r["match_key"]) for r in carried)[:6])))
    return 0


if __name__ == "__main__":
    sys.exit(main())

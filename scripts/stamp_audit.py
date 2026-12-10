"""Walk the commits of each served file and prove the marker matches the body it sits on.

Owner 2026-12-07: thirteen times today a body changed under an unmoved marker (match_center 4, match_stats 5,
match_scorers 3, match_channels 1), and nothing could have caught any of them: the only way to see one was for a
person to strip the stamps and compare digests by hand at noon. This is that comparison, run on every publish.

It will not do two things. It does not trust a timestamp, because the marker is the thing under suspicion: it
compares the content with the marker removed. And it does not say "stamp mismatch": when it fails it names the
file, the two commits and what actually changed, because the person reading it at 3am needs to know which file
lied and how.

  body changed, marker unchanged -> FAIL. The lie that made a machine-cycle build look like the file it replaced.
  body unchanged, marker moved   -> FAIL. A cache is told there is new data when there is none.

Usage:  python3 scripts/stamp_audit.py [--depth 60] [--rev HEAD] [--files a.json,b.json]
Exit:   0 clean, 1 at least one lie, 2 the audit could not run (bad revision, no git).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402

DEFAULT_FILES = (
    "match_center.json",
    "match_stats.json",
    "match_scorers.json",
    "match_channels.json",
    "kickoff_map.json",
    "news.json",
    "state.json",
    "match_satellite_verified.json",
)


def _git(directory, *args):
    return subprocess.check_output(("git", "-C", directory) + args, stderr=subprocess.STDOUT)


def marker(doc):
    """The marker the file carries, as text, or "" when it carries none.

    The fields are the ones feed_stamp.body() strips, not only updated/updated_at. body() also strips generated_at,
    so a file whose only stamp is generated_at had a stamp this audit could not see - and the stamp-only commits
    measured on main on 2026-12-10 were exactly those files: data/filgoal_match_pages.json,
    data/fixture_365_ids.json and data/score_backfill.json carry generated_at and nothing else. An audit that cannot
    read a file's stamp cannot judge whether the stamp described the body.
    The served fields (served_at_utc, age_s, ...) are deliberately left out: they move on every write of a live
    file, so counting them as the marker would make every live write look like a stamp-only one.
    """
    if not isinstance(doc, dict):
        return ""
    for f in feed_stamp.STAMP_FIELDS + feed_stamp.MIRROR_FIELDS:
        v = doc.get(f)
        if v:
            return str(v)
    return ""


def stamped_data_files(root="."):
    """The data/ files that carry a marker, so the audit can judge them too.

    2026-12-10: the audit only looked at the published set, and every stamp-only commit measured on main was in
    data/ (filgoal_match_pages, fixture_365_ids, score_backfill), so the one place the leak actually happened was
    outside the audit entirely. A file is in scope when it carries a marker the writer is supposed to keep honest;
    a file with no marker has nothing to audit and is not listed.
    """
    out = []
    base = os.path.join(root, "data")
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".json"):
            continue
        path = os.path.join(base, name)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (IOError, OSError, ValueError):
            continue
        if marker(doc):
            out.append("data/" + name)
    return out


def digest(doc):
    return hashlib.sha256(json.dumps(feed_stamp.body(doc), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def history(directory, path, rev, depth, since=""):
    """[(commit, committed_at)] newest first, merges skipped: a merge is not a write of this file.

    With `since`, the walk covers the commits this push added (since..rev) and the one before them, so the boundary
    commit is compared against the state it replaced and a push that only brings in old lies does not fail."""
    span = [rev] if not since else ["%s..%s" % (since, rev)]
    out = _git(directory, "log", "--no-merges", "--format=%H %cI", "-n", str(depth), *span, "--", path)
    rows = []
    for line in out.decode("utf-8", "replace").splitlines():
        if line.strip():
            sha, _, when = line.strip().partition(" ")
            rows.append((sha, when))
    if since and rows:
        try:
            parent = _git(directory, "rev-parse", "--verify", "%s^" % rows[-1][0]).decode().strip()
            when = _git(directory, "log", "-1", "--format=%cI", parent).decode().strip()
            rows.append((parent, when))
        except subprocess.CalledProcessError:
            pass
    return rows


def read_at(directory, path, sha):
    try:
        raw = _git(directory, "show", "%s:%s" % (sha, path))
    except subprocess.CalledProcessError:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return None


def describe(a, b):
    """What changed between two bodies, in the terms the file uses. Never just 'differs'."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return "not a JSON object at one end"
    bits = []
    gone = [k for k in a if k not in b]
    new = [k for k in b if k not in a]
    if gone:
        bits.append("keys removed %s" % ", ".join(sorted(gone)[:4]))
    if new:
        bits.append("keys added %s" % ", ".join(sorted(new)[:4]))
    for listy in ("matches", "rows", "fixtures", "competitions", "teams"):
        if isinstance(a.get(listy), list) and isinstance(b.get(listy), list):
            if len(a[listy]) != len(b[listy]):
                bits.append("%s %d -> %d" % (listy, len(a[listy]), len(b[listy])))
    changed = [k for k in a if k in b and a[k] != b[k] and k not in feed_stamp.STAMP_FIELDS
               and not isinstance(a[k], (list, dict))]
    if changed:
        k = sorted(changed)[0]
        bits.append("%s %r -> %r" % (k, a[k], b[k]))
    if not bits:
        # a nested change: name the first row that differs so the reader has somewhere to look
        for listy in ("matches", "rows", "fixtures"):
            xs, ys = a.get(listy), b.get(listy)
            if isinstance(xs, list) and isinstance(ys, list):
                for x, y in zip(xs, ys):
                    if x != y and isinstance(x, dict) and isinstance(y, dict):
                        fields = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
                        if fields:
                            key = x.get("match_key") or y.get("match_key") or "?"
                            bits.append("%s[%s] fields %s" % (listy, key, ", ".join(fields[:5])))
                            break
            if bits:
                break
    return "; ".join(bits) or "content differs (no field-level description available)"


def audit_file(directory, path, rev, depth, since=""):
    """[(kind, older_sha, older_when, newer_sha, newer_when, detail)] for every lie in this file's history."""
    rows = history(directory, path, rev, depth, since)
    lies = []
    for i in range(len(rows) - 1):
        newer, newer_when = rows[i]
        older, older_when = rows[i + 1]
        a, b = read_at(directory, path, older), read_at(directory, path, newer)
        if a is None or b is None:
            continue
        if not marker(a) and not marker(b):
            # a file that carries no version marker has nothing to lie about; counting it as a lie would make the
            # gate cry wolf on generated_at files and teach everyone to ignore it
            continue
        body_moved = digest(a) != digest(b)
        stamp_moved = marker(a) != marker(b)
        if body_moved and not stamp_moved:
            lies.append(("body changed under an unmoved stamp", older, older_when, newer, newer_when,
                         "stamp %s; %s" % (marker(b) or "(none)", describe(a, b))))
        elif stamp_moved and not body_moved:
            lies.append(("stamp moved with no body change", older, older_when, newer, newer_when,
                         "stamp %s -> %s; body identical" % (marker(a) or "(none)", marker(b) or "(none)")))
    return rows, lies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--depth", type=int, default=5,
                    help="commits per file to walk: a window, because the history before 2026-12-07 holds 111 known lies that no fix can repair")
    ap.add_argument("--files", default="", help="comma-separated; default is the served set")
    ap.add_argument("--since", default="", help="audit only what this push added: since..rev, plus the commit before it")
    args = ap.parse_args()
    files = [f.strip() for f in args.files.split(",") if f.strip()] or list(DEFAULT_FILES)
    try:
        _git(args.dir, "rev-parse", "--verify", args.rev)
    except (subprocess.CalledProcessError, OSError) as exc:
        print("STAMP_AUDIT cannot run: %s" % exc)
        return 2
    total = 0
    print("STAMP_AUDIT rev %s since %s depth %d files %d"
          % (args.rev, args.since or "(window)", args.depth, len(files)))
    for path in files:
        if not os.path.exists(os.path.join(args.dir, path)):
            print("  %-32s skipped: not in this tree" % path)
            continue
        rows, lies = audit_file(args.dir, path, args.rev, args.depth, args.since)
        state = "OK" if not lies else "LIE x%d" % len(lies)
        print("  %-32s %3d commits  %s" % (path, len(rows), state))
        for kind, older, older_when, newer, newer_when, detail in lies:
            total += 1
            print("    FAIL %s" % kind)
            print("      file    %s" % path)
            print("      from    %s %s" % (older[:12], older_when))
            print("      to      %s %s" % (newer[:12], newer_when))
            print("      detail  %s" % detail)
    if total:
        print("STAMP_AUDIT FAIL %d lie(s) in the history it walked" % total)
        return 1
    print("STAMP_AUDIT OK: every marker in the walked history describes the body it sits on")
    return 0


if __name__ == "__main__":
    sys.exit(main())

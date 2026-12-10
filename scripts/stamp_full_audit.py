"""Every published file's marker, checked against its own body, over history no lane run walks.

Owner 2026-12-09 (parent): the gate's stamp audit walks `RUN_SHA^..HEAD` - the commits behind one lane run. A
commit that lands between two lane runs, and is never the newest in any window, is inside no span at all and is
audited zero times: on 2026-12-08 two match_channels commits (7b30f6c38, c32bd3830) wrote a new body under a
stamp frozen at 22:20:32Z, and the next two gate runs walked 0 commits of that file and said OK.

This walks history by itself, from a watermark, so nothing depends on which lane happened to fire. It reports;
it does not gate. It exits 0 whatever it finds, and its findings go to the run page and a JSON artifact.

  * A lie means exactly what the gate's lie means: `stamp_audit.marker`, `stamp_audit.digest` and
    `stamp_audit.describe` are imported, not re-implemented. Two definitions of a lie is how the gate and the
    audit start disagreeing about the same file.
  * The watermark is per file: the sha, marker and digest of the last commit this audit read. The next run walks
    `<sha>..HEAD` and compares across the boundary with the stored marker and digest, so the commit before the
    watermark is never read again.
  * `--full` walks the whole history once and is meant to be run by hand to record a baseline; the scheduled run
    is incremental.

Usage:  python3 scripts/stamp_full_audit.py [--rev origin/main] [--full] [--since ISO] [--seed ISO]
                                            [--watermark health/stamp_audit_watermark.json]
                                            [--report health/stamp_audit_report.json] [--quiet]
Exit:   always 0. A report that can fail a workflow is a gate, and this is not one.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stamp_audit as SA  # noqa: E402

ROW_LISTS = ("matches", "rows", "fixtures", "competitions", "teams", "entries", "items", "sources")


def rows_of(doc):
    """How many rows the body carries, for the one question a digest cannot answer: 3 changed or 900."""
    if not isinstance(doc, dict):
        return None
    for key in ROW_LISTS:
        v = doc.get(key)
        if isinstance(v, list):
            return len(v)
    return None


def now_z():
    return dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


class Blobs:
    """One `git cat-file --batch` process for the whole walk: a process per commit is the difference between
    40 seconds and two minutes over 7,000 documents."""

    def __init__(self, directory):
        self.p = subprocess.Popen(["git", "-C", directory, "cat-file", "--batch"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(self, spec):
        self.p.stdin.write((spec + "\n").encode())
        self.p.stdin.flush()
        header = self.p.stdout.readline().split()
        if len(header) < 3:
            return None
        size = int(header[2])
        body = self.p.stdout.read(size)
        self.p.stdout.read(1)          # the newline that ends the object
        try:
            return json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def close(self):
        try:
            self.p.stdin.close()
        except (IOError, OSError, ValueError):
            pass
        self.p.wait()


def git(directory, *args):
    return subprocess.check_output(("git", "-C", directory) + args).decode("utf-8", "replace")


def commits_for(directory, rev, path, since_sha="", since_iso=""):
    """[(sha, committed_at)] newest first, merges skipped: a merge is not a write of this file."""
    span = ["%s..%s" % (since_sha, rev)] if since_sha else [rev]
    args = ["log", "--no-merges", "--format=%H %cI"]
    if since_iso and not since_sha:
        args.append("--since=%s" % since_iso)
    args += list(span) + ["--", path]
    out = []
    for line in git(directory, *args).splitlines():
        if line.strip():
            sha, _, when = line.strip().partition(" ")
            out.append((sha, when))
    return out


def audit_file(directory, blobs, rev, path, entry, seed, full, since_iso):
    """(findings, walked, newest) for one file. `entry` is its watermark entry, or None."""
    if full:
        commits = commits_for(directory, rev, path)
        previous = None
    elif entry and entry.get("sha"):
        commits = commits_for(directory, rev, path, since_sha=entry["sha"])
        previous = (entry["sha"], entry.get("at") or "", entry.get("marker") or "",
                    entry.get("digest") or "", None)
    else:
        commits = commits_for(directory, rev, path, since_iso=since_iso or seed)
        previous = None
    findings = []
    for sha, when in reversed(commits):        # oldest first, so "previous" is the commit before it
        doc = blobs.read("%s:%s" % (sha, path))
        if doc is None:
            previous = None
            continue
        marker, digest = SA.marker(doc), SA.digest(doc)
        current = (sha, when, marker, digest, rows_of(doc))
        if previous and (previous[2] or marker):
            body_moved = previous[3] != digest
            stamp_moved = previous[2] != marker
            if body_moved and not stamp_moved:
                findings.append({"file": path, "direction": "body changed under an unmoved stamp",
                                 "from": {"sha": previous[0], "at": previous[1]},
                                 "to": {"sha": sha, "at": when},
                                 "stamp": {"from": previous[2] or None, "to": marker or None},
                                 "rows": {"from": previous[4], "to": current[4]},
                                 "detail": SA.describe(blobs.read("%s:%s" % (previous[0], path)) or {}, doc)})
            elif stamp_moved and not body_moved:
                findings.append({"file": path, "direction": "stamp moved with no body change",
                                 "from": {"sha": previous[0], "at": previous[1]},
                                 "to": {"sha": sha, "at": when},
                                 "stamp": {"from": previous[2] or None, "to": marker or None},
                                 "rows": {"from": previous[4], "to": current[4]},
                                 "detail": "body identical"})
        previous = current
    newest = None
    if commits:
        sha = commits[0][0]
        doc = blobs.read("%s:%s" % (sha, path))
        if doc is not None:
            newest = {"sha": sha, "at": commits[0][1], "marker": SA.marker(doc), "digest": SA.digest(doc)}
    elif entry and entry.get("sha"):
        newest = dict(entry)
    return findings, len(commits), newest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--files", default="", help="comma-separated; default is the published set the gate audits")
    ap.add_argument("--watermark", default="health/stamp_audit_watermark.json")
    ap.add_argument("--report", default="health/stamp_audit_report.json")
    ap.add_argument("--full", action="store_true", help="walk the whole history (baseline record), ignore the watermark")
    ap.add_argument("--since", default="", help="start ISO time for a file that has no watermark yet")
    ap.add_argument("--seed", default="2026-12-09T00:00:00Z",
                    help="where a file with no watermark starts: the day the marker discipline was fixed")
    ap.add_argument("--no-watermark", action="store_true", help="read the watermark but do not write it back")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--report-only", action="store_true",
                    help="write the report and exit 0 even when it found something (the pre-2026-12-10 behaviour)")
    a = ap.parse_args()
    # 2026-12-10: the published set was the whole audit, and every stamp-only commit measured on main sat in
    # data/, so the one place the leak happened was outside the audit.
    files = ([f.strip() for f in a.files.split(",") if f.strip()]
             or list(SA.DEFAULT_FILES) + SA.stamped_data_files(a.dir))
    started = time.time()
    try:
        git(a.dir, "rev-parse", "--verify", a.rev)
    except (subprocess.CalledProcessError, OSError) as exc:
        print("STAMP_FULL_AUDIT cannot run: %s" % exc)
        return 0                                  # report, not gate: a broken run says so and stops
    watermark = {}
    if os.path.exists(a.watermark):
        try:
            watermark = json.load(open(a.watermark, encoding="utf-8"))
        except ValueError:
            watermark = {}
    entries = watermark.get("files") or {}
    blobs = Blobs(a.dir)
    findings, walked, updated = [], {}, {}
    try:
        for path in files:
            got, n, newest = audit_file(a.dir, blobs, a.rev, path, entries.get(path),
                                        a.seed, a.full, a.since)
            findings += got
            walked[path] = n
            if newest:
                updated[path] = newest
    finally:
        blobs.close()
    duration = round(time.time() - started, 1)
    report = {"schema": "stamp-full-audit/1", "generated_at": now_z(), "rev": a.rev,
              "mode": "full" if a.full else "incremental",
              "commits_walked": walked, "documents": sum(walked.values()),
              "findings": findings, "finding_count": len(findings), "duration_s": duration}
    # Owner 2026-12-09 (parent): a 30-minute schedule that commits a watermark is 48 commits a day. When no
    # document was walked since the last watermark there is nothing to record, so the file is left exactly as it
    # is - byte for byte - and the workflow's `git diff --cached --quiet` guard finds nothing to commit. The
    # `updated_at` and `rev` fields are written only when the entries themselves moved, because a file that
    # rewrites its own timestamp every run is a commit every run.
    new_files = dict(entries, **updated)
    if not a.no_watermark and (new_files != entries or not os.path.exists(a.watermark)):
        doc = {"schema": "stamp-audit-watermark/1", "updated_at": now_z(), "seed_at": a.seed,
               "rev": a.rev, "files": new_files}
        os.makedirs(os.path.dirname(a.watermark) or ".", exist_ok=True)
        with open(a.watermark, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        report["watermark_written"] = True
    else:
        report["watermark_written"] = False
    os.makedirs(os.path.dirname(a.report) or ".", exist_ok=True)
    with open(a.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    if not a.quiet:
        for f in findings:
            print("%s | %s | %s %s -> %s %s | stamp %s -> %s | rows %s -> %s | %s"
                  % (f["file"], f["direction"], f["from"]["sha"][:9], f["from"]["at"],
                     f["to"]["sha"][:9], f["to"]["at"], f["stamp"]["from"], f["stamp"]["to"],
                     f["rows"]["from"], f["rows"]["to"], f["detail"]))
        print("STAMP_FULL_AUDIT %s: %d document(s) in %d file(s), %d finding(s), %.1fs"
              % (report["mode"], report["documents"], len(files), len(findings), duration))
    # A checker that cannot fail is a page, not a guard: the workflow ran this every 30 minutes with
    # continue-on-error and the script returned 0 whatever it found, so a stamp that moved over a still body was
    # reported to nobody. Findings now fail the run. --report-only keeps the old behaviour for a caller that only
    # wants the page.
    if findings and not a.report_only:
        print("STAMP_FULL_AUDIT: %d finding(s) - a marker that does not describe its body" % len(findings))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

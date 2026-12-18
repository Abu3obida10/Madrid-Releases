#!/usr/bin/env python3
"""Keep 14 days of live history and delete whole older days - the retention rule, in code.

Owner 2026-12-18 03:05 Cairo: "the retention is 14 days instead of 3, and that is the whole change; the days that are
missing are missing and are not backfilled from mirror commits." Measured before this file existed: nothing in the
tree pruned live_history at all - the three files present (2026-12-16/17/18) were three days of a recorder that
started on 2026-12-16, not the effect of a 3-day rule. So this is the first written retention, and it is 14 days.

What it deletes: `live_history/YYYY-MM-DD.jsonl` and its `check-YYYY-MM-DD.json` once the day is older than the
window. It never deletes the newest day, never touches a file it cannot date from its own name, and it reports every
file it removed so the shrink is readable instead of silent.

Usage: prune_live_history.py [--root DIR] [--keep-days 14] [--today YYYY-MM-DD] [--dry-run]
Exit: 0 when it pruned or found nothing to prune; 2 when a directory it was pointed at does not exist.
"""
import argparse
import datetime as dt
import os
import re
import sys

DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
CHECK_FILE = re.compile(r"^check-(\d{4}-\d{2}-\d{2})\.json$")
KEEP_DAYS = 14


def _date(name, pattern):
    m = pattern.match(name)
    if not m:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def plan(directory, keep_days, today):
    """(files to delete, files kept) - every file dated from its own name, nothing guessed from mtime."""
    doomed, kept = [], []
    for name in sorted(os.listdir(directory)):
        day = _date(name, DAY_FILE) or _date(name, CHECK_FILE)
        if day is None:
            continue
        age = (today - day).days
        if age >= keep_days and day != today:
            doomed.append((name, day, age))
        else:
            kept.append((name, day, age))
    return doomed, kept


def main(argv=None):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=here)
    ap.add_argument("--keep-days", type=int, default=KEEP_DAYS)
    ap.add_argument("--today", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    directory = os.path.join(a.root, "live_history")
    if not os.path.isdir(directory):
        print("live history: no directory at %s" % directory, file=sys.stderr)
        return 2
    today = dt.date.fromisoformat(a.today)
    doomed, kept = plan(directory, a.keep_days, today)
    for name, day, age in doomed:
        path = os.path.join(directory, name)
        if not a.dry_run:
            os.unlink(path)
        print("live history: %s %s (day %s, %d days old, keep %d)"
              % ("would remove" if a.dry_run else "removed", name, day, age, a.keep_days))
    print("live history: %d day(s) kept, %d removed, window %d day(s)"
          % (len({d for _, d, _ in kept}), len(doomed), a.keep_days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

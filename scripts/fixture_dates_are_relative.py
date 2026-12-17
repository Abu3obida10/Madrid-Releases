#!/usr/bin/env python3
"""A test that reads a window against `now` may not pin its fixture to an absolute date.

Owner 2026-12-17 (parent 16:41 EET). `test_the_builder_loop_records_a_score_conflict` pinned its centre row to
`2026-12-12T17:00Z` and called a builder whose candidate window is `--hours-back 48`. Five days later the row was
outside the window, `candidates=0`, and five tests failed on a loop that was working. Nothing about the code had
changed: the fixture had stopped measuring and kept reporting a failure that looked like one.

The rule, and why it is narrower than "any old date":
  * A data date is a `YYYY-MM-DD|` match key or a `YYYY-MM-DDTHH:MM` timestamp inside a literal. A date in a comment
    or a docstring is provenance ("2026-12-13 (parent)") and is not read by anything.
  * Measured on this tree: 420 test files carry a data date older than 7 days, and 3186 such dates in total. Most of
    those tests feed a document to a function and read a document back - the date is a value, and an old value is a
    fine value. A blanket rule would have been 420 findings on a green tree, which is a guard nobody keeps.
  * A fixture dies when the code under test compares its date with the clock. So the file has to do both: carry an
    old data date AND pass a window or read the clock. Measured: 9 files, named in the baseline beside this script.

A file on the baseline is a fixture that is already at risk; it is not forgiven, it is counted. Fix one by making its
date relative to the run and take it off the baseline.

Exit 0 when every file that passes a window carries only dates inside the limit (baseline files are reported, not
refused). Exit 1 when a file that passes a window carries a date older than the limit and is not on the baseline.
"""
import argparse
import datetime as dt
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASELINE = os.path.join(ROOT, 'tests', 'fixture_dates.baseline')

# The guard's own test has to spell both halves of the rule - an old date and a window argument - to prove the rule
# fires. Reading it would make the guard refuse the file that tests it, so it is named here and skipped.
SELF_TEST = 'test_fixture_dates_are_relative.py'

DATA_DATE = re.compile(r'(20\d\d)-(\d\d)-(\d\d)[|T]')
WINDOW = re.compile(r'--hours-back|--hours-ahead|skip-fresh|--validity-hours|--reread-window|'
                    r'hours_back|hours_ahead|skip_fresh_minutes|datetime\.now|date\.today')


def scan(tests_dir, limit_days, today):
    """Return {file: [(line, date_text, age_days), ...]} for files that pass a window and carry an old date."""
    found = {}
    for name in sorted(os.listdir(tests_dir)):
        if not name.endswith('.py') or name == SELF_TEST:
            continue
        path = os.path.join(tests_dir, name)
        try:
            text = open(path, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        if not WINDOW.search(text):
            continue
        old = []
        for i, line in enumerate(text.splitlines(), 1):
            for m in DATA_DATE.finditer(line):
                try:
                    d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    continue
                age = (today - d).days
                if age > limit_days:
                    old.append((i, m.group(0), age))
        if old:
            found[name] = old
    return found


def baseline_entries(path):
    if not os.path.exists(path):
        return {}
    out = {}
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        out[line.split()[0]] = line
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--tests-dir', default=os.path.join(ROOT, 'tests'))
    ap.add_argument('--limit-days', type=int, default=7)
    ap.add_argument('--baseline', default=BASELINE)
    a = ap.parse_args(argv)
    today = dt.date.today()
    found = scan(a.tests_dir, a.limit_days, today)
    base = baseline_entries(a.baseline)
    new = {k: v for k, v in found.items() if k not in base}
    for name, hits in sorted(found.items()):
        state = 'baselined' if name in base else 'NEW'
        print('%-9s %-58s %d date(s) older than %d days, oldest %d: line %d %s'
              % (state, name, len(hits), a.limit_days, max(h[2] for h in hits), hits[0][0], hits[0][1]))
    print('files that pass a window and carry an old fixture date: %d (%d baselined, %d new)'
          % (len(found), len(found) - len(new), len(new)))
    if new:
        print('FAIL: a fixture that is read against the clock cannot be pinned to a date that has passed', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

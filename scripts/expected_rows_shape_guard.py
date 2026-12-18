#!/usr/bin/env python3
"""Every `rows` entry in the published expected_lineups.json is the one shape the screen reads.

`LineupsSection` reads exactly one key inside a row object: `count`. Two of its behaviours fail the whole list rather
than one row - a non-object element returns `emptyList()`, and a missing or zero `count` returns `emptyList()` - so a
side whose rows are in another shape does not degrade the screen, it empties it.

2026-12-10: measured on the published file of 2026-12-09T23:08Z, 2 sides (9 rows) still carried
`{position, label_ar, count, from, to}`. The builder that owns `rows` writes `{count: n}` and had corrected every
side on its next write; the old shape survived because that file was written before the builder owned the field, and
the fixture had been carried since 2026-12-08T05:51Z. The suite's own module (`tests/test_expected_lineups_rows.py`)
asserts the same thing, but it runs only inside a suite that runs once a day, and until 0182 that harness counted a
failing subtest as a pass. This guard judges the published file as it stands, every six hours, whatever wrote it.

Reads only the committed file: no network, no arguments, no writes.
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLISHED = os.path.join(ROOT, 'expected_lineups.json')
SHAPE = ['count']
# caca03d8, the commit that gave the builder `rows` in this shape. A file written before it cannot carry the shape,
# and its next accepted build corrects it - that is an old file, not a broken writer. A file written after it and
# still in the old shape is the case this guard exists for.
ROWS_SINCE = '2026-12-09T23:38:20Z'


def _hours_old(written):
    """How old the file is, in one phrase, or a phrase that says the stamp is unreadable."""
    if not written:
        return 'age unknown'
    hours = (dt.datetime.now(dt.timezone.utc) - written).total_seconds() / 3600.0
    if hours < 0:
        return 'stamped %s hours in the future' % ('%.1f' % -hours)
    return '%.1f hours old' % hours


def _instant(value):
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def problems(doc):
    """(checked, bad) where bad is one line per side whose rows are not the shape the screen reads."""
    checked = 0
    bad = []
    for f in doc.get('fixtures') or []:
        key = f.get('match_key')
        for sd in ('home', 'away'):
            side = f.get(sd) or {}
            if 'rows' not in side:
                continue
            rows = side.get('rows')
            if rows is None:
                continue
            checked += 1
            if not isinstance(rows, list) or not rows:
                bad.append('%s %s: rows is %r, not a non-empty list' % (key, sd, rows))
                continue
            for i, row in enumerate(rows):
                if not isinstance(row, dict):
                    bad.append('%s %s: row %d is %r, not an object' % (key, sd, i, row))
                elif list(row) != SHAPE:
                    bad.append('%s %s: row %d has keys %s, the screen reads %s'
                               % (key, sd, i, list(row), SHAPE))
                elif not isinstance(row.get('count'), int) or isinstance(row.get('count'), bool):
                    bad.append('%s %s: row %d count is %r, not an int' % (key, sd, i, row.get('count')))
                elif row['count'] <= 0:
                    bad.append('%s %s: row %d count is %r, and a zero count empties the list'
                               % (key, sd, i, row['count']))
    return checked, bad


def main():
    try:
        with open(PUBLISHED, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::expected rows: cannot read %s: %s - no row is judged this run' % (PUBLISHED, e))
        return 3
    checked, bad = problems(doc)
    stamp = doc.get('generated_at')
    if bad:
        print('expected rows: %d side(s) carry rows in a shape the screen cannot read, of %d sides with rows:'
              % (len(bad), checked))
        for line in bad:
            print('  %s' % line)
        # The two causes need different answers, and a red that does not say which one it is gets skipped instead of
        # read. The file's own stamp decides: before the shape existed it is an old file, after it a writer is wrong.
        written = _instant(stamp)
        since = _instant(ROWS_SINCE)
        # The age is what tells a reader whether to wait or to investigate: the file is rewritten every ~9 minutes,
        # so "old" means "the cycle has not landed yet" in minutes and "the build is dead" in hours. Measured
        # 2026-12-10T04:56Z: the served file was 5.8 hours old and the guard had refused 23 builds - the second case,
        # and the number that says so is this one.
        age = _hours_old(written)
        if written and since and written < since:
            print('  the file is old: generated_at %s (%s) is before the shape existed (%s). The next accepted build '
                  'writes it again and this clears - no code change is owed. If it is still red after a build, the '
                  'build is not writing this file.' % (stamp, age, ROWS_SINCE))
        elif written:
            print('  the file is current: generated_at %s (%s) is after the shape existed (%s), so whatever wrote '
                  'this file is publishing the old shape. This is a regression in the writer, not an old file - the '
                  'builder that owns `rows` is attach_rows in scripts/build_expected_lineups.py.'
                  % (stamp, age, ROWS_SINCE))
        else:
            print('  the file has no readable generated_at (%r), so this guard cannot tell an old file from a '
                  'writer that regressed. Both need a look.' % (stamp,))
        return 1
    print('expected rows: %d sides carry rows, every one of them {count: n} (generated_at %s, %s)'
          % (checked, stamp, _hours_old(_instant(stamp))))
    return 0


if __name__ == '__main__':
    sys.exit(main())

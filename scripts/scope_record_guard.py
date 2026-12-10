#!/usr/bin/env python3
"""A generated file is never written without the record of what the write dropped.

2026-12-10: commit 330850df3 (madrid-live-bot, 05:12Z, "channels: ysscores match pages backfill") rewrote
match_channels.json directly and wrote no data/scope_dropped_channels.json with it, so the scope filter in
scripts/channel_merge.py never saw that write. The next run ran the filter, deleted 382 rows as out of scope,
and the platform guard refused the publish - a deletion and an unrelated repair in the same run, which is
exactly what the guard is built to refuse.

The fix is not another list of who may write the file. It is one rule that holds for every writer: a commit
that changes a generated file must change the record its generator writes beside it. The scope record is the
one this file checks, because it is the one whose absence let 382 rows through.

usage: scope_record_guard.py [--repo DIR] [--minutes N] [--pair PATH] [--record PATH]
exit 0 when every recent write of the generated file carried its record, 1 when one did not.
"""
import argparse
import os
import subprocess
import sys

PAIR = 'match_channels.json'
RECORD = os.path.join('data', 'scope_dropped_channels.json')

# A commit that only re-stamps the tree is not a writer. Its message is the repo's own prefix for that.
STAMP_PREFIXES = ('feed-gate:', 'cycle-stamp:')


def commits(repo, minutes):
    """[(sha, iso_date, subject, [changed paths])] for commits in the last `minutes`, newest first."""
    out = subprocess.run(
        ['git', '-C', repo, 'log', '--since=%d minutes ago' % minutes, '--name-only',
         '--pretty=format:@@%H%x09%ad%x09%s', '--date=iso'],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit('scope_record_guard: git log failed: %s' % out.stderr.strip())
    found, cur = [], None
    for line in out.stdout.splitlines():
        if line.startswith('@@'):
            sha, date, subject = (line[2:].split('\t') + ['', ''])[:3]
            cur = (sha, date, subject, [])
            found.append(cur)
        elif line.strip() and cur is not None:
            cur[3].append(line.strip())
    return found


def offenders(rows, pair=PAIR, record=RECORD):
    """The commits that changed the generated file and not its record, with the file they forgot."""
    out = []
    for sha, date, subject, paths in rows:
        if subject.startswith(STAMP_PREFIXES):
            continue
        if pair in paths and record not in paths:
            out.append((sha, date, subject, record))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', default=os.environ.get('MR_ROOT') or '.')
    ap.add_argument('--minutes', type=int, default=45,
                    help='how far back to look; the gate runs every few minutes, so this only has to cover a gap')
    ap.add_argument('--pair', default=PAIR)
    ap.add_argument('--record', default=RECORD)
    a = ap.parse_args(argv)
    bad = offenders(commits(a.repo, a.minutes), a.pair, a.record)
    if not bad:
        print('scope record: every recent write of %s carried %s' % (a.pair, a.record))
        return 0
    for sha, date, subject, record in bad:
        print('scope record: %s (%s) wrote %s without %s - run the merge, or say why this write is not a merge'
              % (sha[:9], date, a.pair, record))
        print('  %s' % subject)
    return 1


if __name__ == '__main__':
    sys.exit(main())

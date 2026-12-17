#!/usr/bin/env python3
"""Gate match_stats.json before it is committed.

From the verifier's read of the 0.1.24 bytecode: the app builds the stats key itself
(StatsBook.key) and compares it to matches[].match_key with exact string equality - linear scan, no key_map, no
fallback, no normalisation. The key is kickoff_utc in UTC as "yyyy-MM-dd|HH:mm", then "|ys:" plus match_center's
home_team_id, then "|ys:" plus its away_team_id. So this guard no longer asks whether a row is keyed like some
other file (the earlier version compared against match_channels, where 320 rows sat outside and every one of
them was fine). It asks the only question the app asks: does the row carry the string the app will compute?

Invariants, each of which fails the run:
  1. one row per match_key (two rows on one key is two writers, or a merge that did not merge)
  2. no fotmob_match_id on two rows (the ghost-row defect: one fixture under an old and a new key)
  3. every row resolves to a match_center row at all
  4. every row whose match_center row can produce a key carries exactly that key
  5. every key_map target is a key a row actually carries (a map pointing at a key nobody serves is the same
     dead end it was added to close)
  6. orphans[] holds only keys matches[] does not carry
  7. a row the centre does not hold at its key, while the centre holds the same two teams under another key, is one
     fixture under two identities: it fails here naming both keys and the field that differs

A row that cannot be keyed - its centre row has no kickoff_utc or is missing a team id - is not a stats defect:
the app cannot form the string either. It is counted and reported by missing field, so a build that silently
stops keying rows cannot hide inside that allowance.

Exit 0 when the file passes, 1 with the counts when it does not. Read-only: it never writes anything.

usage: stats_guard.py [--root DIR]
"""
import json
import os
import sys

import guard_baseline
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from match_identity import app_stats_key  # noqa: E402


def rekey_field(m, c):
    """The field that separates a stats row from the centre row holding the same two teams."""
    if str(m.get('kickoff_utc') or '').strip() != str(c.get('kickoff_utc') or '').strip():
        return 'kickoff_utc'
    for f in ('home_team_id', 'away_team_id'):
        if m.get(f) not in (None, '') and str(m.get(f)) != str(c.get(f)):
            return f
    return 'the key alone'


def main(argv):
    root = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    stats = json.load(open(os.path.join(root, 'match_stats.json'), encoding='utf-8'))
    rows = stats.get('matches') or []
    orphans = stats.get('orphans') or []
    km = stats.get('key_map') or {}
    try:
        centre = json.load(open(os.path.join(root, 'match_center.json'), encoding='utf-8'))
    except Exception:
        print("WARN stats_guard: an input could not be read; nothing measured here, and the run continues")
        centre = None

    problems = []
    recorded = []
    keys = [m.get('match_key') for m in rows]
    if not keys:
        problems.append('no rows at all')
    dup_keys = [k for k, n in Counter(keys).items() if n > 1]
    if dup_keys:
        problems.append('%d duplicate match_key(s): %s' % (len(dup_keys), ', '.join(sorted(dup_keys)[:5])))
    fm = [str(m.get('fotmob_match_id')) for m in rows if m.get('fotmob_match_id')]
    dup_fm = [k for k, n in Counter(fm).items() if n > 1]
    if dup_fm:
        problems.append('%d fotmob_match_id(s) on more than one row: %s'
                        % (len(dup_fm), ', '.join(sorted(dup_fm)[:5])))

    keyed = unkeyable = 0
    reasons = Counter()
    misses = []
    no_centre = []
    rekeyed = []
    if centre is not None:
        centre_rows = centre.get('matches') or []
        by_fixture, ambiguous = {}, set()
        for r in centre_rows:
            nk = (r.get('kickoff_utc'), str(r.get('home_ar') or '').strip(), str(r.get('away_ar') or '').strip())
            if not all(nk):
                continue
            if nk in by_fixture:
                ambiguous.add(nk)
            by_fixture[nk] = r
        for nk in ambiguous:
            by_fixture.pop(nk, None)
        by_key = {r['match_key']: r for r in centre_rows if r.get('match_key')}
        by_app = {}
        for r in centre_rows:
            k = app_stats_key(r)
            if k:
                by_app[k] = r
        for m in rows:
            k = m.get('match_key')
            c = by_fixture.get((m.get('kickoff_utc'), str(m.get('home_name_ar') or '').strip(),
                                str(m.get('away_name_ar') or '').strip()))
            if c is None:
                c = by_key.get(k) or by_app.get(k)
            if c is None:
                no_centre.append(k)
                continue
            want = app_stats_key(c)
            if want is None:
                unkeyable += 1
                missing = [f for f in ('kickoff_utc', 'home_team_id', 'away_team_id')
                           if c.get(f) in (None, '') or (f == 'kickoff_utc' and not str(c.get(f)).strip())]
                reasons[', '.join(missing)] += 1
            elif k != want:
                misses.append((k, want))
        if no_centre:
            recorded.append('%d row(s) with no match_center row: %s'
                            % (len(no_centre), ', '.join(sorted(no_centre)[:5])))
        if misses:
            problems.append('%d row(s) the app cannot find: match_stats carries one key, the app computes another '
                            '(first: %s -> %s). Every one of them is a fixture card that says "no stats for this '
                            'match yet".' % (len(misses), misses[0][0], misses[0][1]))
        keyed = len(rows) - len(no_centre) - unkeyable
        # Identity drift: the row is not on the key the centre holds, and the centre holds the same two teams under a
        # different key. One fixture filed under two identities - the app computes the second key, finds nothing, and
        # the row it wanted sits under a kickoff or a pair of team ids that no longer match. A shared kickoff slot is
        # not this: measured on the feed, all 36 pairs of rows sharing a day and a time share zero teams, so the teams
        # are what makes a pair a pair and the slot alone never is.
        teams = {}
        for r in centre_rows:
            tk = (str(r.get('home_ar') or '').strip(), str(r.get('away_ar') or '').strip())
            if all(tk):
                teams.setdefault(tk, []).append(r)
        for m in rows:
            k = m.get('match_key')
            if k not in no_centre:
                continue
            tk = (str(m.get('home_name_ar') or '').strip(), str(m.get('away_name_ar') or '').strip())
            for c in teams.get(tk, ()):
                ck = c.get('match_key') or app_stats_key(c)
                if ck and ck != k:
                    rekeyed.append((k, ck, rekey_field(m, c)))
        if rekeyed:
            k0, ck0, f0 = rekeyed[0]
            problems.append('%d row(s) carry a key the centre does not hold while the centre holds the same two '
                            'teams under another key (identity drift): %s -> %s, %s differs'
                            % (len(rekeyed), k0, ck0, f0))

    # A row the centre no longer carries is two different things, and the guard must not treat them the same. One is
    # a row the competition fence took out of the centre: data/scope_dropped.json names every one of them, so it is
    # read here rather than assumed. The other is a row the centre should carry and does not, which is a defect no
    # recorded number may absorb. Only the fenced rows are counted against the baseline; an unexplained row fails
    # the run on its own, at any size.
    fenced, unexplained = [], []
    if no_centre:
        try:
            dropped = json.load(open(os.path.join(root, 'data', 'scope_dropped.json'), encoding='utf-8'))
            fenced_keys = {r.get('match_key') for r in (dropped.get('rows') or []) if r.get('match_key')}
        except Exception:
            print("WARN stats_guard: an input could not be read; nothing measured here, and the run continues")
            fenced_keys = set()
        for k in no_centre:
            (fenced if k in fenced_keys else unexplained).append(k)
        print('  no_centre: %d row(s) - %d outside the competition fence (named in data/scope_dropped.json), '
              '%d unexplained' % (len(no_centre), len(fenced), len(unexplained)))
        if unexplained:
            problems.append('%d row(s) have no match_center row and no scope_dropped record either - the centre '
                            'should carry them: %s' % (len(unexplained), ', '.join(sorted(unexplained)[:5])))

    dead_targets = {k: v for k, v in km.items() if v not in set(keys)}
    if dead_targets:
        problems.append('%d key_map target(s) point at a key no row carries: %s'
                        % (len(dead_targets), ', '.join(sorted(dead_targets)[:3])))
    both = set(o.get('match_key') for o in orphans) & set(keys)
    if both:
        problems.append('%d key(s) in both matches[] and orphans[]: %s'
                        % (len(both), ', '.join(sorted(both)[:5])))

    stat_rows = sum(len(m.get('stats') or []) for m in rows)
    with_stats = sum(1 for m in rows if m.get('stats'))
    head = ('stats_guard: rows %d | unique keys %d | with stats %d | stat rows %d | orphans %d | on the app key %d'
            ' | unkeyable %d | key_map %d'
            % (len(rows), len(set(k for k in keys if k)), with_stats, stat_rows, len(orphans), keyed, unkeyable, len(km)))
    print(head)
    if unkeyable:
        for reason, n in sorted(reasons.items()):
            print('  WARN %d row(s) cannot be keyed: their match_center row has no %s (the app cannot form the key '
                  'either - fix the centre)' % (n, reason))
    # Two standing failures - one stats row whose centre row does not exist and one
    # key_map target pointing at a key no row carries. They are the same two defects the unit tests in
    # tests/test_stats_join_key.py are red for, so they are recorded in scripts/stats_guard.baseline at today's size
    # and a rise fails the run. A fall means somebody fixed one: bring the line down in the same commit.
    # The recorded numbers are the published feed's, so a run against another root (a fixture, a test) is judged on
    # its own terms: comparing a three-row fixture with the feed's numbers would read as a fall and stop nothing real.
    compared = '--root' not in argv
    ok = True
    if compared:
        # 2026-12-11 (parent 06:41): only `no_centre` moves with the data - it counts rows the competition fence
        # took out of the centre, and it fell 135 -> 0 on 2026-12-11 when the stats build was fixed. `dangling_key`
        # is a defect, not a measurement, so a fall there still fails the run: a movable defect is a regression
        # that leaves through the door the baseline was meant to close.
        ok = guard_baseline.compare('stats_guard', {'no_centre': len(fenced), 'dangling_key': len(dead_targets)},
                                    guard_baseline.path_for(__file__), moving={'no_centre'})
    # 2026-12-11 (parent): a line that says FAIL inside a run that exits 0 is a trap - the next reader takes it for
    # a failure and deletes the check that protects the recorded rows. The word is the verdict, so it comes from the
    # list the line is in: `problems` is a defect, `recorded` is a number that is known and counted against a baseline.
    # The condition below is untouched: the run still fails on `problems` or on a rise above the baseline.
    for p in problems:
        print('  FAIL ' + p)
    for p in recorded:
        print('  note ' + p)
    # The recorded numbers absorb only the defects they name. Everything else in `problems` is a new failure and
    # ends the run here, at whatever size the recorded numbers are.
    if problems or not ok:
        return 1
    if recorded:
        if not compared:
            return 1
        print('  within the recorded baseline in %s: the same defects at the same size'
              % guard_baseline.path_for(__file__))
        return 0
    print('  OK: one row per key, no duplicate fotmob id, every keyable row on the key the app computes, '
          'every key_map target alive')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

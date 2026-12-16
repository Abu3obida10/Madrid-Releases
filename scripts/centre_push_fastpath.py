"""Whether the centre lane may fast-forward its commit onto a moved tip instead of rebuilding.

Owner 2026-12-16 21:21 (parent): on run 3606 the centre rebuilt the whole build six times in twenty minutes because
the tip moved, and five of those six tips carried files the centre does not own. A push refused because the tip moved
is not a content conflict, and a three-minute rebuild answers a question nobody asked.

Owner 2026-12-16 21:43 (parent): the fast path is allowed only when every changed path between the base the build
actually used and the new tip is provably outside the centre's inputs, outputs and verify code - "the centre does not
own the file" is not enough. So every entry here was checked against build_match_center.py, not guessed.

Measured 2026-12-16 on run 3607's four tips, with `grep -c` against scripts/build_match_center.py:
  * channel_ys_layer 10, match_events 4, match_stats 2, score_sweep_reads 1  -> the centre READS them, so a tip that
    carries them must rebuild.
  * health/news_status.json 0, data/lane_runs/ 0, data/live_goals_sources.json 0, match_cards.json 0 -> not read.
Only one of the four tips (c6633f8 -> 36e50fe, a single `health/news_status.json`) was clean enough to pass, which is
why this list stays short and named rather than a prefix sweep.
"""

# Paths the centre build provably does not read, does not write and is not built from. Each one is either an exact
# file or a prefix ending in `/`. Every entry is another lane's output, and the count beside it is its references in
# scripts/build_match_center.py at 2026-12-16.
UNRELATED_PATHS = (
    'health/news_status.json',        # 0 - the news lane's own health record
    'data/lane_runs/',                # 0 - each lane's run record
    'data/live_goals_sources.json',   # 0 - the goals lane's source list
    'match_cards.json',               # 0 - the stats lane's card table
)


def can_fast_forward(changed_paths):
    """(allowed, reason). `changed_paths` are the paths the new commits touched, relative to the repository root."""
    paths = [str(p).strip() for p in (changed_paths or []) if str(p).strip()]
    if not paths:
        return True, 'the tip moved with no path this lane can name, so there is nothing for a rebuild to answer'
    outside = [p for p in paths
               if not any(p == entry.rstrip('/') or (entry.endswith('/') and p.startswith(entry))
                          for entry in UNRELATED_PATHS)]
    if outside:
        return False, ('rebuild: %d changed path(s) are inside the centre\'s surface or unknown to this rule, and '
                       'the build\'s dependency set is not bounded in code: %s'
                       % (len(outside), ', '.join(sorted(outside)[:8])))
    return True, ('fast-forward: every changed path is one the centre provably does not read (%s), so the bytes this '
                  'build wrote are still the bytes the tip needs' % ', '.join(sorted(paths)[:8]))


def main(argv=None):
    """CLI for the push loop: exit 0 when the built commit can go onto the new tip unchanged, exit 1 to rebuild.

    The loop passes the changed paths on stdin, one per line, because a path list is a list and not a word-split
    string. Both exits are safe - 1 only means the loop takes the rebuild it already took before this rule existed.
    """
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv not in ([], ['--paths-stdin']):
        sys.stderr.write('usage: centre_push_fastpath.py [--paths-stdin]\n')
        return 2
    paths = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
    allowed, reason = can_fast_forward(paths)
    sys.stdout.write(reason + '\n')
    return 0 if allowed else 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Whether the centre lane may fast-forward its commit onto a moved tip instead of rebuilding.

Owner 2026-12-16 21:21 (parent): on run 3606 the centre rebuilt the whole build six times in twenty minutes because
the tip moved, and five of those six tips carried files the centre does not own - one `live-goals` commit, one
`refresh-stats` commit, one sweep. A push that is refused because the tip moved is not a content conflict, and a
three-minute rebuild answers a question nobody asked.

The rule here is the conservative one the parent asked for: the fast path is allowed only when EVERY changed path is
on a short allowlist of files the centre build provably does not read, does not write, and is not built by. Anything
else - an input, an output, the build, the verifier, or a path this module has never heard of - forces a rebuild.

That is deliberately an allowlist and not a blocklist. The centre build reads more than one file, its dependency
surface is not bounded in code, and a list of things to forbid would be a promise this module cannot keep.
"""

# Paths the centre build does not read, does not write, and is not built from. Every entry is another lane's
# output. A prefix ending in `/` matches a directory.
UNRELATED_PREFIXES = (
    'live_history/',
    'match_events/',
    'lineups/',
    'news/',
)


def can_fast_forward(changed_paths):
    """(allowed, reason). `changed_paths` are the paths the new commits touched, relative to the repository root."""
    paths = [str(p).strip() for p in (changed_paths or []) if str(p).strip()]
    if not paths:
        return True, 'the tip moved with no path this lane can name, so there is nothing for a rebuild to answer'
    outside = [p for p in paths if not any(p == pref.rstrip('/') or p.startswith(pref)
                                          for pref in UNRELATED_PREFIXES)]
    if outside:
        return False, ('rebuild: %d changed path(s) are inside the centre\'s surface or unknown to this rule, '
                       'and the build\'s dependency set is not bounded in code: %s'
                       % (len(outside), ', '.join(sorted(outside)[:8])))
    return True, ('fast-forward: every changed path is outside the centre\'s surface (%s), so the bytes this build '
                  'wrote are still the bytes the tip needs' % ', '.join(sorted(paths)[:8]))

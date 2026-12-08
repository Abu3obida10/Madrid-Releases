#!/usr/bin/env python3
"""What the mirror run's exit code means, in one place a test can reach, with the code itself as the exit code.

`live_from_lane.py` returns 0 when it read the lane and published it, 2 when the lane was paused or empty (a
readable lane with nothing in it - the paused snapshot is the published state), and 3 when the lane could not be
read at all. Anything else is a crash.

Owner 2026-12-08 (parent): the rule was written as two `if` lines inside live-lane-mirror.yml, which is how the
hole opened in the first place - a rule in a YAML file nobody watches. The decision lives here now and the
workflow calls it, so a change to the rule is a change to a function with tests. The exit code of a failing run is
the code live_from_lane.py returned, unchanged: 3 stays 3, a crash stays its own number, and 0 and 2 are the only
codes that pass.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_from_lane as L  # noqa: E402  - the codes live where they are produced, not copied here

READ = 0
PAUSED = L.RC_PAUSED
UNREADABLE = L.RC_UNREADABLE


def passes(rc):
    """True when this code means the mirror did its job, whatever it found."""
    return rc in (READ, PAUSED)


def say(rc):
    """The one line this run owes about its own exit code."""
    if rc == READ:
        return 'the mirror read the lane'
    if rc == PAUSED:
        return ('the lane was paused or empty (rc=%d): the paused state is the published state, nothing else is '
                'owed' % rc)
    if rc == UNREADABLE:
        return ('::error::lane unreadable: live_from_lane.py could not read live_ticks.json (exit %d)' % rc)
    return '::error::live_from_lane.py exited %s' % rc


def main(argv):
    try:
        rc = int(argv[1])
    except (IndexError, ValueError):
        rc = 1
    print(say(rc))
    return 0 if passes(rc) else (rc if rc > 0 else 1)


if __name__ == '__main__':
    sys.exit(main(sys.argv))

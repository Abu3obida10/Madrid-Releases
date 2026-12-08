#!/usr/bin/env python3
"""One shape for what a guard knows: it found nothing, it found a problem, or it could not look.

Owner 2026-12-08 (parent): three guards answer the same three-state question and each said "could not read" in its
own words - and one of them said it in the words of a failure, printing "1434 of 1434 paths differ, 1434 of them a
failure" over 1434 lines that each read "served 429". The states are not interchangeable: a problem is exit 1, not
being able to look is exit 2, and the two are printed with different words so nobody has to work out which one they
are reading. A guard that always fails for a reason that is not the file teaches everyone to ignore it, and then
the day it reports a real loss nobody believes it.

Used by check_served_matches_committed.py, served_refs_guard.py and check_update_manifest.py.
"""

OK, FAILED, UNMEASURED = 0, 1, 2


def could_not_read(name, what, why):
    """The two lines a guard owes when it could not look, and the exit code for that state."""
    print('%s: could not read %s: %s' % (name, what, why))
    print('%s: NOT A PASS - nothing was compared, this run has no opinion on %s' % (name, what))
    return UNMEASURED


def counted(name, read, total, failures=(), why=None):
    """The one summary line for a run that did look, and its exit code."""
    failures = list(failures or ())
    skipped = total - read
    if failures:
        print('%s: %d of %d compared, %d failed%s' % (
            name, read, total, len(failures),
            '; %d could not be read' % skipped if skipped else ''))
        return FAILED
    if skipped:
        print('%s: %d of %d compared, %d could not be read%s - not a pass, this run has no opinion on those' % (
            name, read, total, skipped, ' (%s)' % why if why else ''))
        return UNMEASURED
    print('%s: %d of %d compared, every one matches' % (name, read, total))
    return OK

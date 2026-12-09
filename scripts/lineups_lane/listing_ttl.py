"""How long a day's 365 listing may be reused before it is read again.

Owner 2026-12-09 00:53 Cairo (parent): the day listing was cached for six hours whatever it held, and one fixture
(2026-12-08 20:00, آيك أثينا x غلطة سراي) came out unmapped only because the listing under it was six hours old and
did not carry the game yet.

The rule: a day whose fixture has just started or is about to start is the one a screen is waiting on, so that day
is read every cycle. "About to start" is two hours (the owner's number). "Just started" is the same window the
document keeps a fixture in at all - a fixture that is still in the build must never be resolved against a listing
older than the last cycle, and that window is three hours, not two. Any other day keeps the six hours.
"""
AHEAD_HOURS = 2   # owner 2026-12-09: a fixture about to start
BACK_HOURS = 3    # the window the build keeps a started fixture in; never resolve one of those on an old listing
FAR_TTL = 6 * 3600


def ttl_for_day(day, kickoffs, now):
    """Seconds a listing for `day` may be reused. 0 means read it now."""
    for k in kickoffs:
        if k is None or k.date() != day:
            continue
        delta = (k - now).total_seconds()
        if -BACK_HOURS * 3600 <= delta <= AHEAD_HOURS * 3600:
            return 0
    return FAR_TTL

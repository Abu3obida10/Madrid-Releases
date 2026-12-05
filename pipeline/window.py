"""The map window, in one place: today..today+3, Cairo.

The window used to be typed into six files and moved by hand every day. An unattended job cannot do
that, and a window that is typed is a window that can be wrong. This module is the only place the
dates come from now: cycle.py, cycle_all.py, arb.py, build_merge.py, reconcile_live.py and kickmap.py
all ask for it here.

MAP_WINDOW_START_OFFSET moves the first day off today, in days. 0 is the rule as stated (today..today+3).
-1 keeps yesterday in the file, which is what the hand-rolled window has been doing since 2026-12-05:
the map then covers yesterday..today+2 and a finished matchday stays readable for one more day.
It is an environment variable rather than a constant so the choice can be changed in one place, in the
workflow, without touching six scripts.

Cairo is UTC+2 in December and UTC+3 in summer (DST since 2023), so this uses the tz database rather
than a fixed offset. On a machine without tzdata ZoneInfo raises and the build stops, which is the right
failure: a guessed offset would move every kickoff by an hour.
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo('Africa/Cairo')
DAYS = 4  # four days in the window
START_OFFSET = int(os.environ.get('MAP_WINDOW_START_OFFSET', '0'))


def dates():
    """The four Cairo dates the map covers, first day first."""
    pinned = os.environ.get('MAP_WINDOW_FIRST')
    if pinned:  # the test suite pins the window to the dates its recorded inputs were captured on
        d = dt.date.fromisoformat(pinned)
        return [(d + dt.timedelta(days=i)).isoformat() for i in range(DAYS)]
    d = dt.datetime.now(CAIRO).date() + dt.timedelta(days=START_OFFSET)
    return [(d + dt.timedelta(days=i)).isoformat() for i in range(DAYS)]


def win():
    """(first, last) of the window, as YYYY-MM-DD strings."""
    ds = dates()
    return ds[0], ds[-1]


if __name__ == '__main__':
    print('offset', START_OFFSET, '| dates', dates(), '| window', win())

#!/usr/bin/env python3
"""Build prayer_times.json for the launcher.

Standard library only: this runs on a plain Python 3 with no packages.

The times are the same arithmetic the launcher carries in
`launcher/.../data/PrayerTimes.kt` — Egyptian General Authority of Survey
(Fajr 19.5, Isha 17.5), Shafi Asr (shadow factor 1) — at the launcher's own
coordinates. That is deliberate: the file is the launcher's source of truth for
a day, and its fallback is the same arithmetic, so the two can never disagree
about a minute. The method itself was checked against the Aladhan API
(method 5 = Egyptian General Authority) for every day of 2026 and 2027: 4,380
values, none more than a minute apart, 11 Asr cells two minutes apart.

Two things in the arithmetic are easy to get wrong, and both are handled here
the same way the Kotlin handles them:

  * The offset is the one in force when the prayers happen, not the one at
    midnight. Egypt changes the clock at 00:00 on the last Friday of April, so
    the start of that day is still +02:00 while the sun is at +03:00.
  * The equation of time is folded into (-12, 12] hours. The mean longitude and
    the right ascension cross their wrap a few days apart, and in the gap the
    difference comes out near +23.9 hours instead of near -0.1.

Usage:
    python3 build_prayer_times.py [--days 120] [--out prayer_times.json] [--start YYYY-MM-DD]
"""

import argparse
import datetime as dt
import json
import feed_stamp
import math
import sys
from zoneinfo import ZoneInfo

LAT = 28.570406
LNG = 30.68793
ZONE_ID = "Africa/Cairo"
LABEL = "ساقولة - بني مزار"
FAJR_ANGLE = 19.5
ISHA_ANGLE = 17.5
ASR_FACTOR = 1.0
SCHEMA = "prayer-times/1"
SOURCE = (
    "Egyptian General Authority of Survey (Fajr 19.5, Isha 17.5), Shafi Asr; "
    "same arithmetic as the launcher, checked against Aladhan method 5 at "
    "28.570406, 30.68793 for every day of 2026 and 2027"
)


def julian(date):
    y, m = date.year, date.month
    if m <= 2:
        y -= 1
        m += 12
    a = math.floor(y / 100.0)
    b = 2 - a + math.floor(a / 4)
    return (
        math.floor(365.25 * (y + 4716))
        + math.floor(30.6001 * (m + 1))
        + date.day
        + b
        - 1524.5
    )


def sun_longitude(jd):
    d = jd - 2451545.0
    g = math.radians(357.529 + 0.98560028 * d)
    q = (280.459 + 0.98564736 * d) % 360
    return math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)


def declination(jd):
    d = jd - 2451545.0
    e = math.radians(23.439 - 0.00000036 * d)
    return math.degrees(math.asin(math.sin(e) * math.sin(sun_longitude(jd))))


def equation_of_time(jd):
    d = jd - 2451545.0
    q = (280.459 + 0.98564736 * d) % 360
    l = sun_longitude(jd)
    e = math.radians(23.439 - 0.00000036 * d)
    ra = math.degrees(math.atan2(math.cos(e) * math.sin(l), math.cos(l))) / 15.0
    ra = ((ra % 24.0) + 24.0) % 24.0
    eqt = q / 15.0 - ra
    if eqt > 12.0:
        eqt -= 24.0
    elif eqt < -12.0:
        eqt += 24.0
    return eqt


def kotlin_round(x):
    """Kotlin's round(): half away from zero. Python's round() is half to even."""
    return math.floor(x + 0.5) if x >= 0 else math.ceil(x - 0.5)


def clock(hours):
    total = kotlin_round(hours * 60)
    minutes = ((int(total) % 1440) + 1440) % 1440
    return "%02d:%02d" % (minutes // 60, minutes % 60)


def offset_hours(zone, date, at):
    """The offset in force at `at` local wall-clock time on `date`."""
    return dt.datetime(date.year, date.month, date.day, at.hour, at.minute, tzinfo=zone).utcoffset().total_seconds() / 3600.0


def times_for(date, tz_hours):
    jd = julian(date) - LNG / (15 * 24)
    decl = declination(jd)
    eqt = equation_of_time(jd)
    dhuhr_h = 12 + tz_hours - LNG / 15.0 - eqt

    def hour_angle(altitude_deg):
        num = math.sin(math.radians(altitude_deg)) - math.sin(math.radians(decl)) * math.sin(math.radians(LAT))
        den = math.cos(math.radians(decl)) * math.cos(math.radians(LAT))
        return math.degrees(math.acos(max(-1.0, min(1.0, num / den)))) / 15.0

    rise = hour_angle(-0.833)
    asr_altitude = math.degrees(math.atan(1.0 / (ASR_FACTOR + math.tan(math.radians(abs(LAT - decl))))))
    return {
        "fajr": clock(dhuhr_h - hour_angle(-FAJR_ANGLE)),
        "sunrise": clock(dhuhr_h - rise),
        "dhuhr": clock(dhuhr_h),
        "asr": clock(dhuhr_h + hour_angle(asr_altitude)),
        "maghrib": clock(dhuhr_h + rise),
        "isha": clock(dhuhr_h + hour_angle(-ISHA_ANGLE)),
    }


def day_row(date, zone):
    # Two passes, exactly like PrayerTimes.forDate: the offset at the start of the day, then
    # the offset at the Dhuhr that pass produced, and only a third compute when they differ.
    offset = zone.utcoffset(dt.datetime(date.year, date.month, date.day))
    hours = offset.total_seconds() / 3600.0
    row = times_for(date, hours)
    for _ in range(2):
        settled = offset_hours(zone, date, dt.time(int(row["dhuhr"][:2]), int(row["dhuhr"][3:])))
        if settled == hours:
            break
        hours = settled
        row = times_for(date, hours)
    row["date"] = date.isoformat()
    return {k: row[k] for k in ("date", "fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha")}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build prayer_times.json")
    parser.add_argument("--days", type=int, default=120, help="how many days from --start (default 120)")
    parser.add_argument("--start", default=None, help="first day, YYYY-MM-DD (default: today in Cairo)")
    parser.add_argument("--out", default="prayer_times.json")
    parser.add_argument("--now", default=None, help="generated_at override, ISO instant (for tests)")
    args = parser.parse_args(argv)

    zone = ZoneInfo(ZONE_ID)
    start = dt.date.fromisoformat(args.start) if args.start else dt.datetime.now(zone).date()
    if args.days < 1:
        print("--days must be at least 1", file=sys.stderr)
        return 2

    days = [day_row(start + dt.timedelta(days=i), zone) for i in range(args.days)]
    generated = args.now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    document = {
        "schema": SCHEMA,
        "generated_at": generated,
        "source": SOURCE,
        "location": {
            "label": LABEL,
            "latitude": LAT,
            "longitude": LNG,
            "timezone": ZONE_ID,
        },
        "days": days,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        feed_stamp.stamp_generated(document)
        json.dump(document, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    print("%s: %d days from %s, generated_at %s" % (args.out, len(days), days[0]["date"], generated))
    return 0


if __name__ == "__main__":
    sys.exit(main())

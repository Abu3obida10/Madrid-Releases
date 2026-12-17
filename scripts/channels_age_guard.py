#!/usr/bin/env python3
"""How old the channels file is, checked from OUTSIDE the lane that writes it.

Owner 2026-12-10 (parent): «any gap > 3 hours in a lane that runs every 30 minutes = visible failure, not
silence». The guard that already existed (`channel_layer_guard.py --warn-hours 4 --max-hours 12`) runs inside
refresh-channels-live.yml, so it can only speak about a run that happened - a lane that stops takes its own guard
with it, which is how a 19-hour gap (2026-12-09T15:53Z to 2026-12-10T11:07Z) passed without a single red run.

This guard is called by guards-worker.yml, a different workflow on its own schedule, and it reads only the
checkout: it costs no worker request and it fails when the published file is older than its lane's cadence allows.

It checks two files, because they fail the same way:
  * match_channels.json - the file refresh-channels-30 rebuilds every 30 minutes.
  * pipeline/elgoal_weekly.json - the weekly commentator table the centre lane applies. Nothing fetched it, so it
    sat at 2026-12-09T22:16:00Z while every centre build reported success: a reader reading a memory nobody
    refreshed. A snapshot older than its own cadence is the same defect as a silent lane.
"""
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHANNELS = os.path.join(ROOT, 'match_channels.json')
ELGOAL = os.path.join(ROOT, 'pipeline', 'elgoal_weekly.json')

sys.path.insert(0, HERE)
import lane_cadence  # noqa: E402 - the lane's cadence decides the limit; one place, one number

# 2026-12-16 (parent 12:43 Cairo): this said 3.0 while assert_content_age allowed the same file 6 - two numbers
# for one file. Both now come from the lane's cadence: 30 minutes x 2 cycles = one hour.
MAX_HOURS = lane_cadence.limit_h('refresh-channels-30')
ELGOAL_MAX_HOURS = 6.0   # the table is updated hourly and read every centre build


def arg(argv, name, default=None):
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + '='):
            return a.split('=', 1)[1]
    return default


def stamp_of(doc):
    """The file's own stamp, with the version marker the feed stamp appends (`...#196012bb`) cut off."""
    # 2026-12-15 (parent 18:49 Cairo): the generation clock is tried first. `updated` is a write stamp - the file
    # channel_ys_layer.json said it was fresh at 22:54Z while the newest page behind it had been read at 08:03Z - and
    # `updated_at` is a write stamp too. generated_utc / generated_at say when the content was made. The write stamps
    # stay as the fallback, so a file that carries only one of them is stamped exactly as before.
    for key in ('generated_utc', 'generated_at', 'updated', 'updated_at'):
        v = doc.get(key)
        if isinstance(v, str) and v.strip():
            return v.split('#', 1)[0].strip()
    return ''


def parse_ts(text):
    if not text:
        return None
    t = str(text).strip().replace('Z', '+00:00')
    try:
        when = dt.datetime.fromisoformat(t)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(dt.timezone.utc)


def age_hours(text, now):
    when = parse_ts(text)
    if when is None:
        return None
    return (now - when).total_seconds() / 3600.0


def check(path, key, now, max_hours, label, argv=None):
    """(failed, line): one file's age, with the sentence the run prints either way."""
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        print("WARN channels_age_guard: an input could not be read; nothing measured here, and the run continues")
        return True, '%s: could not be read (%s: %s) - the file a lane publishes is missing or broken' % (
            label, type(e).__name__, e)
    stamp = stamp_of(doc) if key is None else (doc.get(key) or '')
    age = age_hours(stamp, now)
    if age is None:
        return True, '%s: carries no readable timestamp (%r) - nothing can say whether it is current' % (
            label, stamp)
    fresh = age <= max_hours
    line = '%s: stamp %s, %.1f h old (limit %.1f h) - %s' % (
        label, stamp, age, max_hours, 'current' if fresh else 'STALE')
    return (not fresh), line


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    now = parse_ts(arg(argv, '--now')) or dt.datetime.now(dt.timezone.utc)
    max_hours = float(arg(argv, '--max-hours', MAX_HOURS))
    elgoal_max = float(arg(argv, '--elgoal-max-hours', ELGOAL_MAX_HOURS))
    channels = arg(argv, '--channels') or CHANNELS
    elgoal = arg(argv, '--elgoal') or ELGOAL
    failures = []
    for path, key, limit, label in ((channels, None, max_hours, 'match_channels.json'),
                                    (elgoal, 'read_at_utc', elgoal_max, 'pipeline/elgoal_weekly.json')):
        failed, line = check(path, key, now, limit, label)
        print(line)
        if failed:
            failures.append(label)
    if failures:
        print('BLOCKING channels_age_guard: %s older than its lane allows. A lane that stops is a visible failure, '
              'not a quiet one: find the run that did not happen.' % ', '.join(failures))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

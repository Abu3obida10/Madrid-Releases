#!/usr/bin/env python3
"""A reader that has not read its source is not healthy.

docs/reader-freshness.md states the rule: every reader writes the time it last read its source, and health fails when
that time is older than a number in scripts/feed_gate/limits.json. This checks the day listing
(pipeline/ys_day_layer.json) against that number.

Why it exists (2026-12-08): the day-listing step failed at its fetch on the runner for a day while the workflow treated
it as a warning, so the lane looked green and its layer stayed eighteen hours old. A number in a file can be tested;
"looks fresh" is what let that through.

Usage: check_layer_freshness.py [--now ISO8601] [--layer PATH] [--limits PATH]
Exit 0 when fresh or when no number is configured for the file, 1 when stale or unreadable.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LAYER = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
DEFAULT_LIMITS = os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json')

# The published layers this gate must judge. A layer on this list with no number in limits.json is a FAILURE, not
# a quiet pass: "no source_read_stale_after_hours configured, not judged" exits 0 and reads green in every report,
# which is how a published layer went unjudged - `match_details/index.json` was not on any call site's list at all
# and nothing said so. A gate that skips the case it was written for is worse than no gate.
MANDATORY_LAYERS = (
    'pipeline/ys_day_layer.json',
    'competition_standings.json',
    'match_details/index.json',
    # Owner 2026-12-12 (parent): a crest map with no age guard is how 38 teams disappear in silence. The refresh
    # lane failed on both of its runs (2026-12-10 04:14Z, 2026-12-11 04:09Z) behind a `::warning::`, the file kept
    # its old generated_at, and nothing in the gate said a word - the same shape as the day listing that sat dead
    # for eighteen hours while the lane read green.
    'team_crests.json',
    # Owner 2026-12-14 (parent 12:29 Cairo): match_live.json is the file every live screen reads and no gate judged it
    # at all - limits.json carried four layers and not this one. It is on the list now, judged on its rows.
    'match_live.json',
)


def stale_after_hours(limits_path, key):
    with open(limits_path, encoding='utf-8') as fh:
        limits = json.load(fh) or {}
    table = limits.get('source_read_stale_after_hours') or {}
    value = table.get(key)
    return float(value) if value is not None else None


def check(layer_path, limits_path, now=None):
    """(ok, message). ok is True when fresh, unconfigured or unreadable-by-design is never True."""
    now = now or dt.datetime.now(dt.timezone.utc)
    key = os.path.relpath(layer_path, ROOT).replace(os.sep, '/')
    limit = stale_after_hours(limits_path, key)
    if limit is None:
        if key in MANDATORY_LAYERS:
            return False, ('%s: this layer must be judged and has no source_read_stale_after_hours in %s - '
                           '"not judged" is not a pass' % (key, os.path.basename(limits_path)))
        return True, '%s: no source_read_stale_after_hours configured, not judged' % key
    try:
        with open(layer_path, encoding='utf-8') as fh:
            doc = json.load(fh) or {}
    except Exception as e:  # noqa: BLE001 - an unreadable layer is not fresh, it is unknown
        return False, '%s: unreadable (%s)' % (key, e)
    # Owner 2026-12-14 (parent 12:29 Cairo): this layer is judged on its rows, not on its root. A quiet night has no
    # live window at all, and `data_as_of` on a quiet night is correctly hours old - a gate that stays red every quiet
    # night is a gate people learn to skip. Zero live rows passes and says why; a row in a live window whose read is
    # past the limit fails, and that is the only thing the number is for.
    if 'rows_live' not in doc and key == 'match_live.json':
        # Owner 2026-12-14 (parent 12:29 Cairo): without rows_live this layer cannot be judged at all - a quiet night
        # and a dead lane look the same, and the updated_at fallback would call a rebuilt-but-empty file young. That is
        # not a quiet pass and not a false red: it names the writer's fix (scripts/live_from_lane.py publishes
        # rows_live, data_as_of and a per-row availability) and clears itself the first time that writer runs.
        return False, ('%s: the writer does not publish rows_live yet, so a quiet night and a dead lane look the same '
                       'and the root age means nothing - scripts/live_from_lane.py publishes rows_live, data_as_of and '
                       'a per-row availability; this layer is unjudgeable until it does' % key)
    if 'rows_live' in doc:
        root = str(doc.get('data_as_of') or '')
        try:
            root_at = dt.datetime.strptime(root[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
            root_age = '%.1f hours old' % ((now - root_at).total_seconds() / 3600.0)
        except ValueError:
            root_age = 'absent or unreadable'
        # 2026-12-15 (parent 20:41 Cairo): `int(doc.get('rows_live') or 0)` turned a null into a zero, so a layer that
        # said nothing about its live window read as "no live window" - a quiet night, and a pass. Absence is not
        # zero: the number this gate is built on has to be stated. A null is refused with the fact it is missing, and
        # a value that is not a count is refused too instead of being coerced to 0.
        raw_live = doc.get('rows_live')
        if raw_live is None:
            return False, ('%s: rows_live is present and null - "no live window" and "nothing said about the live '
                           'window" are not the same fact, and this gate cannot pass on the second one; the writer '
                           'publishes a count (0 on a quiet night) or leaves the key out' % key)
        if isinstance(raw_live, bool):
            return False, ('%s: rows_live is %r, a boolean rather than a count' % (key, raw_live))
        try:
            live_rows = int(raw_live)
        except (TypeError, ValueError):
            return False, ('%s: rows_live is %r, which is not a count - a layer that cannot say how many rows are in '
                           'its live window cannot be judged fresh' % (key, raw_live))
        if live_rows == 0:
            return True, ('%s: no live window (rows_live 0), so no row in it claims to be current; data_as_of %s, %s '
                          '- the root is printed, not judged' % (key, root or 'absent', root_age))
        if not root.strip():
            return False, ('%s: %d live row(s) and no data_as_of - a live window with no read clock is not fresh'
                           % (key, live_rows))
        stamp = root
        stamp_field = 'data_as_of'
        fallback = ''
    else:
        # 2026-12-18 (parent 11:37 Cairo): the message named `source_read_at` whatever the stamp really was - it read
        # `source_read_at or generated_at`, and printed "its source was last read <generated_at>" with the age of that
        # other field. A gate that prints a date and an age from two different fields is worse than a red one: it
        # teaches people to skip red. The field the number came from is carried with it and printed beside it.
        if str(doc.get('source_read_at') or '').strip():
            stamp = str(doc['source_read_at'])
            stamp_field = 'source_read_at'
        elif str(doc.get('generated_at') or '').strip():
            stamp = str(doc['generated_at'])
            stamp_field = 'generated_at'
        else:
            stamp = ''
            stamp_field = 'absent'
    if 'rows_live' not in doc and not stamp.strip() and isinstance(doc.get('competitions'), dict):
        # competition_standings.json: updated_at is a content stamp and does not move when nothing changed, so the
        # read time is the newest per-competition fetched_at (2026-12-08, parent: it sat dead for six hours behind a
        # green gate because the gate judged shape, not age).
        stamp = max((str(v.get('fetched_at') or '') for v in doc['competitions'].values() if isinstance(v, dict)),
                    default='')
        stamp_field = 'competitions[].fetched_at' if stamp.strip() else stamp_field
    # `updated_at` is the last resort and says so in the message: it moves when the file is written, not when the
    # source was read, so it can make a lane that rebuilds stale data look young. It is never the primary stamp.
    if 'rows_live' not in doc:
        fallback = ''
    if 'rows_live' not in doc and not stamp.strip() and str(doc.get('updated_at') or '').strip():
        stamp = str(doc['updated_at'])
        stamp_field = 'updated_at'
        fallback = (' [fallback stamp: updated_at, which moves when this file is written, not when its source was '
                    'read - the layer should write source_read_at]')
    try:
        at = dt.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return False, '%s: no readable stamp (%r from %s)%s' % (key, stamp, stamp_field, fallback)
    age = (now - at).total_seconds() / 3600.0
    if age > limit:
        # Owner 2026-12-18 (parent 15:04 EET): an old stamp has more than one cause, and this line used to name only
        # one of them. Measured today: competition_standings.json sat at 09:39:01Z for 3.7 hours while the build was
        # reading its source every cycle and the content guard refused the write, so the served bytes never changed.
        # The gate said "the lane is not reading its source" and sent two hours of work at the read, which was fine.
        # The attempt record is on the file itself: when it says refused, the write is what stopped, and the refusal
        # is what to print.
        attempt = doc.get('write_attempt') if isinstance(doc.get('write_attempt'), dict) else {}
        refused = bool(attempt.get('refused'))
        if refused:
            why = ''
            refusals = attempt.get('refusals')
            if isinstance(refusals, list) and refusals:
                last = refusals[-1]
                if isinstance(last, dict):
                    why = str(last.get('reason') or last.get('message') or '')
                else:
                    why = str(last)
            elif attempt.get('reason'):
                why = str(attempt['reason'])
            return False, ('%s: its %s is %s, %.1f hours ago, over the %.1f hour limit - and the last write was '
                           'REFUSED at %s, so the served file is the file from before that refusal. The lane may be '
                           'reading its source; what stopped is the write. Refusal: %s%s'
                           % (key, stamp_field, stamp, age, limit, attempt.get('at') or 'unknown', why or 'not recorded',
                              fallback))
        return False, ('%s: its %s is %s, %.1f hours ago, over the %.1f hour limit - no refused write is recorded on '
                       'the file, so the lane is not reading its source%s' % (key, stamp_field, stamp, age, limit,
                                                                              fallback))
    return True, '%s: %s is %s, %.1f hours ago, inside the %.1f hour limit%s' % (key, stamp_field, stamp, age, limit,
                                                                                    fallback)


def stalled_before_write(key, prev_stamp, now=None, limits_path=None):
    """The line to print when the file this write replaced was already past the limit.

    A gate that runs on a schedule sees the file at the moment it looks. If a lane stops for 81 minutes, the run
    that comes back writes a fresh file, and the stall is never visible anywhere - the file is young again by the
    time anyone checks. The clock that carries the stall is the one the file held *before* this write, so the first
    run after a stall is the one that reports it. Returns None when the old file was inside the limit, when there
    is no previous clock (a first build is not a stall), or when no number is configured for the key.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    limit_hours = stale_after_hours(limits_path or DEFAULT_LIMITS, key)
    if limit_hours is None:
        return None
    stamp = str(prev_stamp or '').strip()
    if not stamp:
        return None
    try:
        at = dt.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    age_min = (now - at).total_seconds() / 60.0
    limit_min = limit_hours * 60.0
    if age_min <= limit_min:
        return None
    return ('freshness: %s was %.1f min old before this write (limit %g) - the pipeline stalled, '
            'the file did not go stale by itself' % (key, age_min, limit_min))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--layer', default=DEFAULT_LAYER)
    ap.add_argument('--limits', default=DEFAULT_LIMITS)
    ap.add_argument('--all', action='store_true',
                    help='judge every layer in MANDATORY_LAYERS, and fail if any of them is missing a limit')
    ap.add_argument('--now')
    a = ap.parse_args(argv)
    now = None
    if a.now:
        now = dt.datetime.strptime(a.now[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    layers = [os.path.join(ROOT, rel) for rel in MANDATORY_LAYERS] if a.all else [a.layer]
    failed = 0
    for layer in layers:
        ok, message = check(layer, a.limits, now)
        print(message)
        if not ok:
            print('::error::' + message)
            failed += 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

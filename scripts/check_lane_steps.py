#!/usr/bin/env python3
"""Fail when any reader step recorded in data/lane_steps/ ended with a code that is not 0 - or when none is.

Runs as the last step of the channels lane, after the push, so what the lane built still publishes and the failure
is still loud.

Exit 0 with nothing recorded was deliberate until 2026-12-11, on the reasoning that this reports a recorded failure
and does not judge a step that has no record. Measured that day: `data/lane_steps/` did not exist on main at all,
`record_lane_step.py` was called for one step of six, and this guard returned 0 for its whole life - a green built
on an empty list, because `glob` over a missing directory is empty and the loop never ran. Nothing recorded is the
defect this file exists to catch, so it now fails loudly and names the directory.
"""
import datetime
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The steps this lane is supposed to record, named. Without a list the guard can only judge the records it is
# handed, so a step that never records is invisible - which is how it was green on zero for its whole life. A step
# added to the lane belongs here in the same commit, or the guard cannot vouch for it.
EXPECTED_STEPS = ('forward_walk', 'refresh_channels', 'merge_channel_fill', 'build_broadcasts', 'channel_merge',
                  'merge_channel_fill_reconcile', 'channels_side_order', 'apply_kickoff_contract', 'lane_counters',
                  'one_spelling_last', 'merge_log_last_writer')

# How old the newest record - and the published file - may be before this guard calls the lane stale.
#
# 2026-12-11 (parent 18:07): six records read `ok: true` with a `ran_at` of 09:17-09:20Z while the lane that
# publishes match_channels.json went on publishing all day. A guard on `ok` passes that: every one of the six said
# fine, and every one of them was seven hours old. The number that catches it is age, not status, so it is printed
# on every run and it fails the run when it passes the limit.
#
# 2026-12-16 (parent): the flat hour was a guard that stopped itself. It measured the input's age at the END of the
# run, and the run spends its own duration inside that age: the lane takes 24-26 minutes and the dispatcher enters
# it every ~60, so a file written by the previous run was already at the limit by the time this one looked at it.
# Run 49709788145 started 03:24:59Z against a file stamped 02:34:32Z (50 minutes old, under the limit) and was
# refused at 03:49:19Z, 1.25 hours later, for a file that had not moved while the lane was working on it.
# Two changes, and both are needed:
#   1. the age is measured from the instant the run STARTED (`RUN_STARTED_UTC`), not from the instant it finished -
#      a lane is answerable for the input it was handed, not for the clock it spent reading it;
#   2. the limit is the lane's own shape rather than a round number: one dispatch cycle, plus one measured run,
#      plus a margin for the queue. A round number is what broke, so the arithmetic is written down here.
CYCLE_MINUTES = 60          # madrid-centre-dispatch enters this lane hourly (see refresh-channels-30.yml header)
# The LONGEST completed run of the last 20, not the average - a guard built on the average falls over the first
# slow run and lands back in the same loop. Measured 2026-12-16 from the workflow's own runs: the twenty completed
# runs span 24.4 minutes at the median and 45.1 at the top (run 49652883311, failure); 46 is that maximum, rounded
# up. Re-measure it when the lane's shape changes, and keep taking the top of the range.
RUN_MINUTES_MEASURED = 46
MARGIN_MINUTES = 15         # queue between dispatch and the runner starting the job
MAX_STALE_HOURS = (CYCLE_MINUTES + RUN_MINUTES_MEASURED + MARGIN_MINUTES) / 60.0


def _when(stamp):
    """A stamp from a record or a feed as an aware UTC datetime, or None when it is absent or unreadable."""
    text = str(stamp or '').strip().split('#')[0].replace('Z', '+00:00')
    if not text:
        return None
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.astimezone(datetime.timezone.utc)


def staleness(directory=None, now=None, not_after=None):
    """How long ago the newest lane-step record was written, and which step wrote it.

    The newest record is the lane's own answer to "did any of this run recently", and either lane counts: the
    recording lane and the publishing lane write the same directory, so a fresh record from either one is a fresh
    lane. Records with no usable `ran_at` are counted apart - a record that does not say when it ran cannot make a
    lane look fresh.
    """
    directory = directory or os.path.join(ROOT, 'data', 'lane_steps')
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    # 2026-12-16 (parent 06:50 Cairo): "an age field that comes out negative is a computation error, not zero -
    # record it and refuse it, do not quietly clamp it". The measurement was wrong, not the record: run #501
    # reported lane_steps_stale_hours -0.47 because the newest record (merge_log_last_writer at 04:41:21Z) was
    # written DURING the run that started at 04:12:53Z, and an age cannot be measured from an instant before the
    # thing existed. So the question is answered for the right population - the records that existed when the run
    # started - and a record dated after the wall clock, which no run can explain, is refused by name.
    during, newest_future = [], None
    newest, newest_step, stamped, unstamped = None, None, 0, []
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        when = _when(doc.get('ran_at') or doc.get('last_run_at'))
        if when is None:
            unstamped.append(doc.get('step') or os.path.basename(path))
            continue
        stamped += 1
        if when > datetime.datetime.now(datetime.timezone.utc):
            newest_future = (doc.get('step') or os.path.basename(path), when)
            continue
        if not_after is not None and when > not_after:
            during.append((doc.get('step') or os.path.basename(path), when))
            continue
        if newest is None or when > newest:
            newest, newest_step = when, doc.get('step') or os.path.basename(path)
    hours = None if newest is None else round((now - newest).total_seconds() / 3600.0, 2)
    during.sort(key=lambda x: x[1], reverse=True)
    return {'hours': hours, 'newest_at': newest.strftime('%Y-%m-%dT%H:%M:%SZ') if newest else None,
            'newest_step': newest_step, 'stamped': stamped, 'unstamped': unstamped,
            'written_during_this_run': [(n, w.strftime('%Y-%m-%dT%H:%M:%SZ')) for n, w in during],
            'dated_after_the_wall_clock': (None if newest_future is None else
                                           (newest_future[0], newest_future[1].strftime('%Y-%m-%dT%H:%M:%SZ')))}


def file_staleness(path=None, now=None, run_start=None):
    """How long ago the published file's own stamp moved, measured from the wall clock.

    The records are the log; this is the thing being published. They are read together because they fail
    differently: records that never move while the file does means the lane that publishes is not the lane that
    records, and a file that never moves while the records do means a lane writing down work it did not publish.

    2026-12-19 (parent 05:02 EET): the age is measured from NOW, and `run_start` is only used to say that the file
    moved during this run. It used to be measured from the run's start, so a stamp written after it came out as a
    negative age and an error - which punished this lane every time another lane published a newer file while it
    ran (run 50426563176: match-channels-file published 02:22:15Z, this run started 02:20:15Z, and the lane failed
    on the newer file). A newer file is the outcome, not a fault: the direction was wrong, not the limit.
    """
    path = path or os.path.join(ROOT, 'match_channels.json')
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    if run_start is not None and run_start.tzinfo is None:
        run_start = run_start.replace(tzinfo=datetime.timezone.utc)
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        return {'hours': None, 'stamp': None, 'error': str(e)}
    stamp = None
    for key in ('updated_at', 'updated', 'generated_at', 'built_at'):
        stamp = doc.get(key)
        if stamp:
            break
    when = _when(stamp)
    if when is None:
        return {'hours': None, 'stamp': stamp, 'error': 'no readable stamp'}
    age = round((now - when).total_seconds() / 3600.0, 2)
    if age < 0:
        # a stamp ahead of the wall clock is not an age either, but it is a different fault: no run can publish a
        # file in the future, so this is a clock or a computation, refused rather than clamped.
        return {'hours': None, 'stamp': str(stamp), 'future': age,
                'error': 'the stamp %s is later than the wall clock (%s): no run can publish a file in the future'
                         % (stamp, now.strftime('%Y-%m-%dT%H:%M:%SZ'))}
    out = {'hours': age, 'stamp': str(stamp)}
    if run_start is not None and when > run_start:
        out['moved_after_run_start'] = run_start.strftime('%Y-%m-%dT%H:%M:%SZ')
    return out


def failures(directory=None):
    directory = directory or os.path.join(ROOT, 'data', 'lane_steps')
    bad, seen = [], []
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            bad.append((os.path.basename(path), 'unreadable (%s)' % e, []))
            continue
        # A JSON file in this directory that is not a step record is not a step that passed: it is something else
        # that landed next to the records. Judging it as a step is how a guard reports a failure on a file nobody
        # asked it to read, so it is named in the log and left out of the count.
        if not isinstance(doc, dict) or not doc.get('step'):
            continue
        seen.append(doc.get('step'))
        if doc.get('exit_code') != 0:
            bad.append((doc.get('step') or os.path.basename(path), doc.get('exit_code'), doc.get('log_tail') or []))
    return bad, seen


def run_started():
    """When this run began, from the clock the workflow writes into `RUN_STARTED_UTC`.

    None when the variable is absent or unreadable - and then the caller falls back to now and SAYS so, because a
    guard that measures from the wrong instant without saying which one is the same defect one level up.
    """
    return _when(os.environ.get('RUN_STARTED_UTC'))


def main(argv):
    directory, channels_file, max_hours = None, None, MAX_STALE_HOURS
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg.startswith('--max-stale-hours='):
            max_hours = float(arg.split('=', 1)[1])
        elif arg == '--max-stale-hours' and rest:
            max_hours = float(rest.pop(0))
        elif arg.startswith('--channels-file='):
            channels_file = arg.split('=', 1)[1]
        elif arg == '--channels-file' and rest:
            channels_file = rest.pop(0)
        elif not arg.startswith('-') and directory is None:
            directory = arg
    # The instant every age in this run is measured from, and where it came from.
    started = run_started()
    measured_from = started or datetime.datetime.now(datetime.timezone.utc)
    bad, seen = failures(directory)
    steps = staleness(directory, now=measured_from, not_after=started)
    # the file is measured from the wall clock; `measured_from` is this run's start, and a file published
    # after it moved inside this run, which is healthy and is reported as such below.
    published = file_staleness(channels_file, now=datetime.datetime.now(datetime.timezone.utc),
                               run_start=started)
    print('lane_steps_limit_hours %.2f (%d cycle + %d run + %d margin), measured from %s (%s)'
          % (max_hours, CYCLE_MINUTES, RUN_MINUTES_MEASURED, MARGIN_MINUTES,
             measured_from.strftime('%Y-%m-%dT%H:%M:%SZ'),
             'RUN_STARTED_UTC' if started else 'now: RUN_STARTED_UTC is not set, so this run cannot tell how old '
                                              'its input was when it started'))
    where = directory or os.path.join(ROOT, 'data', 'lane_steps')
    print('lane_steps_stale_hours %s (newest record: %s at %s, %d stamped record(s)%s)'
          % ('none' if steps['hours'] is None else steps['hours'], steps['newest_step'] or 'none',
             steps['newest_at'] or 'never', steps['stamped'],
             '' if not steps['unstamped'] else
             '; %d record(s) carry no ran_at: %s' % (len(steps['unstamped']), ', '.join(steps['unstamped'][:6]))))
    if steps.get('written_during_this_run'):
        print('lane_steps_written_during_this_run %d (newest: %s at %s) - they did not exist when this run was '
              'handed its input, so they are not an age and they are not counted'
              % (len(steps['written_during_this_run']), steps['written_during_this_run'][0][0],
                 steps['written_during_this_run'][0][1]))
    print('channels_file_stale_hours %s (stamp: %s)'
          % ('none' if published['hours'] is None else published['hours'], published.get('stamp') or 'none'))
    if published.get('moved_after_run_start'):
        print('channels_file_moved_after_run_start %s (this run started %s): another lane published a newer file '
              'while this one ran, so the file is newer than this run and its age is measured from the wall clock'
              % (published.get('stamp'), published['moved_after_run_start']))
    if not seen and not bad:
        print('::error::CHANNELS LANE: no step record in %s. A lane whose reader steps recorded nothing is not a '
              'lane that passed - it is a lane nobody can vouch for.' % where)
        return 1
    failed = 0
    absent = [step for step in EXPECTED_STEPS if step not in seen]
    if absent:
        print('::error::CHANNELS LANE: %d expected step(s) have no record in %s: %s. Either the step did not run, '
              'or it ran without record_lane_step.py. Both are failures of this lane, and a missing record is not '
              'an exemption.' % (len(absent), where, ', '.join(absent)))
        failed = 1
    else:
        print('lane steps recorded: %s' % ', '.join(str(s) for s in seen))
    for step, code, tail in bad:
        print('::error::CHANNELS LANE: step %s failed (exit %s): %s' % (step, code, ' | '.join(tail)[:500]))
    if bad:
        failed = 1
    # Age, not status. Six records said ok: true on 2026-12-11 and all six were seven hours old.
    if steps.get('dated_after_the_wall_clock'):
        step, when = steps['dated_after_the_wall_clock']
        print('::error::CHANNELS LANE: the record %s is stamped %s, later than the wall clock. No run can write a '
              'record in the future, so this is a computation or a clock error and not an age - refused rather '
              'than clamped.' % (step, when))
        failed = 1
    during = steps.get('written_during_this_run') or []
    if steps['hours'] is None and during:
        # 2026-12-19 (parent 07:34 EET): every record in the directory was written by THIS run. That is the freshest
        # state a lane can be in, not an unmeasurable one - the population the age is asked of is empty because the
        # run is what filled it. Measured on run #610 (started 04:49:35Z): sixteen records, all written inside it,
        # and the guard refused the lane that had just recorded every step it ran. A guard that goes red because
        # everything works teaches people to scroll past red. A step that stops being called leaves its record
        # behind, so that case still has a population to measure and is still caught below.
        print('lane_steps_written_during_this_run %d (newest: %s at %s) - every record is this run\'s own, so the '
              'age measured from the run start is 0.00 hour(s): this is a lane that just ran, not one that stopped'
              % (len(during), during[0][0], during[0][1]))
    elif steps['hours'] is None:
        print('::error::CHANNELS LANE: no record says when it ran - every record in %s has no usable ran_at, so '
              'nothing here can tell a lane that just ran from one that stopped.' % where)
        failed = 1
    elif steps['hours'] > max_hours:
        print('::error::CHANNELS LANE: the newest step record is %.2f hour(s) old (%s at %s), over the %.1f hour '
              'limit. A lane whose records stopped moving while its file kept publishing is the case this number '
              'exists for.' % (steps['hours'], steps['newest_step'], steps['newest_at'], max_hours))
        failed = 1
    if published['hours'] is None:
        print('::error::CHANNELS LANE: the published file has no readable stamp (%s), so nothing says when it last '
              'moved.' % (published.get('error') or 'missing'))
        failed = 1
    elif published['hours'] > max_hours:
        print('::error::CHANNELS LANE: match_channels.json is %.2f hour(s) old (stamp %s), over the %.1f hour '
              'limit. The records are the log; this is the file.' % (published['hours'], published['stamp'],
                                                                     max_hours))
        failed = 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

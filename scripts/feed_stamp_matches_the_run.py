#!/usr/bin/env python3
"""A build stamp must not outlive the run that wrote it when that run failed.

Owner 2026-12-16 (parent): run #500 finished `failure` at 03:49:20Z and `pipeline/channels_freq_feed.json` still
carried `feed_built_utc 03:48:56Z` - a stamp written by a run that did not finish. The feed is built early in the
lane, committed by the push step, and the steps that verify the push run after it, so a failure after the write
publishes a build that the lane itself says did not succeed. A freshness guard reading that stamp calls a failed
build a fresh one, which is the defect this whole night has been about: a field that says something happened when
what happened was a failure.

The rule this enforces, as the last step of the run (`if: always()`):
  * the run succeeded -> the stamp may be as new as the run; nothing to say;
  * the run did not succeed -> the stamp must be OLDER than the run's own start. If it moved inside this run, the
    file it was written into is a build this lane did not finish, and the lane is red with that reason written down.

Exit 1 refuses the run. The message names the stamp, the run start and the status, so the run page says which of the
three it was without opening a log.
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FILE = os.path.join(ROOT, 'pipeline', 'channels_freq_feed.json')
STAMP_KEYS = ('feed_built_utc',)


def _when(value):
    text = str(value or '').strip().split('#')[0].replace('Z', '+00:00')
    if not text:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def pin_stamp(path, doc):
    """Record the stamp the feed carried when this run started, so a stamp that moves under the run is visible."""
    stamp = None
    for key in STAMP_KEYS:
        stamp = doc.get(key)
        if stamp:
            break
    try:
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'pinned_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                       'feed_built_utc': stamp}, fh, ensure_ascii=False, indent=1)
    except OSError as exc:
        print('WARN CHANNELS LANE: the start-of-run pin could not be written (%s)' % exc)
        return None
    return stamp


def read_pin(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return (json.load(fh) or {}).get('feed_built_utc')
    except (OSError, ValueError):
        return None


def steps_written_in_this_run(directory, started):
    """{name: {ran_at, ok}} for the lane's own step records written inside this run's window."""
    out = {}
    if not directory or not os.path.isdir(directory) or started is None:
        return out
    for name in sorted(os.listdir(directory)):
        if not name.endswith('.json'):
            continue
        try:
            with open(os.path.join(directory, name), encoding='utf-8') as fh:
                doc = json.load(fh) or {}
        except (OSError, ValueError):
            continue
        when = _when(doc.get('ran_at') or doc.get('last_run_at'))
        if when is not None and when >= started:
            out[name] = {'ran_at': doc.get('ran_at') or doc.get('last_run_at'), 'ok': doc.get('ok')}
    return out


def verdict(doc, run_started, status, pin=None, lane_steps=None):
    """(ok, message). `ok` False means this file carries a build from a run that did not finish."""
    stamp = None
    for key in STAMP_KEYS:
        stamp = doc.get(key)
        if stamp:
            break
    when = _when(stamp)
    if when is None:
        return False, 'the feed carries no readable feed_built_utc (%r), so nothing here says when it was built' % (
            stamp,)
    started = _when(run_started)
    if started is None:
        return False, 'this run did not say when it started (run-started %r), so the stamp cannot be judged' % (
            run_started,)
    moved = when >= started
    if status == 'success':
        return True, 'run success; feed_built_utc %s' % stamp
    if moved:
        # Parent 2026-12-18 03:38 Cairo: another lane writes pipeline/channels_freq_feed.json too, so a stamp that
        # moved during this run is not by itself this lane's build. The pin is the value the feed carried when this
        # run started; the step records say whether this lane built inside the window. Only the combination - the
        # stamp moved AND this lane's own step recorded a run in the window - is the defect this guard exists for.
        pinned = _when(pin)
        ours = {k: v for k, v in (lane_steps or {}).items() if v.get('ok') is not False}
        if pinned is None:
            # no pin: the run did not record what the feed carried when it started, so nothing here can tell this
            # lane's build from another writer's. The strict rule stands, which is the behaviour this guard shipped
            # with - the relaxation below is only for a run that pinned its starting stamp.
            return False, ('the run finished %s and feed_built_utc moved inside it (%s, run started %s): the '
                           'published feed is a build this lane did not finish'
                           % (status, stamp, run_started))
        if pinned == when:
            return True, ('run %s; the feed carries the same stamp it carried when this run started (%s), so this '
                          'run published nothing of it' % (status, stamp))
        if not ours:
            return True, ('run %s and feed_built_utc moved inside it (%s, run started %s), but no step of this lane '
                          'recorded a run in the window: the feed was rebuilt by another writer and this lane did '
                          'not publish it' % (status, stamp, run_started))
        return False, ('the run finished %s and feed_built_utc moved inside it (%s, run started %s): the published '
                       'feed is a build this lane did not finish (steps written in the window: %s)'
                       % (status, stamp, run_started, ', '.join(sorted(ours)) or 'none'))
    # 2026-12-18 (this lane): the pin rewrite dropped the branch for a run that failed and left the stamp alone, so
    # verdict() fell off the end and returned None - the caller unpacks (ok, msg) and died on it. A failed run that
    # published nothing is not a defect: the feed is still the build it already was.
    return True, ('run %s and feed_built_utc %s was written before this run started (%s), so this run published no '
                  'feed of its own' % (status, stamp, run_started))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--run-started', default=os.environ.get('RUN_STARTED_UTC') or '')
    ap.add_argument('--status', default=os.environ.get('JOB_STATUS') or '')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--pin', action='store_true',
                    help='write the feed stamp this run started with, then exit (the first step of the run)')
    ap.add_argument('--pin-file', default=os.path.join('/tmp', 'feed_stamp_pin.json'))
    ap.add_argument('--lane-steps', default=os.path.join(ROOT, 'data', 'lane_steps'))
    a = ap.parse_args(argv)
    try:
        with open(a.file, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        # 2026-12-17 (parent): unreadable is unmeasured, and unmeasured is not a block.
        # 2026-12-18 (parent 08:54 Cairo): «مدخل مش مقروء = 3 + ::error::، مش WARN و0» - a step that passes because it
        # could not read the file it exists to judge says the feed is fine without looking at it.
        print('::error::CHANNELS LANE: the feed cannot be read (%s), so its stamp is not judged this run' % exc)
        return 3
    if a.pin:
        pinned = pin_stamp(a.pin_file, doc)
        print('feed stamp pinned at the start of the run: feed_built_utc %s -> %s' % (pinned, a.pin_file))
        return 0
    started = _when(a.run_started)
    ok, message = verdict(doc, a.run_started, a.status, pin=read_pin(a.pin_file),
                          lane_steps=steps_written_in_this_run(a.lane_steps, started))
    if a.json:
        print(json.dumps({'ok': ok, 'status': a.status, 'run_started': a.run_started, 'message': message}))
    if not ok:
        print('::error::CHANNELS LANE: %s' % message)
        return 1
    print('feed stamp and run agree: %s' % message)
    return 0


if __name__ == '__main__':
    sys.exit(main())

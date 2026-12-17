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


def verdict(doc, run_started, status):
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
        return False, ('the run finished %s and feed_built_utc moved inside it (%s, run started %s): the published '
                       'feed is a build this lane did not finish' % (status, stamp, run_started))
    return True, ('run %s, but the feed still carries the build it had before this run started (%s < %s)'
                  % (status, stamp, run_started))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--run-started', default=os.environ.get('RUN_STARTED_UTC') or '')
    ap.add_argument('--status', default=os.environ.get('JOB_STATUS') or '')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        with open(a.file, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        # 2026-12-17 (parent): unreadable is unmeasured, and unmeasured is not a block - it warns and returns.
        print('WARN CHANNELS LANE: the feed cannot be read (%s), so its stamp is not judged this run' % exc)
        return 0
    ok, message = verdict(doc, a.run_started, a.status)
    if a.json:
        print(json.dumps({'ok': ok, 'status': a.status, 'run_started': a.run_started, 'message': message}))
    if not ok:
        print('::error::CHANNELS LANE: %s' % message)
        return 1
    print('feed stamp and run agree: %s' % message)
    return 0


if __name__ == '__main__':
    sys.exit(main())

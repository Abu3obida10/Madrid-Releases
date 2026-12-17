#!/usr/bin/env python3
"""Write down how one reader step of the channels lane ended: data/lane_steps/<step>.json.

Owner 2026-12-09 (parent 11:54): four readers inside a lane that publishes ended in `echo "::warning::"`, and 3.2 hours
passed without anyone knowing the day layer had not been read. Each step keeps its own exit code and log tail here; a
last step (scripts/check_lane_steps.py) fails the run when any recorded code is not 0. Always exits 0: it records a
failure, it is not one.
"""
import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, 'data', 'lane_steps')


def _tail(path, lines=8):
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            got = [ln.rstrip() for ln in fh if ln.strip()]
    except OSError:
        return []
    return [ln[:400] for ln in got[-lines:]]


def _run_identity():
    """(run id, attempt) as GitHub hands them to every job. Empty strings when this is not a run."""
    return ((os.environ.get('GITHUB_RUN_ID') or '').strip(),
            (os.environ.get('GITHUB_RUN_ATTEMPT') or '').strip())


def record(step, code, log, now=None, out_dir=None, extra=None):
    if not re.match(r'^[a-z0-9_]+$', step):
        raise ValueError('step name must be [a-z0-9_]+: %r' % step)
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    doc = {'schema': 'lane-step-last-run/1', 'step': step, 'ran_at': now, 'last_run_at': now,
           'exit_code': code, 'ok': code == 0, 'log_tail': _tail(log)}
    # 2026-12-13 (parent 21:10Z): a lane that decides not to build has to say what it decided and on what numbers.
    # The log tail says what the step printed; `extra` is for the numbers a reader will want to compare across runs
    # without parsing prose - the window it judged, the count it found, the run it was.
    # 2026-12-17 (parent 12:00 Cairo): the withhold rule asks a record to prove it belongs to THIS run, and it could
    # not - `data/lane_steps/channel_merge.json` carried ok:true and no run id, so `withhold_a_file_a_failed_step_built`
    # reported `None / None` and withheld match_channels.json every cycle, for ever. A field that names the run is
    # written from the run, never typed: GitHub hands every job GITHUB_RUN_ID and GITHUB_RUN_ATTEMPT.
    doc_extra = dict(extra or {})
    run_id, attempt = _run_identity()
    if run_id:
        doc_extra.setdefault('run_id', run_id)
        if attempt:
            doc_extra.setdefault('attempt', attempt)
    if doc_extra:
        doc['extra'] = doc_extra
    path = os.path.join(out_dir, step + '.json')
    # Owner 2026-12-13 (parent 03:43Z, the channels lane failing on "unreadable" step records): two runs of the lane
    # overlapped - one at 01:38Z, one at 01:40Z - and each wrote the same step file. A reader that opened it between
    # the truncate and the last byte got `Expecting property name enclosed in double quotes: line 4 column 1`, so a
    # record of a step that ran fine read as a step that never ran, and the lane failed on its own bookkeeping.
    # The write is now a whole file swapped into place, so a concurrent reader sees the old record or the new one and
    # never half of either.
    tmp = path + '.tmp%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, path)
    return doc


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', required=True)
    ap.add_argument('--exit-code', type=int, required=True)
    ap.add_argument('--log', required=True)
    ap.add_argument('--now', default=None)
    ap.add_argument('--extra', default=None, help='JSON object of numbers this step decided on')
    a = ap.parse_args(argv)
    extra = None
    if a.extra:
        try:
            extra = json.loads(a.extra)
        except ValueError as e:
            print('record_lane_step: --extra is not JSON (%s); recording without it' % e)
    doc = record(a.step, a.exit_code, a.log, a.now, extra=extra)
    print('lane_step %s: exit_code %d' % (doc['step'], doc['exit_code']))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

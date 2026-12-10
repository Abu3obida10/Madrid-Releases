#!/usr/bin/env python3
"""The merge log names the match_channels.json it measured, and says when the served file has moved past it.

Parent 2026-12-11: channel_merge_log.json carried `run_at 2026-12-10T21:26:51Z` while the served match_channels.json
carried `updated_at 2026-12-10T23:00:44Z`, and the log's platform counts (329 / 314 / 15) happened to match the
served file exactly. They matched by luck. match_channels.json has nineteen writers and only one of them runs the
merge, so a log with no identity reads as current no matter which version of the file sits beside it, and the next
time the counts drift nobody can tell.

So the log carries the identity of the file it measured:
  describes_updated_at   the file's `updated_at` when the merge read it
  describes_sha256       sha256 of that file's bytes
  describes_matches      how many rows it held, so a row count can be checked against the same version

a writer that moves the file past that version records the move in the same step it writes:
  file_moved             {by, at, served_updated_at, served_sha256}

and every run that could have measured it says what it did, so a log with no identity can be read:
  describes_at           when the merge stamped that identity
  last_attempt           {at, outcome: wrote|refused, reason?}

`verdict()` answers in one line, in five states:
  current     the log measured the bytes that are served
  stale       the served file has moved past the measured version
  unfinished  a run recorded an attempt and never recorded an identity: it ran and did not finish
  unstated    nothing has ever recorded which file this log measured (a log written before these fields existed)
  missing     there is no served file to describe

`note_move()` is called from feed_stamp.save_feed(), the one function every writer of match_channels.json goes
through, so the record is written in the step that moves the file. `--report` prints the line and always exits 0 (a
lane that publishes channels must not be stopped by a stale log); `--check` exits 1 unless the state is current, for
a human or a CI question. Neither of them publishes anything.

Usage: merge_log_identity.py [--report] [--check] [--json] [--log PATH] [--channels PATH]
"""
import hashlib
import io
import json
import os
import sys
import time

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNELS = 'match_channels.json'
LOG = 'channel_merge_log.json'


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _load(path):
    try:
        with io.open(path, encoding='utf-8') as f:
            return json.load(f)
    except (IOError, OSError, ValueError):
        return None


def _save(path, doc):
    with io.open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


def identity(path):
    """What names this version of the served file: its marker, the bytes, and the rows they hold."""
    with io.open(path, 'rb') as f:
        raw = f.read()
    try:
        doc = json.loads(raw.decode('utf-8'))
    except ValueError:
        doc = {}
    return {'updated_at': doc.get('updated_at'),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'matches': len(doc.get('matches') or [])}


def stamp(log, path, at=None):
    """Write the identity of `path` into the log. Called by the merge in the step that writes the file."""
    idn = identity(path)
    log['describes_updated_at'] = idn['updated_at']
    log['describes_sha256'] = idn['sha256']
    log['describes_matches'] = idn['matches']
    log['describes_at'] = at or now()
    log['last_attempt'] = {'at': log['describes_at'], 'outcome': 'wrote'}
    # the log now describes the served file, so any earlier move is history and stops being a warning
    log.pop('file_moved', None)
    return log


def note_attempt(log_path, outcome, reason=None, at=None):
    """Record that a run happened and what it did. Never creates a log that is not there.

    Without this, a run that refused and a merge that never ran look the same from the log: no identity, no line.
    A refusal is a real event with a reason, and it is written in the step that refuses.
    """
    log = _load(log_path)
    if not isinstance(log, dict):
        return None
    attempt = {'at': at or now(), 'outcome': outcome}
    if reason:
        attempt['reason'] = reason
    log['last_attempt'] = attempt
    _save(log_path, log)
    return log


def note_move(log_path, channels_path, by=None, at=None):
    """Record that the served file moved past the version the log measured. Never creates a log that is not there.

    Returns the log it wrote, or None when there was nothing to write to. A writer that fails here has not changed
    what it published - it has only failed to say so - which is why the caller prints the failure instead of
    refusing the write.
    """
    log = _load(log_path)
    if not isinstance(log, dict):
        return None
    idn = identity(channels_path)
    if log.get('describes_sha256') == idn['sha256']:
        if log.pop('file_moved', None) is not None:
            _save(log_path, log)
        return log
    moved = {'by': by, 'at': at or now(),
             'served_updated_at': idn['updated_at'], 'served_sha256': idn['sha256']}
    if log.get('file_moved') == moved:
        return log
    log['file_moved'] = moved
    _save(log_path, log)
    return log


def verdict(log, channels_path):
    """(state, one line). state is current, stale, unfinished, unstated or missing."""
    if not os.path.exists(channels_path):
        return 'missing', '%s is not there, so no log can describe it' % os.path.basename(channels_path)
    idn = identity(channels_path)
    short = str(idn['sha256'])[:12]
    log = log or {}
    attempt = log.get('last_attempt') or {}
    unfinished = attempt.get('outcome') not in (None, 'wrote')
    if not log.get('describes_sha256'):
        if attempt:
            return 'unfinished', ('channel_merge_log.json has never recorded which match_channels.json it measured: '
                                  'the run at %s %s%s; the served file is updated_at %s, sha %s'
                                  % (attempt.get('at') or 'an unstated time',
                                     attempt.get('outcome') or 'ran',
                                     (': %s' % attempt['reason']) if attempt.get('reason') else '',
                                     idn['updated_at'], short))
        return 'unstated', ('channel_merge_log.json does not say which match_channels.json it measured (run_at %s); '
                            'the served file is updated_at %s, sha %s'
                            % (log.get('run_at') or 'unknown', idn['updated_at'], short))
    if log['describes_sha256'] == idn['sha256']:
        line = ('channel_merge_log.json describes the served file: updated_at %s, sha %s, %s row(s)'
                % (idn['updated_at'], short, idn['matches']))
        if unfinished:
            line += (' - but the run at %s did not finish (%s%s), so nothing has re-measured it since'
                     % (attempt.get('at') or 'an unstated time', attempt.get('outcome') or 'ran',
                        (': %s' % attempt['reason']) if attempt.get('reason') else ''))
        return 'current', line
    moved = log.get('file_moved') or {}
    if moved.get('served_sha256') == idn['sha256']:
        who = 'moved by %s at %s' % (moved.get('by') or 'a writer that did not say',
                                     moved.get('at') or 'an unstated time')
    elif moved:
        # a recorded move that names a version which is not the served one: the file moved again after that record,
        # or a lane dropped the write before its commit and the record was never withdrawn. Either way the served
        # bytes were written by a step that recorded nothing, and naming the earlier writer would be a guess.
        who = ('moved past the version the log recorded (%s, %s), so the served file was written by a step that '
               'recorded nothing' % (str(moved.get('served_sha256'))[:12], moved.get('by') or 'an unnamed writer'))
    else:
        who = 'moved by a writer that did not say'
    return 'stale', ('channel_merge_log.json measured updated_at %s (sha %s); the served file is updated_at %s '
                     '(sha %s), %s'
                     % (log.get('describes_updated_at'), str(log.get('describes_sha256'))[:12], idn['updated_at'],
                        short, who))


def main(argv):
    # --report is the lane's shape: print the line, never fail a publish. --check is the question a human or a CI
    # job asks, and it answers with an exit code.
    check = '--check' in argv
    as_json = '--json' in argv
    log_path = os.path.join(ROOT, LOG)
    channels = os.path.join(ROOT, CHANNELS)
    for flag, name in (('--log', 'log_path'), ('--channels', 'channels')):
        if flag in argv:
            value = argv[argv.index(flag) + 1]
            if name == 'log_path':
                log_path = value
            else:
                channels = value
    state, line = verdict(_load(log_path), channels)
    if as_json:
        print(json.dumps({'state': state, 'line': line, 'log': log_path, 'channels': channels}, ensure_ascii=False))
    else:
        print(line)
    return 0 if (not check or state == 'current') else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))

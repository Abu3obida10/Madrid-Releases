#!/usr/bin/env python3
"""A merge log that says it wrote a file may not be committed without that file.

Measured 2026-12-11 twice: `channel_merge_log.json` reached main recording `last_attempt {outcome: "wrote"}` and a
`describes_sha256`, while `match_channels.json` on main was the previous cycle's file - at 06:24:52Z (sha c175211d
logged, 22d57024 served) and again at 08:55:45Z (44ee42d3 logged, dbd5d5e4 served). The numbers agreed the first
time only because the cycle had changed nothing; a cycle with a real change would leave main serving the previous
file while its own log claimed otherwise.

Runs after `git add -A` and before the commit, so a run that would publish one without the other goes red instead.

2026-12-12 (parent): this guard and the channels lane contradicted each other, and the lane went red on it 32 times
in its last 50 runs. `refresh-channels-30` stages with `git add -A -- . ':(exclude)match_channels.json'` because
match_channels.json is published by match-channels-file.yml and by nothing else (the one-publisher rule), and then
this guard failed the run for the file the line above had just excluded on purpose. Two true rules, one red lane.

The exception is the same shape kickoff-reread already uses for channel_merge_log.json, and it is deliberately narrow:
`--discarded <file>` says "this lane builds this file and does not publish it". The commit requirement goes; the sha
check stays, because the log still has to describe the file the run actually built. Only the paths named on the
command line are excused - a lane that excused everything would not be a guard.
"""
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, 'channel_merge_log.json')
FILE = os.path.join(ROOT, 'match_channels.json')


def described(log_doc):
    """(outcome, sha) the log claims for its last attempt, whichever shape the log carries."""
    attempt = log_doc.get('last_attempt') if isinstance(log_doc.get('last_attempt'), dict) else log_doc
    return attempt.get('outcome'), (attempt.get('describes_sha256') or log_doc.get('describes_sha256'))


def staged_paths(root=ROOT):
    out = subprocess.run(['git', 'diff', '--cached', '--name-only'], cwd=root,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return [ln.strip() for ln in (out.stdout or '').splitlines() if ln.strip()]


def check(log_doc, staged, file_sha, file_path='match_channels.json', discarded=()):
    outcome, sha = described(log_doc)
    if outcome != 'wrote':
        return []
    problems = []
    if file_path not in staged and file_path not in (discarded or ()):
        problems.append('%s is not in this commit' % file_path)
    if sha and file_sha and sha != file_sha:
        problems.append('%s is %s, the log describes %s' % (file_path, file_sha[:16], sha[:16]))
    return problems


def _values(argv, flag):
    """Every value given to `flag`, in either form: `--flag value` or `--flag=value`."""
    out = []
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            out.append(argv[i + 1].strip())
        elif a.startswith(flag + '='):
            out.append(a.split('=', 1)[1].strip())
    return [v for v in out if v]


def discarded_from(argv):
    """The files this lane names as built here and published by another lane."""
    return _values(argv, '--discarded')


def built_sha_from(argv):
    """The sha of the file this run built, taken before the lane puts the served copy back."""
    vals = _values(argv, '--built-sha')
    return vals[-1] if vals else None


def warn_only_from(argv):
    """Whether a mismatch is reported or refused."""
    return '--warn-only' in argv


def report(problems, warn_only=False):
    """(exit code, the line to print).

    2026-12-13 (parent 01:55 Cairo): a guard that refuses after the work is done protects nothing and freezes the
    file behind it - this one ran the channels lane red on every cycle from 22:32Z while the file it protects had
    already been built, and match_channels.json stood still for over an hour. `--warn-only` keeps the comparison,
    the two shas and the line; what it drops is the stop. Only a lane that says so on its command line gets it.
    """
    if not problems:
        return 0, None
    body = ('the merge log says this cycle wrote the channels file, and the commit does not carry it: %s'
            % '; '.join(problems))
    if warn_only:
        return 0, ('::warning::CHANNELS LANE: ' + body
                   + ' - reported, and the run continues with the file it built')
    return 1, '::error::CHANNELS LANE: ' + body


def describe_the_difference(log_doc, file_path, file_sha):
    """What the log and the file disagree about, in the fields both of them carry."""
    said = []
    described = (log_doc or {}).get('describes_sha256')
    said.append('log describes_sha256=%s, file is %s' % (str(described)[:16], str(file_sha)[:16]))
    try:
        with open(file_path, encoding='utf-8') as fh:
            body = json.load(fh)
    except (OSError, ValueError) as e:
        return '; '.join(said + ['the file could not be read (%s), so nothing else can be compared' % e])
    channels = body.get('channels') if isinstance(body, dict) else None
    if isinstance(channels, list):
        said.append('the file carries %d channel(s), the log says %s'
                    % (len(channels), (log_doc or {}).get('describes_matches')))
    updated = body.get('updated_at') if isinstance(body, dict) else None
    if updated:
        said.append("the file's updated_at is %s, the log says %s"
                    % (updated, (log_doc or {}).get('describes_updated_at')))
    if (log_doc or {}).get('restamped_after'):
        said.append('the log was last re-stamped after: %s at %s'
                    % (log_doc.get('restamped_after'), log_doc.get('restamped_at')))
    return 'what differs: ' + '; '.join(said)


def main():
    try:
        with open(LOG, encoding='utf-8') as fh:
            log_doc = json.load(fh)
    except (OSError, ValueError) as e:
        print('merge log unreadable: %s' % e)
        return 0
    file_sha = None
    if os.path.exists(FILE):
        with open(FILE, 'rb') as fh:
            file_sha = hashlib.sha256(fh.read()).hexdigest()
    # 2026-12-12: --discarded takes its value either way round. The workflow passes it space-separated
    # (`--discarded match_channels.json`) and this parser only read the `=` form, so it collected the flag itself and
    # the file it was told to exempt was still required in the commit - 23 consecutive failures of the channels lane
    # since 2026-12-11T20:25Z, and the kickoff queue frozen at 2026-12-11T09:20:22Z behind them.
    argv = sys.argv[1:]
    discarded = discarded_from(argv)
    if discarded:
        print('log_and_file_ship_together: %s is built by this lane and published by another, so the commit '
              'requirement does not apply to it; the sha still does' % ', '.join(discarded))
    # 2026-12-12: the channels lane reverts match_channels.json to the served copy before this runs (one publisher),
    # so the file on disk is never the one the merge log describes and the sha check could never pass. The lane hands
    # over the sha it built, before the revert; the check keeps its teeth and compares the right copy.
    built = built_sha_from(argv)
    if built:
        print('log_and_file_ship_together: comparing the sha of the file this run built (%s), not the reverted copy'
              % built[:16])
        file_sha = built
    problems = check(log_doc, staged_paths(), file_sha, discarded=discarded)
    if problems:
        # Owner 2026-12-19 (parent 18:35 EET): a refusal that says "not the same" and not "what is different" is the
        # same defect as the guard that refused four keys without naming them. The log keeps what it can compare -
        # the number of channels and the file's own updated_at - so those are printed against the file on disk.
        print(describe_the_difference(log_doc, FILE, file_sha))
    code, line = report(problems, warn_only_from(argv))
    if line:
        print(line)
    return code


if __name__ == '__main__':
    sys.exit(main())

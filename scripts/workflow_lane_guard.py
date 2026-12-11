#!/usr/bin/env python3
"""A lane that exists and has never run is not a quiet lane, and nothing here was watching for one.

2026-12-11 (owner): `live_news.json`, the ticker on the owner's home screen, had not been written since
2026-12-06T15:47:41Z. The workflow that writes it had existed the whole time, with a build step and a push step,
and its run history was empty: `total_count: 0`. Its `schedule:` block was commented out, so it had no trigger left
that could fire. Every guard in this repo judged the files a lane produces. Not one of them asked whether the lane
had ever run, and a file that is never rewritten never looks broken.

The workflow file cannot answer this about itself - a commented cron and a live one are one character apart in the
same text - so the guard reads the Actions run history, which is the only record of what actually fired.

What fails:
  * a lane with a live cron that has never run, or has not run in 24 hours;
  * a lane whose cron is commented out and that has never run once - that is not a pause, it is a lane switched on
    and off before anyone saw it work, which is exactly what `refresh-live-news` was;
  * a lane that declares an automatic trigger (push, pull_request, workflow_run) and has never run once.

What is reported and not judged: a lane paused after it has worked, and a dispatch-only lane that has never been
dispatched. A pause is the owner's decision, and this guard does not overrule it. It does print every one of them
with its newest run, so a paused lane appears in the report instead of going quiet, which is the whole failure mode
this file exists for.

A lane that is off on purpose declares it in its own file, on one line:

    # manual-only: superseded by refresh-channels-30.yml

The reason is required. A marker with nothing after the colon is the defect this guard is about wearing the fix's
clothes - a lane that is off with a note that explains nothing - so it fails. A declared lane moves out of the
"nothing has run these" list and into a list of its own: a lane switched off and known to be off is a decision, and
a lane switched off with nobody saying so is the failure. Owner 2026-12-11: "الفرق بين الاتنين هو الفرق اللي إحنا
فيه من الصبح: لينة مطفية ومحدش عارف ≠ لينة مطفية ومكتوب إنها مطفية عن قصد." 

A push-triggered lane is not on a clock: it runs when code changes, so "no run in 24 hours" says nothing about it
and is not a failure. Only a cron is a promise about time.

usage: workflow_lane_guard.py [--repo OWNER/NAME] [--dir .github/workflows] [--now ISO8601] [--token-env NAME]
Exit 0 when no lane is silent, 1 when one is, 2 when the run history could not be read at all.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

# every fetch goes through the quoting helper: the workflow file name goes into a path, and a name that is not ascii
# would make Request() raise UnicodeEncodeError before any connection is made - a failure that reads like the API
# refusing to answer. tests/test_urls_are_percent_encoded.py holds that rule for every script that fetches.
from net_url import quote_url

API = 'https://api.github.com'
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW_DIR = os.path.join('.github', 'workflows')
REPO = 'Abu3obida10/Madrid-Releases'
# 24 hours, not 6: the slowest lane here is daily (publish-integrity at 03:20Z, refresh-club-profile at 03:20Z), and
# a limit shorter than a day would call a daily lane dead every evening. A cron that has missed a whole day is dead
# whatever its period.
STALE_HOURS = 24
# triggers that fire without a human pressing a button. A lane with one of these and no run in its history claimed it
# would run by itself and never did.
AUTO_TRIGGERS = ('push', 'pull_request', 'pull_request_target', 'workflow_run', 'schedule')

CRON_LIVE = re.compile(r"^\s*-\s*cron\s*:\s*['\"]?([^'\"\n]+)")
CRON_COMMENTED = re.compile(r"\bcron\s*:\s*['\"]?([^'\"\n]+)")
# A cron value is five or six fields of digits, stars, ranges and steps. This is not decoration: the first version of
# this guard matched the word "cron:" anywhere in a comment, so a sentence explaining why a lane stopped ("a sandbox
# cron: the stats lane died...") was read as a commented-out schedule and the lane was reported as paused for a
# reason it never had.
CRON_FIELD = re.compile(r'^[\d*/,\-]+$')
# the declaration line, anchored: a sentence that mentions "manual-only" while describing another workflow is not a
# declaration, and refresh-favorites.yml has one ("since 2026-12-06: it is manual-only, and its own header says...").
MANUAL_ONLY = re.compile(r'^\s*#\s*manual-only\s*:\s*(.*)$')


def parse_iso(value):
    text = str(value or '').strip()
    if not text:
        return None
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        stamp = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=dt.timezone.utc)


def looks_like_cron(value):
    parts = str(value or '').split()
    return 5 <= len(parts) <= 6 and all(CRON_FIELD.match(p) for p in parts)


def parse_workflow(text):
    """What the workflow file says about when it runs: live crons, commented-out crons, and its triggers."""
    live, paused, triggers = [], [], []
    manual_only, manual_only_blank = None, False
    in_on = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        inline = re.match(r'^on\s*:\s*\[(.*)\]\s*$', line)
        if inline:
            triggers = [t.strip().strip('\'"') for t in inline.group(1).split(',') if t.strip()]
            in_on = False
            continue
        if re.match(r'^on\s*:\s*$', line):
            in_on = True
            continue
        if in_on:
            if not line.startswith(' '):
                in_on = False
            else:
                named = re.match(r'^  ([A-Za-z_]+)\s*:', line)
                if named:
                    triggers.append(named.group(1))
        if stripped.startswith('#'):
            declared = MANUAL_ONLY.match(line)
            if declared:
                reason = declared.group(1).strip()
                if reason:
                    manual_only = reason
                else:
                    manual_only_blank = True
                continue
            # a commented cron is a trigger that was withdrawn. It is counted separately, never as live.
            found = CRON_COMMENTED.search(stripped)
            if found and looks_like_cron(found.group(1)):
                paused.append(found.group(1).strip())
            continue
        found = CRON_LIVE.match(line)
        if found and looks_like_cron(found.group(1)):
            live.append(found.group(1).strip())
    return {'live_crons': live, 'paused_crons': paused, 'triggers': triggers,
            'manual_only': manual_only, 'manual_only_blank': manual_only_blank}


def classify(parsed, total_count, newest_created, now):
    """(state, problems). States without problems are lanes this guard reports and does not judge.

    `silent` and `stale` are the two that fail, and both are about a cron: a lane that promises to fire on a clock
    and does not. A lane with no trigger of its own is not judged by this guard at all - the lanes in this repo that
    have none are dispatched by another workflow (cycle-stamp), so "it has no cron" says nothing about whether it
    runs. What it did is still printed: `called` ran inside the day, `idle` did not.
    """
    problems = []
    scheduled = bool(parsed['live_crons'])
    if parsed.get('manual_only_blank'):
        problems.append('declares manual-only with no reason after the colon, so the line explains nothing')
        return 'declared', problems
    if parsed.get('manual_only'):
        if scheduled:
            problems.append('declared manual-only (%s) and still carries a live cron (%s)'
                            % (parsed['manual_only'], parsed['live_crons'][0]))
        return 'declared', problems
    auto = [t for t in parsed['triggers'] if t in AUTO_TRIGGERS]
    age_h = None if newest_created is None else (now - newest_created).total_seconds() / 3600.0
    recent = age_h is not None and age_h <= STALE_HOURS

    if total_count == 0:
        if scheduled:
            problems.append('scheduled (%s) and has never run once' % parsed['live_crons'][0])
            return 'silent', problems
        if parsed['paused_crons']:
            problems.append('its cron is commented out (%s) and it has never run once, so nothing has ever seen it '
                            'work' % parsed['paused_crons'][0])
            return 'silent', problems
        if auto:
            problems.append('declares %s and has never run once' % '/'.join(auto))
            return 'silent', problems
        return 'never', problems
    if scheduled:
        if not recent:
            problems.append('scheduled (%s) and has not run in %.0f hours' % (parsed['live_crons'][0], age_h or 0))
            return 'stale', problems
        return 'running', problems
    if parsed['paused_crons']:
        return ('paused' if recent else 'paused-idle'), problems
    if auto:
        return ('event' if recent else 'event-idle'), problems
    return ('called' if recent else 'idle'), problems


def get(url, token):
    request = urllib.request.Request(quote_url(url), headers={
        'Authorization': 'token %s' % token,
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'madrid-workflow-lane-guard/1',
    })
    with urllib.request.urlopen(request, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


def run_history(repo, filename, token):
    """(total runs ever, newest run's created_at, the recent runs).

    The run history is the only record of what actually fired. The recent runs come back with it because a lane's
    length is the other half of whether it can work: a lane that takes longer than the gap between its own runs
    cancels itself however its concurrency is set, and the run history is the only place that shows both numbers.
    """
    doc = get('%s/repos/%s/actions/workflows/%s/runs?per_page=20' % (API, repo, filename), token)
    # the runs endpoint calls the list `workflow_runs`; `runs` is the key on a single run, not on the list. The first
    # version read `runs`, got nothing, and reported every lane as "newest=never" while its total_count was correct.
    runs = doc.get('workflow_runs') or []
    newest = parse_iso(runs[0].get('created_at')) if runs else None
    return int(doc.get('total_count') or 0), newest, runs


def _median(values):
    vals = sorted(values)
    if not vals:
        return None
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def duration_vs_cadence(runs, min_runs=4):
    """(median minutes a run takes, median minutes between runs), or (None, None).

    Owner 2026-12-11 (parent): a workflow whose duration is longer than its period cancels itself - that is a defect
    in the lane, not a delay in it, and it is invisible in any counter that only asks whether a lane ran recently.
    Measured from the run history, so it holds for a dispatch-only lane whose period lives in the dispatcher rather
    than in a cron line.
    """
    done = [r for r in runs if r.get('status') == 'completed']
    spans, created = [], []
    for r in done:
        a, b = parse_iso(r.get('created_at')), parse_iso(r.get('updated_at'))
        if a and b and b >= a:
            spans.append((b - a).total_seconds() / 60.0)
    for r in runs:
        c = parse_iso(r.get('created_at'))
        if c:
            created.append(c)
    created.sort()
    gaps = [(created[i + 1] - created[i]).total_seconds() / 60.0 for i in range(len(created) - 1)]
    if len(spans) < min_runs or len(gaps) < min_runs - 1:
        return None, None
    return _median(spans), _median(gaps)


def audit(files, history, now):
    """files: {filename: text}; history: {filename: (total_count, newest_created, runs)}. One row per workflow."""
    rows = []
    for filename in sorted(files):
        parsed = parse_workflow(files[filename])
        entry = history.get(filename, (0, None, []))
        total, newest = entry[0], entry[1]
        runs = entry[2] if len(entry) > 2 else []
        state, problems = classify(parsed, total, newest, now)
        took, cadence = duration_vs_cadence(runs)
        if took is not None and cadence is not None and took > cadence:
            problems.append('takes %.0f minutes a run against a %.0f minute cadence, so a run cannot finish before '
                            'the next one is asked for: it cancels itself, whatever its concurrency says'
                            % (took, cadence))
        rows.append({'workflow': filename, 'state': state, 'runs': total, 'newest': newest,
                     'took_min': took, 'cadence_min': cadence,
                     'live_crons': parsed['live_crons'], 'paused_crons': parsed['paused_crons'],
                     'triggers': parsed['triggers'], 'problems': problems,
                     'manual_only': parsed.get('manual_only')})
    order = {'silent': 0, 'stale': 1, 'never': 2, 'idle': 3, 'paused-idle': 4, 'event-idle': 5,
             'declared': 6, 'paused': 7, 'called': 8, 'event': 9, 'running': 10}
    rows.sort(key=lambda r: (order.get(r['state'], 9), r['workflow']))
    return rows


def render(rows, now):
    lines = []
    for row in rows:
        newest = row['newest'].strftime('%Y-%m-%dT%H:%M:%SZ') if row['newest'] else 'never'
        cron = ('live:' + row['live_crons'][0]) if row['live_crons'] else (
            'paused:' + row['paused_crons'][0]) if row['paused_crons'] else 'no-cron'
        lines.append('%-8s %-34s newest=%-20s runs=%-5d %s'
                     % (row['state'], row['workflow'], newest, row['runs'], cron))
        for problem in row['problems']:
            lines.append('         ^ %s' % problem)
    failing = [r for r in rows if r['problems']]
    lines.append('')
    def count(*states):
        return sum(1 for r in rows if r['state'] in states)
    lines.append('%d workflows: %d on a live cron, %d event-triggered, %d called by another lane, %d declared '
                 'manual-only, %d with no run in 24 hours, %d never run, %d failing.'
                 % (len(rows), count('running'), count('event', 'event-idle'), count('called', 'paused'),
                    count('declared'), count('idle', 'paused-idle', 'event-idle'), count('never'),
                    count('silent', 'stale')))
    slow = [r for r in rows if r.get('took_min') and r.get('cadence_min') and r['took_min'] > r['cadence_min']]
    lines.append('%d workflow(s) take longer than the gap between their own runs%s'
                 % (len(slow), (': ' + ', '.join(r['workflow'] for r in slow)) if slow else ''))
    declared = [r for r in rows if r['state'] == 'declared']
    if declared:
        lines.append('')
        lines.append('Off on purpose, and the file says so (reported, never failed):')
        for row in declared:
            lines.append('  %s: %s' % (row['workflow'], row['manual_only']))
    quiet = [r for r in rows if r['state'] in ('idle', 'paused-idle', 'event-idle')]
    if quiet:
        lines.append('')
        lines.append('Nothing has run these in 24 hours (reported, not failed: none of them promises a cron):')
        for row in quiet:
            newest = row['newest'].strftime('%Y-%m-%dT%H:%M:%SZ') if row['newest'] else 'never'
            lines.append('  %s: newest run %s, %d runs ever' % (row['workflow'], newest, row['runs']))
    if failing:
        lines.append('')
        lines.append('Lanes that are not running:')
        for row in failing:
            lines.append('  %s: %s' % (row['workflow'], '; '.join(row['problems'])))
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Fail when a lane that claims to run has never run, or has stopped.')
    parser.add_argument('--repo', default=REPO)
    parser.add_argument('--dir', default=os.path.join(ROOT, WORKFLOW_DIR))
    parser.add_argument('--now', default=None)
    parser.add_argument('--token-env', default='GITHUB_TOKEN')
    args = parser.parse_args(argv)

    now = parse_iso(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    token = os.environ.get(args.token_env) or os.environ.get('GH_TOKEN') or ''
    if not token:
        # the run history is the only source that can answer this, and it needs a credential. Reporting green here
        # would be the defect this file is about, so the guard says it cannot judge and fails.
        print('workflow_lane_guard: no token in $%s (or $GH_TOKEN); the run history cannot be read, so no lane can be '
              'judged.' % args.token_env, file=sys.stderr)
        return 2

    if not os.path.isdir(args.dir):
        print('workflow_lane_guard: no workflow directory at %s' % args.dir, file=sys.stderr)
        return 2
    files = {}
    for name in sorted(os.listdir(args.dir)):
        if not name.endswith(('.yml', '.yaml')):
            continue
        with open(os.path.join(args.dir, name), encoding='utf-8') as fh:
            files[name] = fh.read()

    history = {}
    unreadable = []
    for name in sorted(files):
        try:
            history[name] = run_history(args.repo, name, token)
        except (urllib.error.HTTPError, urllib.error.URLError, ValueError) as exc:
            unreadable.append('%s: %s' % (name, exc))
    if unreadable:
        print('workflow_lane_guard: could not read the run history for %d workflow(s), so they cannot be judged:'
              % len(unreadable), file=sys.stderr)
        for line in unreadable:
            print('  %s' % line, file=sys.stderr)
        return 2

    rows = audit(files, history, now)
    print(render(rows, now))
    return 1 if any(row['problems'] for row in rows) else 0


if __name__ == '__main__':
    sys.exit(main())

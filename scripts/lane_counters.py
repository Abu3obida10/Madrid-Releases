#!/usr/bin/env python3
"""One line per channels run: what the lane built, what the day layer holds, how much of it landed, what this run
stages, and how old the channel layer it is about to publish is.

Owner 2026-12-08 (parent): the layer that produces fixtures went missing twice without any run saying so, and it
was found by an audit a week later. A count printed by the lane itself makes a lost layer visible on the run
page instead of in a later investigation. And a guard that stops the publish without a line saying why is the
same as a dead guard, so the age the guard judges is printed here too, on the same line.

    channels rows n | day layer fixtures m | written k | day layer merged x/m | layer a h of L h | step rc r

n = rows in match_channels.json after this run's build
m = rows in pipeline/ys_day_layer.json, the day listing the channels merge reads
k = files this run staged for its commit (0 means nothing is being published)
x = how many of those m keys are in match_channels.json. x = 0 with m > 0 is a merge that did not happen:
    on 2026-12-08 the layer held 331 fixtures, none of them were in the file, and six runs in a row were green
a = age of channel_ys_layer.json, the layer the guard refuses to publish past L hours (STALE when a > L),
    followed by the lane that refreshes it, so a stale line names who to go to and not only what is wrong
r = the exit code the scripts above returned, when the caller passes it

It exits 0 whatever it finds, unless --require-day-layer-merge is given and the layer's rows are all missing:
that is a failed merge, not a quiet cycle, and the step should not publish past it.
"""
import argparse
import datetime as dt
import json
import subprocess

# The lane that refreshes channel_ys_layer.json. This lane only reads and applies the layer, so a stale line has to
# name the lane that was supposed to keep it fresh.
LAYER_SOURCE = 'ys-backfill.yml'

DAY_LAYER = 'pipeline/ys_day_layer.json'
CHANNELS = 'match_channels.json'


def count(path, key):
    """Length of a list at path[key], or -1 when the file or the key is not there."""
    try:
        with open(path, encoding='utf-8') as fh:
            value = json.load(fh).get(key)
    except Exception:
        return -1
    return len(value) if isinstance(value, list) else -1


SCOPE_DROPPED = 'data/scope_dropped_channels.json'


def _dropped_keys(path=SCOPE_DROPPED):
    """The rows the centre's scope rule deleted on purpose, by match_key.

    2026-12-10: the channels lane appended 225 day-layer fixtures and channel_merge.py deleted every one of
    them as out of scope - a recorded decision ("outside his 34, with the centre's own exception and no second
    rule") that writes each row it removes into data/scope_dropped_channels.json. The counter below only looked
    in match_channels.json, so a row the scope decided against counted as a row a merge lost, and the lane went
    red on the very runs that did their job. A row that says why it is not published is not a silent drop.
    """
    try:
        with open(path, encoding='utf-8') as fh:
            rows = json.load(fh).get('rows') or []
    except Exception:
        return set()
    return {r.get('match_key') for r in rows if isinstance(r, dict) and r.get('match_key')}


def merged(path=CHANNELS, layer=DAY_LAYER):
    """(how many of the day layer's keys are in the channels file or were dropped by the scope rule, how many
    the layer holds)."""
    try:
        with open(layer, encoding='utf-8') as fh:
            rows = json.load(fh).get('rows')
    except Exception:
        return 0, 0
    keys = [r.get('match_key') for r in rows or [] if isinstance(r, dict) and r.get('match_key')]
    if not keys:
        return 0, 0
    try:
        with open(path, encoding='utf-8') as fh:
            have = {m.get('match_key') for m in json.load(fh).get('matches') or []}
    except Exception:
        return 0, len(keys)
    dropped = _dropped_keys()
    return len([k for k in keys if k in have or k in dropped]), len(keys)


def staged():
    """How many files this run staged for its commit."""
    try:
        out = subprocess.run(['git', 'diff', '--cached', '--name-only'],
                             capture_output=True, text=True, check=True).stdout
    except Exception:
        return -1
    return len([line for line in out.splitlines() if line.strip()])


def _hours_since(stamp):
    try:
        when = dt.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None
    return (dt.datetime.now(dt.timezone.utc) - when).total_seconds() / 3600.0


def cause():
    """Why the day layer's rows are not in match_channels.json, said in terms of the files that record it.

    Owner 2026-12-08 (parent): a red line that says only "0/331" sends whoever reads it to the wrong file. The two
    writers in this step leave their own timestamps behind - the day reader stamps its layer, and the channels fetch
    round stamps pipeline/ys_fetch_state.json - so a stale stamp names which one stopped, and a fresh one says the
    merge itself is what dropped the rows.
    """
    out = []
    try:
        gen = json.load(open(DAY_LAYER, encoding='utf-8')).get('generated_at') or ''
    except Exception:
        gen = ''
    h = _hours_since(gen)
    if h is not None and h >= 3:
        out.append('the day reader last wrote %s (%.1fh ago) and ys_day_fixtures.py writes on every completed run, '
                   'so it is stopping before the write' % (gen, h))
    try:
        last_round = json.load(open('pipeline/ys_fetch_state.json', encoding='utf-8')).get('last_round_at') or ''
    except Exception:
        last_round = ''
    h2 = _hours_since(last_round)
    if h2 is not None and h2 >= 3:
        out.append('the channels fetch round last ran %s (%.1fh ago), so refresh_channels.py is stopping before it '
                   'reaches the merge' % (last_round, h2))
    if not out:
        out.append('both writers are fresh, so the merge ran and appended nothing')
    return '; '.join(out)


def layer_age(path='channel_ys_layer.json'):
    """Age in hours of the channel layer's own updated stamp, or None when it is unreadable."""
    try:
        with open(path, encoding='utf-8') as fh:
            stamp = json.load(fh).get('updated') or ''
        when = dt.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None
    return (dt.datetime.now(dt.timezone.utc) - when).total_seconds() / 3600.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-hours', type=float, default=12.0,
                    help='the age channel_layer_guard.py refuses to publish past')
    ap.add_argument('--require-day-layer-merge', action='store_true',
                    help='exit 1 when the day layer holds rows and none of them are in match_channels.json')
    ap.add_argument('--step-rc', type=int, default=None,
                    help='the exit code the lane scripts returned, printed on the line')
    a = ap.parse_args()
    age = layer_age()
    if age is None:
        layer = 'layer unreadable (%s)' % LAYER_SOURCE
    else:
        layer = 'layer %.1fh of %.1fh%s (%s)' % (age, a.max_hours,
                                                 ' STALE' if age > a.max_hours else '', LAYER_SOURCE)
    got, total = merged()
    line = ('channels rows %d | day layer fixtures %d | written %d | day layer merged %d/%d | %s'
            % (count(CHANNELS, 'matches'), count(DAY_LAYER, 'rows'), staged(), got, total, layer))
    if a.step_rc is not None:
        line += ' | step rc %d' % a.step_rc
    print(line)
    if a.require_day_layer_merge and total and not got:
        # Owner 2026-12-08 (parent): this is the number that was wrong for six green runs. A layer full of fixtures
        # and a channels file with none of them is a merge that did not run, and the publish should stop on it.
        print('::error::day layer merge lost every row (%d rows in layer, 0 written) - source: %s'
              % (total, cause()))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

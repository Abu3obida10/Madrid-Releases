#!/usr/bin/env python3
"""Every file the app reads must carry the same stamp in the repo and on the worker.

Owner 2026-12-18 (parent 09:52 Cairo). The app reads a file from `raw.githubusercontent.com` first and the worker is
the fallback, so a mirror that lags is a file the app sees older than the worker says it is. Measured 07:53Z across
the ten files the app reads: nine agreed to the second and the derived centre was 13.6 minutes behind.

Owner 2026-12-18 (parent 11:14 Cairo): one threshold for every file is wrong. `match_live.json` is written every few
minutes, so a fixed ten minutes marks a normal state red, and a fixed twenty would go green on a real delay the day
the cadence changes. The line is measured from the file's own writes in `origin/main`:

    threshold = min(60, max(10, 2.5 x cadence))

and the cadence is the median gap between its last writes. Two conditions stop that from becoming a way to excuse a
stale file:

  * the cap: however slow the file is, the line never passes 60 minutes. A file written every six hours with a
    twelve-hour line is a dead file that reads green;
  * a cadence that slowed down is red on its own, because the slowing is the defect. The line follows the cadence
    only while the cadence is steady.

Owner 2026-12-18 (parent 15:17 Cairo): `2 x cadence` calls one missed cycle a stop, because a file written every
18 minutes is 36 minutes old the moment it misses one write and its line is 36.2. `news.json` measured 47.8 minutes
on a 18.1-minute cadence: one and a half cycles, not a stopped lane. The line is `2.5 x cadence` - still under the
60 cap, still red on a real stop, and a single missed cycle stops being red. A file past 90 minutes is a stop
whatever its cadence says, and that is the number to look at when the line looks generous.

Owner 2026-12-18 (parent 13:15 Cairo), three corrections that matter more than the line itself:

  * the live files are conditioned on load, not exempt from the slowdown rule: `match_live.json` and
    `live_ticks.json` carry a live row count. With `live_count > 0` the cadence must stay at its fast basis and any
    slowdown is red at once - that is the file the owner asked to be faster than the others. With `live_count == 0`
    the slowdown check does not run at all: no match, no rows, and quiet is not a defect;
  * for every other file a slowdown is red only after two consecutive cycles, so one jittery cycle is reported as
    `slowdown: one cycle` and does not colour the verdict;
  * the age is judged too. A file older than its own line is red whatever the two stamps say: `match_channels.json`
    at 100 minutes with a 60-minute cap was green on a zero difference, and that green hides a stopped lane.

Every row prints the cadence, the line, the age, the live count where the file has one, and the verdict, because one
number alone does not say what happened. A read that failed is `not_measured` and exit 2, never a zero.

Usage:
  guard_the_served_file_is_the_one_in_the_repo.py
  guard_the_served_file_is_the_one_in_the_repo.py --json --writes 10
  guard_the_served_file_is_the_one_in_the_repo.py --files news.json,match_h2h.json
"""
import argparse
import datetime as dt
import os
import json
import statistics
import subprocess
import sys
import urllib.request

REPO = 'Abu3obida10/Madrid-Releases'
RAW_BASE = 'https://raw.githubusercontent.com/%s/main/' % REPO
WORKER_BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
COMMITS_API = 'https://api.github.com/repos/%s/commits?path=%%s&per_page=%%d' % REPO
# the commit's own blob, read from the API rather than the CDN: raw.githubusercontent.com serves a cached copy
BLOB_API = 'https://api.github.com/repos/%s/contents/%%s?ref=main' % REPO
FILES = ('match_center.json', 'match_center.slim.json', 'match_channels.json', 'match_live.json',
         'live_ticks.json', 'match_stats.json', 'competition_standings.json', 'competition_scorers.json',
         'news.json', 'match_h2h.json')
STAMP_FIELDS = ('generated_utc', 'updated_at', 'generated_at', 'built_at', 'read_at_utc', 'last_read_at', 'generated')
MIN_LINE_MINUTES = 10
MAX_LINE_MINUTES = 60
# the age floor: a file not written for 20 minutes is late unless its own cadence earns a longer line
MIN_AGE_MINUTES = 20
SLOWDOWN_FACTOR = 1.5


def _get_json(url, timeout=90):
    req = urllib.request.Request(url, headers={'User-Agent': 'madrid-mirror-guard',
                                               'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def _get_blob(name, timeout=60):
    """The file as the commit on `main` carries it, from the contents API instead of the raw CDN."""
    req = urllib.request.Request(BLOB_API % name, headers={'User-Agent': 'madrid-mirror-guard',
                                                           'Accept': 'application/vnd.github.raw',
                                                           'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def prefer_the_blob(raw_row, blob_row):
    """(row, note) - when raw and the blob at `main` disagree, the blob is the repo and raw is a cache.

    Owner 2026-12-18 (parent 15:22 Cairo). Measured at 13:21:50Z on `match_events.json`: raw served the copy
    stamped 13:17:12Z twice in a row while the blob at `main` and the worker both carried 13:20:45Z. A guard whose
    repo side is a cached copy turns that cache into a red line, and a false red is the one thing the three-day gate
    cannot afford. The blob is read only when the two stamps already disagree, so the API is called on the rows that
    are about to be called red, not on every row of every cycle.
    """
    if not blob_row or blob_row.get('raw_stamp') is None:
        return raw_row, 'the blob at main could not be read, so the raw copy stands'
    if raw_row.get('diff_minutes') and blob_row.get('diff_minutes') is not None \
            and blob_row['diff_minutes'] < raw_row['diff_minutes']:
        blob_row = dict(blob_row)
        blob_row['repo_read'] = 'the blob at main, not the cached raw copy'
        blob_row['raw_stamp_cached'] = raw_row.get('raw_stamp')
        return blob_row, ('raw was a cached copy: the blob at main is %.1f minutes closer to the served copy'
                          % (raw_row['diff_minutes'] - blob_row['diff_minutes']))
    return raw_row, 'raw and the blob at main agree'


def stamp_of(doc):
    """(field, value) for the first stamp the file carries, or None when it carries none."""
    if not isinstance(doc, dict):
        return None
    for k in STAMP_FIELDS:
        v = doc.get(k)
        if isinstance(v, str) and len(v) >= 19:
            return k, v
    return None


def _when(text):
    try:
        return dt.datetime.fromisoformat(str(text).replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except Exception:  # noqa: BLE001 - an unreadable stamp is a measurement that did not happen
        return None


def write_times(commits):
    """The write instants of a file, newest first, from the commits API answer."""
    out = []
    for c in commits or []:
        when = ((c.get('commit') or {}).get('committer') or {}).get('date')
        t = _when(when)
        if t is not None:
            out.append(t)
    return sorted(out)


def cadence_of(times):
    """(cadence_minutes, gaps) - the median gap between consecutive writes, or (None, []) with fewer than 3 writes."""
    if len(times) < 3:
        return None, []
    gaps = [round((b - a).total_seconds() / 60.0, 1) for a, b in zip(times, times[1:])]
    gaps = [g for g in gaps if g >= 0]
    if not gaps:
        return None, []
    return round(statistics.median(gaps), 1), gaps


def slowed_down(gaps):
    """Whether the newer half of the gaps is materially slower than the older half."""
    if len(gaps) < 4:
        return False, None, None
    half = len(gaps) // 2
    older, newer = gaps[:half], gaps[half:]
    if not older or not newer:
        return False, None, None
    m_old, m_new = round(statistics.median(older), 1), round(statistics.median(newer), 1)
    if m_old <= 0:
        return False, m_old, m_new
    return m_new > SLOWDOWN_FACTOR * m_old, m_old, m_new


# Owner 2026-12-19 (parent 17:42 EET): a lane that skips itself for forty minutes has a line that has to sit above
# that, or the guard measures a cadence the lane is designed not to have. Measured on refresh-competition-tables run
# #3864: competition_scorers.json was committed 16 minutes ago and the lane's own freshness guard answered skip=1 -
# it refuses to build a file younger than 2400 seconds - and the auditor then called the same file red at 30.9
# minutes against a cadence of 10.7. Two guards, two answers, one file. The ceiling is the lane's own number and the
# margin is room to run in: 40 + 15 = 55, under the existing cap of 60.
SKIP_CEILING_MINUTES = {
    'competition_scorers.json': 40,
    'competition_standings.json': 40,
    'player_names_ar.json': 40,
    'league_scorers.json': 40,
}
SKIP_MARGIN_MINUTES = 15


def line_for(cadence, max_minutes=MIN_LINE_MINUTES, name=None):
    """min(60, max(10, 2.5 x cadence)) - and never below a lane's own skip ceiling plus a margin."""
    floor = max_minutes
    ceiling = SKIP_CEILING_MINUTES.get(name or '')
    if ceiling:
        floor = max(floor, ceiling + SKIP_MARGIN_MINUTES)
    if cadence is None:
        return floor, 'cadence not measured: the floor applies' + (
            ' (this lane skips itself for %d min, so the floor is %d)' % (ceiling, floor) if ceiling else '')
    line = min(MAX_LINE_MINUTES, max(floor, round(2.5 * cadence, 1)))
    basis = 'max(10, 2.5 x %.1f), capped at 60' % cadence
    if ceiling:
        basis += "; floor %d = the lane's own %d min skip + %d" % (floor, ceiling, SKIP_MARGIN_MINUTES)
    return line, basis


LIVE_FILES = ('match_live.json', 'live_ticks.json')


def live_count_of(name, doc):
    """How many rows the file says are live, for the two files whose cadence follows the load."""
    if name not in LIVE_FILES or not isinstance(doc, dict):
        return None
    if isinstance(doc.get('live_count'), int):
        return doc['live_count']
    rows = doc.get('matches') or doc.get('rows') or []
    # Owner 2026-12-19 (parent 18:43 EET): live_ticks.json keeps its rows in a DICT keyed by match key, and iterating
    # a dict yields its keys - strings, never rows - so every live row was skipped and live_count was 0 on a file full
    # of matches in play. With live_count 0 the guard takes the quiet branch ("a quiet file is not a slow file"), so
    # the rule that is red at once for a live file was never applied to the file it was written for. A guard that
    # cannot see its input reports green.
    if isinstance(rows, dict):
        rows = list(rows.values())
    n = 0
    for r in rows:
        if isinstance(r, dict) and str(r.get('status') or '').lower() in ('live', 'in_play', 'playing'):
            n += 1
    return n


def _measure_one(name, raw_doc, worker_doc, times=None, max_minutes=MIN_LINE_MINUTES, now=None,
                slowed_before=False, cadence_fallback=None):
    """One row: the stamps, the cadence, the line, the age, the live count and the verdict."""
    now = now or dt.datetime.now(dt.timezone.utc)
    row = {'file': name, 'raw_stamp': None, 'worker_stamp': None, 'field': None,
           'diff_minutes': None, 'cadence_minutes': None, 'line_minutes': max_minutes, 'line_basis': None,
           'age_minutes': None, 'cadence_slowed': False, 'verdict': 'not_measured', 'reason': None}
    cadence, gaps = cadence_of(write_times(times))
    if cadence is None and cadence_fallback:
        # Owner 2026-12-18 (parent 16:17 Cairo): «خزّن آخر cadence مقيس واستعمله لما القراية تفشل.» The commits API
        # answered 0/60 at 14:16Z and every file fell to the ten-minute floor, so four files went red while three of
        # them were fine. The last measurement this guard made is a better line than a floor that was never that
        # file's line.
        cadence = float(cadence_fallback)
        row['cadence_source'] = 'an earlier run: the writes could not be read this time'
    row['cadence_minutes'] = cadence
    row['line_minutes'], row['line_basis'] = line_for(cadence, max_minutes, name=name)
    slowed, m_old, m_new = slowed_down(gaps)
    row['cadence_slowed'] = slowed
    row['live_count'] = live_count_of(name, worker_doc)
    if slowed:
        row['cadence_older_minutes'], row['cadence_newer_minutes'] = m_old, m_new
    rs, ws = stamp_of(raw_doc), stamp_of(worker_doc)
    if rs is None or ws is None:
        row['reason'] = ('the repo copy carries no stamp' if rs is None else 'the served copy carries no stamp')
        row['raw_stamp'] = rs[1] if rs else None
        row['worker_stamp'] = ws[1] if ws else None
        return row
    row['field'] = rs[0]
    row['raw_stamp'], row['worker_stamp'] = rs[1], ws[1]
    a, b = _when(rs[1]), _when(ws[1])
    if a is None or b is None:
        row['reason'] = 'a stamp is not a time: repo %r served %r' % (rs[1], ws[1])
        return row
    row['diff_minutes'] = round(abs((a - b).total_seconds()) / 60.0, 1)
    row['age_minutes'] = round((now - b).total_seconds() / 60.0, 1)
    # the live files: the slowdown rule applies only while there is something live to write about, and then it
    # applies at once - this is the file the owner asked to be faster than the others
    if name in LIVE_FILES:
        if row['live_count'] == 0:
            row['slowdown_check'] = 'not run: live_count is 0, so a quiet file is not a slow file'
            slowed = False
        elif slowed:
            row['slowdown_check'] = 'red at once: live_count is %d, so the fast cadence is owed' % row['live_count']
        else:
            row['slowdown_check'] = 'clean while live_count is %d' % row['live_count']
    else:
        if slowed and not slowed_before:
            row['slowdown_check'] = 'slowdown: one cycle'
        elif slowed and slowed_before:
            row['slowdown_check'] = 'slowdown: two cycles in a row'
        else:
            row['slowdown_check'] = 'clean'
    if cadence is None:
        # no cadence now and none remembered: the line is unknown, and a line that was never measured is not a
        # reason to colour a file red. The cap is the one bound that does not need the cadence - past 60 minutes the
        # file is late whatever its own rhythm is - so that is the only judgement made here. Owner 2026-12-18
        # (parent 16:17 Cairo): «`not_measured` مش أحمر، ومش أخضر — حالة تالتة.»
        cap = MAX_LINE_MINUTES
        if (row['diff_minutes'] is not None and row['diff_minutes'] > cap) or \
                (row['age_minutes'] is not None and row['age_minutes'] > cap):
            row['verdict'] = 'red'
            row['reason'] = ('the file is past %d minutes (age %.1f, repo-to-served %.1f), and no cadence can excuse '
                             'that' % (cap, row['age_minutes'] or 0.0, row['diff_minutes'] or 0.0))
        else:
            row['verdict'] = 'not_measured'
            row['reason'] = ('its line is unknown: the writes could not be read and no earlier measurement is stored. '
                             'It is %.1f minutes old and %.1f minutes from the repo copy, both inside the %d-minute cap, '
                             'so nothing here says it is late'
                             % (row['age_minutes'] or 0.0, row['diff_minutes'] or 0.0, cap))
        return row
    if row['diff_minutes'] > row['line_minutes']:
        row['verdict'] = 'red'
        row['reason'] = ('the served copy is %.1f minutes from the repo copy, past its line of %.1f'
                         % (row['diff_minutes'], row['line_minutes']))
    elif row['age_minutes'] is not None and row['age_minutes'] > max(row['line_minutes'], MIN_AGE_MINUTES):
        row['verdict'] = 'red'
        row['state'] = None  # filled below from the numbers this row measured
        # Owner 2026-12-18 (parent 15:18 Cairo): "the lane that writes it has stopped" said with one and a half
        # writes missed is a diagnosis stated with more confidence than the evidence. The red stays - the file is
        # past its own line - but the reason says how many writes are actually missing, and only calls it a stop
        # when the count earns the word.
        line = max(row['line_minutes'], MIN_AGE_MINUTES)
        row['writes_missed'] = round(row['age_minutes'] / cadence, 1) if cadence else None
        if cadence is None:
            row['reason'] = ('the file is %.1f minutes old, past %.1f; its cadence could not be measured, so this is '
                             'the floor speaking, not a measured stop' % (row['age_minutes'], line))
        elif row['writes_missed'] < 2:
            row['reason'] = ('the file is %.1f minutes old, past its line of %.1f: one write missed so far, not a stop '
                             '(cadence %.1f)' % (row['age_minutes'], line, cadence))
        elif row['writes_missed'] < 4:
            row['reason'] = ('the file is %.1f minutes old, past its line of %.1f: %.1f writes missed '
                             '(cadence %.1f)' % (row['age_minutes'], line, row['writes_missed'], cadence))
        else:
            row['reason'] = ('the file is %.1f minutes old, past its line of %.1f: the lane that writes it has '
                             'stopped (cadence %.1f, %.1f writes missed)'
                             % (row['age_minutes'], line, cadence, row['writes_missed']))
    elif slowed and (name in LIVE_FILES or slowed_before):
        row['verdict'] = 'red'
        row['reason'] = ('the file is being written slower than it was: %.1f minutes between writes before, %.1f now%s'
                         % (m_old, m_new, '' if name in LIVE_FILES else ', and this is the second cycle'))
    else:
        row['verdict'] = 'green'
    row['lane'] = LANE_FOR_FILE.get(name)
    row['state'] = state_of(row, lane_ran=bool(row.pop('_lane_ran', False)))
    return row


LANE_FOR_FILE = {
    # Owner 2026-12-19 (parent morning list #4): a lane-to-files map, so a red row can say which lane to look at
    # instead of leaving the reader to guess it from the file name.
    'match_channels.json': 'refresh-channels-30 / match-channels-file',
    'match_center.json': 'refresh-centre',
    'competition_standings.json': 'refresh-competition-tables',
    'competition_standings_dedup.json': 'refresh-competition-tables',
    'competition_scorers.json': 'refresh-competition-tables',
    'match_live.json': 'refresh-live',
    'live_ticks.json': 'refresh-live',
    'news.json': 'refresh-news',
}


def lane_ran_since(path, stamp, log=None):
    """Did a commit touch this file after the stamp it carries? Measured from `git log`, never the commits API.

    Owner 2026-12-19 (parent morning list #4): the commits API answers 403 on a busy day, and a guard that cannot
    read it falls back to the ten-minute floor. `git log` is in the checkout, needs no token and cannot 403.
    """
    try:
        out = subprocess.run(['git', 'log', '-1', '--format=%cI', '--', path],
                             cwd=ROOT, capture_output=True, text=True, timeout=60)
    except Exception:  # noqa: BLE001 - an unreadable log is `None`, not a guess
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    when = _when(out.stdout.strip())
    then = _when(stamp)
    if when is None or then is None:
        return None
    return when > then


def measure_one(*args, **kwargs):
    """measure_one, with the lane and the named state on every row, including the rows that stop early.

    A row that could not be measured has to say that in the same field as the rows that were, or a consumer reads a
    missing key as a missing file.
    """
    row = _measure_one(*args, **kwargs)
    row.setdefault('lane', LANE_FOR_FILE.get(row.get('file')))
    row.setdefault('state', state_of(row))
    return row


def state_of(row, lane_ran=False):
    """The three named states the owner asked for, and only where the row's own numbers earn them.

    file_refused_lane_running - the lane ran (a commit touched the file after the stamp it carries) and the stamp
                                still did not move: the build ran and was refused, so waiting longer changes nothing.
    lane_stopped              - the age is past the line by four writes or more: the lane is not writing.
    file_stale                - behind its line, but short of a stop.
    """
    if row.get('verdict') == 'not_measured':
        return 'not_measured'
    if row.get('verdict') == 'green':
        return 'file_current'
    missed = row.get('writes_missed')
    if lane_ran and missed is not None and missed >= 1:
        return 'file_refused_lane_running'
    if missed is not None and missed >= 4:
        return 'lane_stopped'
    return 'file_stale'


def measure(files, max_minutes=MIN_LINE_MINUTES, raw_base=RAW_BASE, worker_base=WORKER_BASE, writes=10,
            previous=None):
    rows = []
    for name in files:
        raw_err = worker_err = commits_err = None
        try:
            raw_doc = _get_json(raw_base + name)
        except Exception as e:  # noqa: BLE001
            raw_doc, raw_err = None, '%s: %s' % (type(e).__name__, e)
        worker_doc = None
        for path in ('/v1/file/%s' % name, '/%s' % name):
            try:
                worker_doc = _get_json(worker_base + path)
                break
            except Exception as e:  # noqa: BLE001
                worker_err = '%s: %s' % (type(e).__name__, e)
        times = None
        try:
            times = _get_json(COMMITS_API % (name, writes), timeout=60)
        except Exception as e:  # noqa: BLE001 - no cadence is a thinner answer, not a failed read
            commits_err = '%s: %s' % (type(e).__name__, e)
        if raw_doc is None or worker_doc is None:
            rows.append({'file': name, 'raw_stamp': None, 'worker_stamp': None, 'field': None,
                         'diff_minutes': None, 'cadence_minutes': None, 'line_minutes': max_minutes,
                         'line_basis': None, 'age_minutes': None, 'cadence_slowed': False,
                         'verdict': 'not_measured',
                         'reason': 'the read failed: repo=%s served=%s' % (raw_err, worker_err)})
            continue
        before = bool((previous or {}).get(name, {}).get('cadence_slowed'))
        fallback = ((previous or {}).get(name) or {}).get('cadence_minutes')
        row = measure_one(name, raw_doc, worker_doc, times, max_minutes, slowed_before=before,
                          cadence_fallback=fallback)
        row.setdefault('repo_read', 'raw')
        if row.get('diff_minutes'):
            # the two stamps already disagree: before calling it red, read the commit's own blob
            try:
                blob_row = measure_one(name, _get_blob(name), worker_doc, times, max_minutes, slowed_before=before,
                                       cadence_fallback=fallback)
                row, note = prefer_the_blob(row, blob_row)
                row['blob_check'] = note
            except Exception as e:  # noqa: BLE001 - an unread blob is not a failed measurement, it is a note
                row['blob_check'] = 'the blob at main could not be read (%s)' % str(e)[:60]
        if commits_err:
            row['cadence_note'] = ('the writes could not be read (%s); the line is %s'
                                   % (commits_err[:60],
                                      'the one an earlier run measured' if fallback else 'unknown, so only the cap '
                                      'is judged'))
        rows.append(row)
    return rows


def verdict_of(rows):
    if any(r['verdict'] == 'red' for r in rows):
        return 'red'
    if any(r['verdict'] == 'not_measured' for r in rows):
        return 'not_measured'
    return 'green'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--files', default=','.join(FILES))
    ap.add_argument('--max-minutes', type=int, default=MIN_LINE_MINUTES,
                    help='the floor of the line; the line is max(floor, 2.5 x cadence), capped at 60')
    ap.add_argument('--writes', type=int, default=10, help='how many of the file\'s own writes the cadence is read from')
    ap.add_argument('--state', default=None,
                    help='json file the previous run wrote: a slowdown is red only when the previous run saw it too')
    ap.add_argument('--record')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    files = [f.strip() for f in a.files.split(',') if f.strip()]
    previous = {}
    state_note = None
    if a.state:
        try:
            with open(a.state, encoding='utf-8') as fh:
                previous = (json.load(fh) or {}).get('rows') or {}
            if not isinstance(previous, dict) or any(not isinstance(v, dict) for v in previous.values()):
                # a state file from an older shape is not evidence about this cycle: treat it as the first one rather
                # than crashing the guard on a file the guard itself wrote yesterday
                previous = {}
                state_note = 'state in an older shape: counting this as the first cycle'
            if not previous and not state_note:
                state_note = 'state empty: counting this as the first cycle'
        except Exception:  # noqa: BLE001 - no previous run is not an error, it means one cycle is all we know
            # 2026-12-18 (parent 13:16 Cairo): an absent cache is not evidence of a previous cycle. Missing state
            # counts as the FIRST cycle, and says so, so a slowdown can never be called "two cycles" on a guess.
            previous = {}
            state_note = 'state missing: counting this as the first cycle'
    if state_note:
        print(state_note)
    rows = measure(files, a.max_minutes, writes=a.writes, previous=previous)
    if a.state:
        _dir = os.path.dirname(os.path.abspath(a.state))
        if _dir:
            os.makedirs(_dir, exist_ok=True)
        with open(a.state, 'w', encoding='utf-8') as fh:
            json.dump({'rows': {r['file']: {'cadence_slowed': r['cadence_slowed'],
                                            'cadence_minutes': r['cadence_minutes']} for r in rows}},
                      fh, ensure_ascii=False, indent=1)
    out = {'verdict': verdict_of(rows), 'files': len(rows), 'floor_minutes': a.max_minutes,
           'state_note': state_note,
           'cap_minutes': MAX_LINE_MINUTES, 'rows': rows,
           'read_at_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    if a.record:
        _rdir = os.path.dirname(os.path.abspath(a.record))
        if _rdir:
            os.makedirs(_rdir, exist_ok=True)
        with open(a.record, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print('verdict %s · %d file(s) · line = max(%d, 2.5 x cadence), capped at %d'
              % (out['verdict'], out['files'], a.max_minutes, MAX_LINE_MINUTES))
        print('%-26s %-20s %-20s %6s %8s %7s %7s %6s  %-8s %s'
              % ('file', 'repo', 'served', 'diff', 'cadence', 'line', 'age', 'live', 'verdict', 'slowdown'))
        for r in rows:
            print('%-26s %-20s %-20s %6s %8s %7s %7s %6s  %-8s %s'
                  % (r['file'][:26], str(r['raw_stamp'])[:19], str(r['worker_stamp'])[:19],
                     '-' if r['diff_minutes'] is None else r['diff_minutes'],
                     '-' if r['cadence_minutes'] is None else r['cadence_minutes'],
                     r['line_minutes'], '-' if r['age_minutes'] is None else r['age_minutes'],
                     '-' if r.get('live_count') is None else r['live_count'],
                     r['verdict'], r.get('slowdown_check') or ''))
            if r.get('reason'):
                print('    %s' % r['reason'])
    return 0 if out['verdict'] == 'green' else (1 if out['verdict'] == 'red' else 2)


if __name__ == '__main__':
    sys.exit(main())

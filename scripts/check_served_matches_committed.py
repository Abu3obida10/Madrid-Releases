#!/usr/bin/env python3
"""Does the thing the app reads equal the thing we committed?

Owner 2026-12-08 (parent): seven failures in one night had the same shape - the served copy and the committed
copy drifted and nothing said so. A publish block that discarded a generated file, an endpoint that served today
instead of the date asked for, a generated file with no generator in CI, a served index 5.6 MB behind main, a news
file two minutes behind a fix. Every one of them is invisible from inside the publisher, because a publisher cannot
see a publish that never happened.

So this runs on its own schedule and compares the two sides. The list of paths is the worker's own route table,
read out of the deployed payload (worker/madrid-live.deployed, committed byte-exact), not a list kept by hand: a
hand-kept list is the same disease it is meant to catch.

Owner 2026-12-08 (parent, second pass): bytes alone cry wolf. live_ticks.json is served compact and committed
pretty-printed, so a byte comparison fails on 541 KB of indentation on every run, forever, and a check that always
fails teaches everyone to ignore the one that matters. So the verdict is about content:

  match             the two sides carry the same document
  formatting only   the same document, different whitespace (not a failure)
  stamp only        the same document apart from its own updated_at (not a failure)
  content differs   same volume of values, different values - a live snapshot, a newer build (warning)
  content lost      the served body carries fewer values than the committed one (failure)
  window mismatch   the two sides cover different periods, so there is nothing to compare (not a failure)
  not served        the worker answered and refused a file that is committed - published and invisible (failure)
  live snapshot     a file rebuilt every few minutes, fresh enough: its age is the measure, not its content
  snapshot stale    a live file older than its own ceiling: the writer stopped (failure)
  lane flag fresh   match_live.json says its own lane read the sources recently (not a failure)
  lane flag stale   the file is served and its lane is not reading: the flag says so (failure)
  lane flag disagrees   the flag contradicts the lane_state and lane_age_s printed beside it (failure)
  lane flag missing match_live.json carries lane_stale: null: the worker cannot say whether the lane is alive (failure)
  lane flag not deployed   the served file still carries content_stale and no lane_stale: the worker change that
                    derives the flag is not published yet (not a failure)
  derived by the route   the route builds this file itself, so its content is not the question (not a failure)
  repo copy stale   a route-derived file's repo copy is older than 24 hours: a lane stopped writing it (warning)
  unparseable       one side is not JSON, so nothing can be compared (failure)
  not measured      the worker did not answer (429, timeout, any transport failure), so nothing was compared

Owner 2026-12-08 (parent): `not measured` is a third state and it is not `content lost`. The run of 2026-12-08
printed "1434 of 1434 paths differ, 1434 of them a failure" while every one of those lines said `served 429 ...
the worker does not answer this path` - a red verdict about a comparison that never happened. That is the lying
green in reverse: a guard that always fails for a reason that is not the file teaches everyone to ignore it, and
then the day it says a file really lost content nobody believes it. Exit 1 means a file failed, exit 2 means the
check could not measure, and the two are printed in different words.

Byte counts are printed as context, never as the verdict. Exit 1 only on a failure, so the run turns red for a
served file that lost content, and stays quiet about a file that is merely newer.

Owner 2026-12-09 (parent 13:41Z): EXPECT THE FIRST RUN TO FAIL, and read the failure before you read the code.
The `payload drift` check below compares what the worker sends at serve time with worker/madrid-live.deployed, and
on 2026-12-09 11:33Z the two disagreed: the served response carried `cache-control: max-age=8` and
`x-live-data: live, max 8s old at edge`, and the committed payload sets both on one line as `max-age=1` and
`max 1s`. That is one deploy's worth of difference in the edge cache, and enough to say the record is not the
build that answers. A row field `status_stale` is the second, weaker sign: no builder in this repo writes it and
the payload does not carry it. The fix is to take the payload from the Cloudflare API again (worker/README.md,
deploy rule step 4), not to soften this check. A red here is the honest state of the record until that happens.

Do NOT compare the served document's FIELD NAMES with the payload. The first draft of this check did, and it
reported `ticks_keys` and `served_at_utc` as drift when both are written by this repo's own builders
(scripts/live_job.py:386,421 and :411; scripts/live_from_lane.py:79) into the very file the worker serves. A
published document's fields come from whichever lane builds it, so a name the payload never mentions is not
evidence about the worker - it is evidence that the two artifacts are different kinds of thing. Only the literals
the worker itself sets are evidence.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import guard_verdict as V
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.environ.get('MADRID_WORKER', 'https://madrid-live.mostafahassan1582000.workers.dev').rstrip('/')
UA = {'User-Agent': 'madrid-served-check'}
from stamp_fields import STAMP_FIELDS
FAILING = ('content lost', 'unparseable', 'not served', 'snapshot stale', 'payload drift',
           'lane flag stale', 'lane flag disagrees', 'lane flag missing')

# Owner 2026-12-09 (parent): a live file changes every few minutes by definition, so comparing its content says
# nothing and says it every run - and a warning that fires forever teaches the reader to ignore the one that
# matters. A live snapshot is measured by how old it is, with a ceiling that comes from its own cadence:
#   live_ticks.json  five commits in eleven minutes (00:08, 00:10, 00:13, 00:16, 00:19) - ten minutes of silence is
#                    a stopped writer, not a slow one;
#   match_live.json and cycle_stamp.json  move with the cycle, so an hour of silence is a stopped writer.
# A live file whose ceiling nobody has established gets an hour rather than being compared by content.
LIVE_SNAPSHOTS = {'live_ticks.json': 10, 'match_live.json': 60, 'cycle_stamp.json': 60}

# 2026-12-10: the one live file whose age cannot answer the question its name asks. match_live.json's updated_at
# moves whenever the mirror commits the file, so its age says the file is being written - it says nothing about
# whether the lane behind it read a source. Measured today: updated_at 07:36:39Z, content_stale true, and the base
# the rows came from last read at 2026-12-09T22:58:31Z, 9.6 hours earlier, on a green file. The worker now derives
# lane_state, lane_age_s and lane_stale from the lane's own stamp; this reads that flag instead of the file's age.
LANE_FLAG_FILE = 'match_live.json'
LANE_STALE_S = 300

# Owner 2026-12-09 (parent): two files exist twice under one name - the repo's copy and the one the route builds
# from live state. The worker's own comment says which: "derived files the app already parses (ys_lineups.json,
# match_alerts.json) - built from state the Hub holds and written into the LIVE KV namespace". Comparing their
# content compares two different artifacts, so it is not a difference and not a loss. What does mean something is
# how old the repo's own copy is: ys_lineups.json was committed at 00:07Z carrying a generated_utc of 2026-12-05,
# and match_alerts.json's copy was 18 hours old - a lane that stopped writing shows up there and nowhere else.
DERIVED_BY_ROUTE = ('ys_lineups.json', 'match_alerts.json')
REPO_COPY_STALE_HOURS = 24
UNMEASURED = 'not measured'

# Owner 2026-12-09 (parent 13:35Z): this whole guard reads its route table and its verdicts out of
# worker/madrid-live.deployed, so a payload older than the worker makes it compare the worker with itself and
# print a pass. What the payload can be held to is what the worker itself writes at serve time: the cache headers
# and the build marker. Measured 2026-12-09 11:33Z: served `cache-control: max-age=8` and `x-live-data: live,
# max 8s old at edge` against a payload whose own line says `max-age=1` and `max 1s`, with `build: 'v109'` on both
# sides - the version marker cannot see this, the literals can. One request a run, on the route the app reads.
DRIFT_PROBE = 'live_ticks.json'


def get(url, timeout=60):
    req = urllib.request.Request(quote_url(url), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def manifest():
    """One request: what the worker says it serves, and the sha256 of the copy it holds.

    Owner 2026-12-08 (parent 17:02): "طلب واحد بدل ١٬٨٩٣". This check asked /v1/file/<path> for every path - 1,893
    requests a run, twice an hour, about 90,864 a day against a worker plan that allows 100,000, so every other lane
    that needs the worker was being starved by this one and the guard itself read 429 on most runs. The worker
    already answers /v1/files with a row per file: where the bytes come from (`served`) and, for the copy it holds
    in KV, the sha256 it published.

    A root file the worker serves from the repo (`repo`, `repo-fresh`, `repo-passthrough`) cannot drift from the
    committed file: the worker reads the repo on the request. A root file it serves from KV can, and there the
    manifest carries the hash, so the comparison costs nothing. Only a hash that disagrees is worth a fetch.
    """
    doc = json.loads(get('%s/v1/files' % WORKER))
    rows = {}
    for r in doc.get('files') or []:
        if isinstance(r, dict) and r.get('file'):
            rows[r['file']] = r
    # Owner 2026-12-09 (parent): the worker's own nested listing (`nested_files`, one row per file under
    # match_details/, lineups/, player_stats/, keyed `path`) carries `sha256` for the copies it holds in KV, up to
    # __LV_NESTED_HASH_LIMIT. Reading only `files` threw those hashes away and then asked /v1/file/<path> for all
    # 1,804 nested paths, every run, forever. A hash that matches is proof and costs nothing.
    for r in doc.get('nested_files') or []:
        if isinstance(r, dict) and r.get('path'):
            rows[r['path']] = r
    return rows


REPO_SERVED = ('repo', 'repo-fresh', 'repo-passthrough')


def compare_known(pair, known):
    """(row or None, fetched) - decide from the manifest where it can, fetch only where it cannot."""
    path, rel = pair
    row = known.get(path)
    if row is not None:
        if row.get('served') in REPO_SERVED:
            return None, False
        sha = str(row.get('sha256') or '').strip().lower()
        if sha:
            local = open(os.path.join(ROOT, rel), 'rb').read()
            if hashlib.sha256(local).hexdigest() == sha:
                return None, False
    return compare(pair), True


def route_table():
    """(root names the worker serves, directory regexes) straight out of the deployed payload."""
    raw = open(os.path.join(ROOT, 'worker', 'madrid-live.deployed'), 'rb').read().decode('utf-8', 'replace')
    m = re.search(r'const __LV_DIR_PATH = /\^\(([^)]*)\)\\/', raw)
    dirs = m.group(1).split('|') if m else []
    names = set(re.findall(r'"([A-Za-z0-9_.-]+\.json)"', raw))
    return names, dirs


def payload_text():
    """The worker payload committed in the repo, as text, for the drift comparison."""
    return open(os.path.join(ROOT, 'worker', 'madrid-live.deployed'), 'rb').read().decode('utf-8', 'replace')


def payload_drift(body, headers, payload):
    """(path, verdict, detail) when the worker answering is not the payload committed here, else None.

    Owner 2026-12-09 (parent 13:35Z): "قارن قيم الحقن اللي بتوصف سلوك - max-age و stale_ms و build". Those are the
    literals the worker sets itself, so they are the only things here that say anything about the worker.

    This is the one question in this file that the route table cannot answer: every other verdict is derived from
    worker/madrid-live.deployed, so a stale payload makes the guard agree with itself and print a pass. Measured
    2026-12-09 11:33Z: the served response sent `cache-control: max-age=8` and `x-live-data: live, max 8s old at
    edge` beside a payload that sets `max-age=1` and `max 1s`, while `build: 'v109'` matched on both sides. The
    version marker cannot see this; the literals can.

    Field names are deliberately NOT compared. An earlier draft did, and called `ticks_keys` and `served_at_utc`
    drift when this repo's own builders write both (scripts/live_job.py:386,421 and :411). A published document's
    fields belong to the lane that builds it, not to the worker that serves it.
    """
    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    literals = []
    m = re.search(r'max-age=(\d+)', hdrs.get('cache-control') or '')
    if m and ('max-age=%s' % m.group(1)) not in payload:
        literals.append('cache-control max-age=%s' % m.group(1))
    live_data = (hdrs.get('x-live-data') or '').strip()
    if live_data and live_data not in payload:
        literals.append('x-live-data "%s"' % live_data)
    build = str(body.get('build') or '') if isinstance(body, dict) else ''
    if build and ("build:'%s'" % build) not in payload:
        literals.append('build %s' % build)
    if not literals:
        return None
    return (DRIFT_PROBE, 'payload drift',
            'the worker answering is not the payload in worker/madrid-live.deployed: %d behaviour literal(s) it '
            'sends that the payload never sets: %s - the payload has to be taken from the API again '
            '(worker/README.md, deploy rule step 4)' % (len(literals), ', '.join(literals[:4])))


def drift_probe():
    """One request on the route the app reads, then the payload comparison: a row or None."""
    req = urllib.request.Request('%s/%s' % (WORKER, DRIFT_PROBE), headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw, headers = r.read(), dict(r.headers)
    except Exception as e:  # noqa: BLE001 - a probe that cannot read has no opinion about the payload
        return (DRIFT_PROBE, UNMEASURED, 'served: %s; the payload was not compared' % (str(e)[:100]))
    try:
        body = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        return (DRIFT_PROBE, 'unparseable', 'the served body is not JSON (%s); the payload was not compared' % e)
    return payload_drift(body, headers, payload_text())


# Owner 2026-12-09 (parent): manifest.json is written by the publisher from `ls -1 *.json` in the tree it is about
# to commit, and it excludes itself (scripts/file_manifest_guard.py). It is a repo-side index for a caller without a
# checkout; the worker never serves it, so comparing it produced `not served` on every run - a check that is always
# red is a check nobody reads. Exempt by name, with the reason written here, and keep the file in the repo.
REPO_ONLY = {
    'manifest.json': 'written from `ls -1 *.json` at commit time and excludes itself; a repo-side index, '
                     'never served by the worker',
}


def served_paths():
    """Every path the worker would answer, as (path on the worker, path in the repo)."""
    names, dirs = route_table()
    root = sorted(n for n in os.listdir(ROOT)
                  if n.endswith('.json') and os.path.isfile(os.path.join(ROOT, n)) and n not in REPO_ONLY)
    out = [(n, n) for n in root]
    for d in dirs:
        p = os.path.join(ROOT, d)
        if not os.path.isdir(p):
            continue
        for f in sorted(os.listdir(p)):
            if f.endswith('.json') and re.match(r'^[A-Za-z0-9_.-]+\.json$', f):
                out.append(('%s/%s' % (d, f), os.path.join(d, f)))
    return out, dirs


def stamp(doc):
    if not isinstance(doc, dict):
        return None
    for k in STAMP_FIELDS:
        if isinstance(doc.get(k), str):
            return doc[k]
    return None


def canon(doc, drop_stamps=False):
    if drop_stamps and isinstance(doc, dict):
        doc = {k: v for k, v in doc.items() if k not in STAMP_FIELDS}
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def values(doc):
    """How many values the document carries. A served body that carries fewer has lost content, whatever it says."""
    if isinstance(doc, dict):
        return sum(values(v) for v in doc.values())
    if isinstance(doc, list):
        return sum(values(v) for v in doc)
    return 1


# 2026-12-11 (parent): not a stamp list, and not a candidate for one. These two fields declare the period a document
# says it covers; window_of() reads them and window_mismatch() compares the served side with the committed one, so a
# file whose window moved is a different claim about which days it describes. A stamp answers "when was this written",
# which is a different question from "what does it cover", and merging the two would make a widened window read as a
# rewrite. Exempted by name in tests/test_one_stamp_one_definition.py with this reason.
WINDOW_FIELDS = ('window_from_utc', 'window_to_utc')


def window_of(doc):
    """The period a document says it covers, when it declares one."""
    if not isinstance(doc, dict):
        return None
    f, t = doc.get(WINDOW_FIELDS[0]), doc.get(WINDOW_FIELDS[1])
    if isinstance(f, str) and isinstance(t, str) and f.strip() and t.strip():
        return (f.strip(), t.strip())
    return None


def window_mismatch(served, committed):
    """The line to print when the two sides cover different periods, else None.

    Owner 2026-12-09 (parent): `content lost` compared how many values a document carries. ys_lineups.json is
    composed by the worker over the last 12 hours and the next 30, while the committed copy is a repo build over a
    two-day window: 609 values against 26,958, printed as a failure, and nothing had been lost. Two documents about
    two periods are not a loss - they are not the same comparison. Same family as the byte comparison this check
    already dropped: a verdict has to be about the thing its name says.

    One name, two sources: `ys_lineups.json` is committed by a repo lane and is ALSO composed by the worker from its
    own live detail state (`ysLineupRows()`, last 12 hours and the next 30) and written to KV. Say which source a
    line is about - the committed build or the worker's composition - because the name alone will not tell a reader
    a month from now.
    """
    ws, wc = window_of(served), window_of(committed)
    if not ws or not wc or ws == wc:
        return None
    return ('the two sides cover different windows (served %s..%s, committed %s..%s), so nothing was compared: '
            'two documents about two periods, not a lost value' % (ws[0], ws[1], wc[0], wc[1]))


def keyed_rows(doc):
    """The document's rows by their own key, when every row names itself."""
    rows = doc.get('rows') if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        return None
    out = {}
    for r in rows:
        if not isinstance(r, dict):
            return None
        k = r.get('key') or r.get('match_key')
        if not isinstance(k, str) or not k:
            return None
        out[k] = r
    return out or None


def keyed_verdict(served, committed, sizes):
    """Same window: compare the rows by key, not by how many values the documents happen to carry."""
    ks, kc = keyed_rows(served), keyed_rows(committed)
    if ks is None or kc is None:
        return None
    detail = '%s; served updated %s, committed updated %s' % (sizes, stamp(served), stamp(committed))
    lost = sorted(set(kc) - set(ks))
    fresh = sorted(set(ks) - set(kc))
    if lost:
        return ('content lost', '%s; %d row(s) the committed file carries are not served: %s'
                % (detail, len(lost), ', '.join(lost[:6])))
    if fresh:
        return ('content differs', '%s; %d row(s) served that the committed file does not carry: %s'
                % (detail, len(fresh), ', '.join(fresh[:6])))
    changed = [k for k in sorted(kc) if canon(ks[k]) != canon(kc[k])]
    if changed:
        return ('content differs', '%s; %d row(s) carry different values: %s'
                % (detail, len(changed), ', '.join(changed[:6])))
    return None


def refusal(exc):
    """The worker's own word when it refuses a file, else None.

    Owner 2026-12-09 (parent): a 404 whose body says `unknown_file` is not an outage. The worker answered and
    refused to serve a file that is committed - a file was published and the app cannot see it, which reads on the
    screen as a match with no details. A 429 or a timeout is the worker not answering. The two must not share words
    or an exit code, and a refusal is printed with the file's own path so a reader a month from now knows which one.
    """
    try:
        body = exc.read()
    except Exception:  # noqa: BLE001
        return None
    try:
        doc = json.loads(body)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(doc, dict) and doc.get('error') == 'unknown_file':
        return 'unknown_file'
    return None


def live_ceiling(path):
    """Minutes a live file may be old before it is a failure, or None when the file is not a live snapshot."""
    return LIVE_SNAPSHOTS.get(os.path.basename(path))


def snapshot_age_minutes(doc, now):
    """How old a document says it is, in minutes, or None when it carries no readable stamp."""
    raw = stamp(doc)
    if not isinstance(raw, str):
        return None
    try:
        when = datetime.datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return (now - when).total_seconds() / 60.0


def lane_flag_verdict(path, served, sizes):
    """What match_live.json says about the lane behind it, or None for every other file.

    A file that is rebuilt on every request carries a fresh updated_at whatever the lane did, so the age rule
    above cannot fail on it: the stamp moves with the mirror, not with the read. The flag the worker derives from
    the lane's own stamp is the only thing in this file that can say the lane stopped, and it is read here rather
    than trusting the file's age. Two shapes are accepted while the worker change is in flight: the old one is
    named and is not a failure, so this guard does not go red for a deploy it cannot control.
    """
    if os.path.basename(path) != LANE_FLAG_FILE or not isinstance(served, dict):
        return None
    state = served.get('lane_state')
    age = served.get('lane_age_s')
    beside = 'lane_state %s, lane_age_s %s' % (
        state if isinstance(state, str) else 'absent',
        age if isinstance(age, (int, float)) and not isinstance(age, bool) else 'absent')
    if 'lane_stale' not in served:
        return (path, 'lane flag not deployed',
                '%s; the served file carries content_stale and no lane_stale, so the worker that derives the lane '
                'flag is not published yet, and the flag it does carry is about base_updated_at - a stamp that '
                'stopped when the scheduled read stopped, not the lane' % sizes)
    said = served.get('lane_stale')
    if said is None:
        return (path, 'lane flag missing',
                '%s; the file carries lane_stale: null with %s, so the deployed worker cannot say whether the lane '
                'is alive' % (sizes, beside))
    if isinstance(state, str):
        expected = state != 'live'
    elif isinstance(age, (int, float)) and not isinstance(age, bool):
        expected = age > LANE_STALE_S
    else:
        expected = None
    if expected is not None and bool(said) != expected:
        return (path, 'lane flag disagrees',
                '%s; lane_stale is %s while %s, so the flag and the numbers printed beside it cannot both be right'
                % (sizes, json.dumps(said), beside))
    if said:
        return (path, 'lane flag stale',
                '%s; the file is served and the lane behind it is not reading: %s' % (sizes, beside))
    return (path, 'lane flag fresh', '%s; %s' % (sizes, beside))


def live_verdict(path, served, committed, sizes, now=None):
    """The verdict for a live file: how fresh it is, not whether its content moved. None for every other file."""
    ceiling = live_ceiling(path)
    if ceiling is None:
        return None
    flagged = lane_flag_verdict(path, served, sizes)
    if flagged is not None and flagged[1] in FAILING:
        return flagged
    now = now or datetime.datetime.now(datetime.timezone.utc)
    ages = {}
    for side, doc in (('served', served), ('committed', committed)):
        ages[side] = snapshot_age_minutes(doc, now)
    said = ', '.join('%s %s' % (side, 'carries no readable stamp' if age is None else '%.0f min old' % age)
                     for side, age in ages.items())
    stale = [side for side, age in ages.items() if age is None or age > ceiling]
    detail = '%s; %s; a live snapshot is measured by its age, not by whether its content moved (ceiling %d min)' % (
        sizes, said, ceiling)
    if stale:
        return (path, 'snapshot stale', '%s; %s past the %d-minute ceiling: the writer stopped, the file did not '
                'change' % (detail, ' and '.join(stale), ceiling))
    if flagged is not None:
        return (flagged[0], flagged[1], '%s; and the file itself is fresh, so the age rule cannot fail here: %s'
                % (flagged[2], said))
    return (path, 'live snapshot', detail)


def derived_verdict(path, served, committed, sizes, now=None):
    """A file the route builds itself: not comparable by content, but the repo's copy has an age worth reading."""
    if os.path.basename(path) not in DERIVED_BY_ROUTE:
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    minutes = snapshot_age_minutes(committed, now)
    hours = None if minutes is None else minutes / 60.0
    detail = ('%s; derived by the route from live state, not comparable with the committed file; the repo copy is %s'
              % (sizes, 'undated' if hours is None else '%.1f hours old' % hours))
    if hours is None or hours > REPO_COPY_STALE_HOURS:
        return (path, 'repo copy stale', '%s; past the %d-hour line, so a lane has stopped writing it'
                % (detail, REPO_COPY_STALE_HOURS))
    return (path, 'derived by the route', detail)


def compare(pair):
    """None when the two sides agree, else (path, verdict, detail)."""
    path, rel = pair
    local = open(os.path.join(ROOT, rel), 'rb').read()
    try:
        served = get('%s/v1/file/%s' % (WORKER, path))
    except urllib.error.HTTPError as e:
        why = refusal(e)
        if why:
            return (path, 'not served',
                    'served HTTP %d %s: the worker answered and refuses to serve %s, which is committed (%d bytes) - '
                    'published and invisible to the app' % (e.code, why, path, len(local)))
        return (path, UNMEASURED, 'served HTTP %d; nothing was compared, committed %d bytes'
                % (e.code, len(local)))
    except Exception as e:  # noqa: BLE001
        return (path, UNMEASURED, 'served: %s; nothing was compared, committed %d bytes' % (e, len(local)))
    sizes = 'served %d, committed %d bytes' % (len(served), len(local))
    if hashlib.sha256(served).hexdigest() == hashlib.sha256(local).hexdigest():
        return None
    try:
        s = json.loads(served)
    except Exception as e:  # noqa: BLE001
        return (path, 'unparseable', '%s; the served body is not JSON (%s)' % (sizes, e))
    try:
        c = json.loads(local)
    except Exception as e:  # noqa: BLE001
        return (path, 'unparseable', '%s; the committed file is not JSON (%s)' % (sizes, e))
    # Owner 2026-12-09 (parent): match_details/*.json carries a `written_at` that every rebuild rewrites, so a
    # 232-path sample reported 75 files as `content differs` when one leaf had moved (measured on
    # 2026_11_29_12_30_ys_582823_ys_67810243.json: /written_at 05:06:43Z vs 05:04:01Z, all 370 other values
    # identical). The stamp is dropped from the comparison and counted once in the summary; any other leaf that
    # differs still fails here. Ignoring a field is not the same as ignoring a file.
    if isinstance(s, dict) and isinstance(c, dict) and 'written_at' in s and 'written_at' in c:
        s_wo = {k: v for k, v in s.items() if k != 'written_at'}
        c_wo = {k: v for k, v in c.items() if k != 'written_at'}
        if canon(s_wo) == canon(c_wo):
            return (path, 'written_at only',
                    'served %s, committed %s' % (s.get('written_at'), c.get('written_at')))
    if canon(s) == canon(c):
        return (path, 'formatting only', sizes)
    if canon(s, True) == canon(c, True):
        return (path, 'stamp only', '%s; served updated %s, committed updated %s'
                % (sizes, stamp(s), stamp(c)))
    derived = derived_verdict(path, s, c, sizes)
    if derived:
        return derived
    live = live_verdict(path, s, c, sizes)
    if live:
        return live
    mismatch = window_mismatch(s, c)
    if mismatch:
        return (path, 'window mismatch', '%s; %s' % (sizes, mismatch))
    keyed = keyed_verdict(s, c, sizes)
    if keyed:
        return (path, keyed[0], keyed[1])
    if keyed_rows(s) is not None and keyed_rows(c) is not None:
        return (path, 'content differs', '%s; served updated %s, committed updated %s; the rows agree by key and '
                'the header does not' % (sizes, stamp(s), stamp(c)))
    vs, vc = values(s), values(c)
    detail = '%s; served updated %s, committed updated %s; values served %d, committed %d' % (
        sizes, stamp(s), stamp(c), vs, vc)
    if vs < vc:
        return (path, 'content lost', detail)
    return (path, 'content differs', detail)


NESTED_SAMPLE = 150
# Owner 2026-12-09 (parent): this guard ran on every push to main, and main takes a push every three minutes. At 150
# nested paths a run it cost ~146 requests a push - about 23,000 of the worker's 25,680 requests in one morning, spent
# re-proving paths a push does not change. It is not on push any more: it runs in .github/workflows/guards-worker.yml
# every 30 minutes, and the full 150-path rotation is a daily sweep (served-vs-committed-full.yml, 03:00Z).
# Owner 2026-12-09 (parent): "والعينة ١٠٠" - 100 nested paths a run. With 48 runs a day that is ~4,800 requests a day
# against a 100,000 plan, and every nested path is compared twice over inside a single day instead of once a day.
PUSH_SAMPLE = 100


def nested_slots(nested, size=NESTED_SAMPLE):
    """How many runs it takes to compare every nested path at `size` paths a run (1 when they all fit)."""
    return max(1, -(-len(nested) // size))


def nested_sample(pairs, slot, size=NESTED_SAMPLE):
    """The nested paths this run compares.

    Owner 2026-12-09 (parent): "الـguard ميعملش طلب لكل مسار. قارن manifest واحد أو etag أو عيّنة ثابتة - مش 1,804
    طلب." A fixed sample, rotating by the hour: one run costs `size` requests instead of 1,804, and every nested path
    is still compared within `nested_slots()` runs. A path whose manifest hash matches never reaches this at all.
    """
    nested = sorted(p for p, _ in pairs if '/' in p)
    k = nested_slots(nested, size)
    if k == 1:
        return set(nested)
    return {p for i, p in enumerate(nested) if i % k == (slot % k)}


def main(argv=None):
    # argv is explicit so a caller inside the repo (the tests) can run the check with no arguments and the defaults
    # that apply to it: parse_args(None) would read the caller's command line.
    ap = argparse.ArgumentParser(description='Compare every served path with the committed file.')
    ap.add_argument('--sample', type=int, default=PUSH_SAMPLE,
                    help='nested paths this run compares (default %d)' % PUSH_SAMPLE)
    ap.add_argument('--full', action='store_true',
                    help='compare the whole nested rotation in this run (%d paths)' % NESTED_SAMPLE)
    args = ap.parse_args(argv if argv is not None else [])
    size = NESTED_SAMPLE if args.full else max(1, args.sample)
    pairs, dirs = served_paths()
    print('route table: %d directory route(s) %s, %d root json files in the repo, %d paths to compare'
          % (len(dirs), dirs, len([p for p in pairs if '/' not in p[0]]), len(pairs)), flush=True)
    for _name, _why in sorted(REPO_ONLY.items()):
        print('repo-only: %s is not compared - %s' % (_name, _why), flush=True)
    try:
        known = manifest()
    except Exception as e:  # noqa: BLE001 - a manifest that cannot be read costs one request, never 1,893
        # Owner 2026-12-09 (parent): the wide fallback was the quota eating itself. /v1/files answered 429, this run
        # then asked for all 1,893 paths one at a time, and those requests are what kept the route at 429 for the
        # app. One request, then stop: nothing compared, nothing claimed.
        print('manifest: could not read %s/v1/files (%s) - no path fetched, this run stops here'
              % (WORKER, str(e)[:100]), flush=True)
        return V.could_not_read('check_served_matches_committed', '%s/v1/files' % WORKER, str(e)[:100])
    if not known:
        print('manifest: %s/v1/files answered with no file rows - no path fetched, this run stops here'
              % WORKER, flush=True)
        return V.could_not_read('check_served_matches_committed', '%s/v1/files' % WORKER,
                                'answered 200 with no file rows')
    nested = [p for p, _ in pairs if '/' in p]
    slots = nested_slots(nested, size)
    slot = datetime.datetime.now(datetime.timezone.utc).hour % slots
    sample = nested_sample(pairs, slot, size)
    targets = [p for p in pairs if '/' not in p[0] or p[0] in sample]
    print('nested sample: %d of %d directory paths this run (slot %d of %d), %d path(s) to compare'
          % (len(sample), len(nested), slot, slots, len(targets)), flush=True)
    rows = []
    done = 0
    fetched = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for row, did_fetch in pool.map(lambda p: compare_known(p, known), targets):
            done += 1
            fetched += 1 if did_fetch else 0
            if done % 200 == 0:
                print('  ... %d/%d compared, %d fetched, %d differ' % (done, len(targets), fetched, len(rows)),
                      flush=True)
            if row is not None:
                rows.append(row)
    print('manifest: %d file(s) known, %d of %d compared without a fetch, %d request(s) this run'
          % (len(known), len(targets) - fetched, len(targets), 1 + fetched), flush=True)
    # Owner 2026-12-09 (parent 13:35Z): the payload check runs on the route the app reads, after the file
    # comparison and outside it. A stale payload does not make a single file wrong - it makes every verdict in
    # this run worth less, which is why it is a row and a failure of its own.
    drift = drift_probe()
    if drift is not None:
        rows.append(drift)
    if not rows:
        # Parent 2026-12-16 14:13 (Cairo): no row and no target is not a pass. "every served path compared matches
        # the committed file (0 compared)" is vacuously true and reads as green: a route table that produced nothing
        # to compare says the run measured nothing, which is the same verdict as a manifest it could not read.
        # Measured today: a guard that cannot measure and passes is what let six differing modules stay invisible.
        if not targets:
            print('nothing to compare this run: the route table produced no path - nothing was measured, '
                  'so this is not a pass', flush=True)
            return V.could_not_read('check_served_matches_committed', '%s/v1/files' % WORKER,
                                    'the route table produced no comparable path')
        print('every served path compared matches the committed file (%d compared)' % len(targets))
        return 0
    failing = [r for r in rows if r[1] in FAILING]
    unmeasured = [r for r in rows if r[1] == UNMEASURED]
    # Owner 2026-12-09 (parent): one line for the rebuild stamp, not 75. The detail of each is not worth a row;
    # what matters is that a rewrite happened and how many files it touched.
    restamped = [r for r in rows if r[1] == 'written_at only']
    if restamped:
        print('  %-46s %-16s %d file(s) differ only in written_at (a rebuild stamp, not content)'
              % ('match_details/*', 'restamped', len(restamped)))
    for path, verdict, detail in sorted(rows):
        if verdict == 'written_at only':
            continue
        print('  %-46s %-16s %s' % (path, verdict, detail))
    print()
    return V.counted('check_served_matches_committed', len(targets) - len(unmeasured), len(targets), failing,
                     why='the worker did not answer')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""Re-read the score of a finished fixture whose row carries no read stamp.

Owner 2026-12-15 (parent). Measured on `match_center.json` (generated 2026-12-15T11:34:47Z): 410 finished rows, 176
carry `score_read_at_utc`, 234 carry a score and no read stamp at all. 233 of those 234 carry
`reads.score.read_at_utc` equal to the row's own `read_at_utc` to the second, with reader "unknown" - the row clock
put in a field named for a read, built by `published_state.shape_row` out of `read_at_utc`. So they are not reads:
nothing has read those rows since the field existed, and 163 of them carry today's build stamp, which is why a
reader that trusts the row clock calls them fresh.

What this lane is for: the two numbers the owner measures are `finished rows carrying score_read_at_utc` (must rise
from 176) and the age of the oldest read. A parser fix that never reaches a finished row is a fix the screen does not
show, and a sweeper ordered by a clock that does not exist cannot order anything.

The rules, as the owner set them:

* **Six slots a cycle, and they are the last six of the cycle.** A slot that could have gone to a live or upcoming
  fixture is not a slot this lane may take. The pick list refuses every row whose status is not `finished` and every
  row whose kickoff has not passed, so the lane cannot starve a live read by construction. Every run prints the slots
  it took, the rows it took them for, and how many slots were empty.
* **The record is written after every read, not at the end of the run.** A run that is cancelled by the lane's
  concurrency keeps nothing it wrote at the end, so a sweep that read six rows and lost them is worse than no sweep:
  the number says work happened and the tree says it did not. Each read is written to the record file the moment it
  lands, and `--push` commits and pushes that file per read, so a cancelled run keeps what it already read.
* **The stamp lands on the centre row, in the same read.** This lane writes a read record and never edits
  `match_center.json` - the lane that owns the centre applies it (`apply_score_sweep`), which goes through
  `name_the_page_a_lane_score_was_read_from`, the one function that writes `score_read_at_utc`. A sweeper that reads
  sixty rows a run while the measured number stays where it was is a sweeper that works and a number that lies.
* **Order**: rows with no stamp first, oldest kickoff first - they have no clock to sort by, and the first read gives
  them one. Then rows that already carry a stamp, oldest read first.

    python3 scripts/sweep_finished_scores.py                # two slots
    python3 scripts/sweep_finished_scores.py --slots 0 --dry-run   # what the queue looks like, no read
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.environ.get('REPO_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'score_sweep_reads.json')
C365 = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21'
GAME = 'https://webws.365scores.com/web/game/?' + C365 + '&gameId=%s'
PAUSE_S = 0.4
SLOTS = 6
# 2026-12-18 (parent 11:30 EET): a row read once and stamped is not taken again for at least 24 hours. Measured on
# the last 120 sweeper runs: one row was re-read eighteen times and three more nine times, while eleven rows with a
# score sat with no clock at all. Re-reading a stamped row every cycle is requests spent on nothing, and on a public
# endpoint it is also how an address gets noticed.
REST_H = 24


def load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def read_game(gid, timeout=25):
    req = urllib.request.Request(GAME % gid, headers={'User-Agent': 'Mozilla/5.0 (compatible; madrid-feed/1.0)'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return (json.load(r) or {}).get('game') or {}


def _instant(s):
    try:
        return time.mktime(time.strptime(str(s)[:19], '%Y-%m-%dT%H:%M:%S'))
    except (TypeError, ValueError):
        return None


def has_score(row):
    return isinstance(row.get('score_home'), int) and isinstance(row.get('score_away'), int)


def pick(centre, ids, slots=SLOTS, now=None, rest_hours=REST_H):
    """(rows to read, refused, queue length) - the last two slots of the cycle, never a live one.

    `refused` counts the rows a live or upcoming read owns: a row that is not finished, or whose kickoff has not
    passed. It is reported every run, and it is a defect in this function if it is ever non-zero for a row this lane
    would otherwise have picked - a slot taken from a live match is a screen that shows a stale score for the fixture
    the user is watching.
    """
    now = now if now is not None else time.time()
    unstamped, stamped, refused, no_id, resting = [], [], 0, 0, 0
    for row in centre.get('matches') or []:
        key = str(row.get('match_key') or '')
        if not key or not has_score(row):
            continue
        finished = str(row.get('status') or '').strip().lower() == 'finished'
        ko = _instant(row.get('kickoff_utc'))
        if not finished or ko is None or ko > now:
            # not this lane's row: a live match, a fixture still to play, or a row with no clock at all
            if has_score(row) and not finished:
                refused += 1
            continue
        gid = (ids.get(key) or {}).get('game_365_id')
        if not gid:
            # 2026-12-18 (parent 11:30 EET): this was a silent `continue`, and it is why the sweeper re-read one row
            # eighteen times while eleven rows sat with no clock. Ten of those eleven have no game id in
            # data/fixture_365_ids.json, so they never entered the queue at all - the unstamped list was empty and the
            # six slots went to rows that were already stamped. A row this lane cannot read is a fact the run has to
            # say out loud, or the queue looks healthy while it is blind.
            no_id += 1
            continue
        stamp = _instant(row.get('score_read_at_utc'))
        if stamp is None:
            unstamped.append((ko, key, gid))
        elif rest_hours and (now - stamp) < rest_hours * 3600:
            # a row read a moment ago is not due again; re-reading it spends a request and teaches nothing
            resting += 1
        else:
            stamped.append((stamp, key, gid))
    unstamped.sort()
    stamped.sort()
    # an unstamped row is not 'earlier' than a stamped one, it is a different kind of work: it has no clock to sort
    # by, and the first read gives it one. They go first, and a stamped row only fills a slot nothing else wants.
    queue = unstamped + stamped
    return queue[:slots], refused, len(queue), no_id, resting


def _write_record(path, reads, failed, counts):
    """Write the record now, atomically, so a run that dies here keeps every read it already made."""
    doc = {'schema': 1,
           'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'note': ('the score of a finished fixture re-read from 365scores\' public game page, for rows whose centre '
                    'row carries no score_read_at_utc. The centre is not edited here: the lane that owns it applies '
                    'this record, and only when the page states the same score the row already publishes. The file is '
                    'rewritten after every read, so a cancelled run keeps what it read.'),
           'counts': counts, 'reads': reads, 'failed': failed}
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, path)
    return doc


def _commit_and_push(path, key):
    """One commit per read, so the read is in the tree before the next one starts. Best effort: a push that fails
    leaves the read in the local file, and the lane's own commit step picks it up."""
    rel = os.path.relpath(path, ROOT)
    cmds = [['git', 'add', '--', rel],
            ['git', '-c', 'user.name=kickoff-queue', '-c', 'user.email=kickoff-queue@users.noreply.github.com',
             'commit', '-q', '-m', 'finished-score sweep: read %s' % key],
            ['git', 'push', '-q']]
    for cmd in cmds:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print('  push per read: %s failed (%s)' % (' '.join(cmd[:2]), (r.stderr or '').strip()[:120]))
            return False
    return True


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--slots', type=int, default=SLOTS)
    ap.add_argument('--pause', type=float, default=PAUSE_S)
    ap.add_argument('--dry-run', action='store_true', help='print the queue and read nothing')
    ap.add_argument('--push', action='store_true',
                    help='commit and push the record after every read, so a cancelled run keeps what it read')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--ids', default=os.path.join(ROOT, 'data', 'fixture_365_ids.json'))
    # 2026-12-18 (parent 11:30 EET): "a row read once and stamped is not taken again for at least 24 hours".
    ap.add_argument('--rest-hours', type=float, default=REST_H)
    a = ap.parse_args(argv)

    centre = load(a.centre)
    ids = (load(a.ids) or {}).get('fixtures') or {}
    todo, refused, queue_len, no_id, resting = pick(centre, ids, a.slots, rest_hours=a.rest_hours)
    print('queue: %d finished row(s) due | slots taken: %d of %d | empty slots: %d | live or upcoming rows refused: %d'
          % (queue_len, len(todo), a.slots, a.slots - len(todo), refused))
    if no_id:
        print('WARN %d finished row(s) with a score and no clock cannot be swept: no game_365_id in the id map'
              % no_id)
    if resting:
        print('resting: %d stamped row(s) read inside the last %d h, not due again'
              % (resting, a.rest_hours))
    print('rows: %s' % (', '.join(k for _t, k, _g in todo) or 'none'))
    if a.dry_run:
        return 0

    reads, failed = {}, []
    counts = {'queue': queue_len, 'slots': a.slots, 'taken': 0, 'failed': 0,
              'empty_slots': a.slots, 'live_or_upcoming_refused': refused}
    for _t, key, gid in todo:
        try:
            game = read_game(gid)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, OSError) as e:
            failed.append({'match_key': key, 'game_365_id': gid, 'error': str(e)[:120],
                           'read_attempt': {'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                            'url': GAME % gid, 'outcome': 'failed'}})
            counts['failed'] = len(failed)
            # a slot spent on a failed read was used, not empty: 'nothing to read' and 'tried and failed' are two
            # different facts, and the failed list already names the second one
            counts['empty_slots'] = max(0, a.slots - len(reads) - len(failed))
            _write_record(a.out, reads, failed, counts)
            continue
        _h = (game.get('homeCompetitor') or {}).get('score')
        _aw = (game.get('awayCompetitor') or {}).get('score')
        at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        reads[key] = {'match_key': key, 'game_365_id': gid,
                      'score_home': int(_h) if isinstance(_h, (int, float)) else None,
                      'score_away': int(_aw) if isinstance(_aw, (int, float)) else None,
                      'source_url': GAME % gid, 'read_at_utc': at,
                      'read_attempt': {'at': at, 'url': GAME % gid, 'outcome': 'read'}}
        counts['taken'] = len(reads)
        counts['empty_slots'] = max(0, a.slots - len(reads) - len(failed))
        _write_record(a.out, reads, failed, counts)
        print('  read %s -> %s (record written)' % (key, reads[key]['read_at_utc']))
        if a.push and not _commit_and_push(a.out, key):
            print('  read %s kept in the local record; the lane commit will carry it' % key)
        if a.pause:
            time.sleep(a.pause)

    _write_record(a.out, reads, failed, counts)
    print('read %d of %d slot(s) | failed %d | wrote %s' % (len(reads), a.slots, len(failed), a.out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

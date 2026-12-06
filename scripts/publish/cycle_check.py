#!/usr/bin/env python3
"""Assert that a cycle actually finished, instead of exiting clean on a half-run.

Parent 2026-12-05 14:50: the fast chain was `refresh && build && build && stamp` with no publish
step, and every step exited zero, so a run that produced nothing looked like a run that produced
something. This is the completeness assertion: it reads match_live.json back out of main and fails
loudly (exit 1) unless the file is from THIS cycle and every live row carries a numeric minute.

Usage: python3 cycle_check.py <cycle_start_epoch_seconds>
       (epoch = `date +%s` taken at the start of the cycle)
"""
import json
import re
import subprocess
import sys
import datetime

CLONE = '/downloads/.mr_repo'
HOLD = ('انتهاء الشوط الأول', 'انتهاء المباراة', 'نهاية الشوط الأول', 'نهاية المباراة')
NUM = re.compile(r"^\d+(\+\d+)?'$")


def git(*args, raw=False):
    r = subprocess.run(['git', '-C', CLONE] + list(args), capture_output=True)
    if r.returncode != 0:
        raise SystemExit('git %s failed: %s' % (' '.join(args), r.stderr.decode()[-400:]))
    return r.stdout if raw else r.stdout.decode().strip()


def main():
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    subprocess.run(['git', '-C', CLONE, 'fetch', '--depth', '1', '--filter=blob:none',
                    'origin', 'main'], capture_output=True)
    head = git('rev-parse', 'origin/main')
    d = json.loads(git('cat-file', '-p', '%s:match_live.json' % head, raw=True))

    upd = d.get('updated_at') or ''
    try:
        ts = datetime.datetime.strptime(upd[:19], '%Y-%m-%dT%H:%M:%S').replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except Exception:
        raise SystemExit('CYCLE_INCOMPLETE match_live.json has no readable updated_at (%r) at %s'
                         % (upd, head[:12]))
    if start and ts < start - 90:
        # 2026-12-06 01:00Z (parent: cycle_stamp moves to the control server, a file's stamp is its own
        # content-change time): a cycle that rebuilt the file and found nothing new publishes nothing,
        # and the stamp correctly does NOT move. That is complete, not incomplete - so compare CONTENT
        # (stamp fields excluded) before failing: same content means there was nothing to publish.
        import hashlib
        sys.path.insert(0, '/downloads')
        import lane_ledger
        local_key = lane_ledger.content_key('match_live.json')
        pub_body = {k: v for k, v in d.items() if k not in lane_ledger.STAMP_FIELDS}
        pub_key = hashlib.sha256(json.dumps(pub_body, ensure_ascii=False, sort_keys=True,
                                            separators=(',', ':')).encode('utf-8')).hexdigest()
        if local_key and local_key == pub_key:
            print('CYCLE_UNCHANGED content identical to main (%s), nothing to publish; updated_at %s'
                  % (head[:12], upd))
        else:
            raise SystemExit('CYCLE_INCOMPLETE match_live.json updated_at %s is older than this cycle '
                             '(started %sZ) AND its content differs from main - the publish step did not '
                             'run, or ran on a stale file'
                             % (upd, datetime.datetime.utcfromtimestamp(start).strftime('%H:%M:%S')))

    live = [r for r in d.get('rows', []) if r.get('status') == 'live']
    bad = []
    for r in live:
        m = (r.get('minute') or '')
        if m is None or (isinstance(m, str) and not m.strip()):
            # 2026-12-05 15:17: an ABSENT minute is honest (the ticks worker has not ticked that
            # fixture for >240 s, so apply_ticks_minute clears it). What must never ship is a status
            # string in the minute field ("الشوط الأول"), which is what the parent saw at 14:48.
            continue
        if isinstance(m, str) and m.strip() in HOLD:
            continue
        if not (isinstance(m, str) and NUM.match(m.strip())):
            bad.append((r.get('match_key'), m))
    if bad:
        raise SystemExit('CYCLE_INCOMPLETE %d live row(s) without a numeric minute (ticks apply '
                         'skipped or too stale): %s'
                         % (len(bad), '; '.join('%s=%r' % b for b in bad)))

    # 2026-12-05 15:08 (parent): a row whose kickoff passed more than the grace and whose status is
    # still not_started is wrong by arithmetic alone - no second source needed.
    nowts = datetime.datetime.now(datetime.timezone.utc)
    stale_ko = []
    for r in d.get('rows', []):
        if r.get('status') != 'not_started':
            continue
        ko = (r.get('kickoff_utc') or '')[:19]
        try:
            k = datetime.datetime.strptime(ko, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=datetime.timezone.utc)
        except Exception:
            continue
        if (nowts - k).total_seconds() > 300:
            stale_ko.append((r.get('match_key'), int((nowts - k).total_seconds() / 60)))
    if stale_ko:
        raise SystemExit('CYCLE_INCOMPLETE %d row(s) still not_started past kickoff + 5 min: %s'
                         % (len(stale_ko), '; '.join('%s (%d min)' % x for x in stale_ko)))

    print('CYCLE_OK commit %s updated_at %s live %d minutes %s'
          % (head[:12], upd, len(live), ','.join(r.get('minute') or '-' for r in live)))


if __name__ == '__main__':
    main()

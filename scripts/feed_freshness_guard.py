#!/usr/bin/env python3
"""A feed that stopped rebuilding looks exactly like a feed with nothing to say. This tells them apart.

What it costs the worker (2026-12-12, parent): ONE request per run at the default --target (match_details reads
/v1/file/match_details/index.json). --target all is two, and --target match_center is one. It runs in
guards-worker.yml, the lane for guards that read the worker, and never on a push.

Parent 2026-12-11 06:47: "حد ٩٠ دقيقة على generated_at بتاع الملف المخدوم من الـworker، مش المحلى. المحلى بيقول إنه
اتكتب، والمخدوم هو اللى مصطفى شايفه. والرسالة تقول العمر بالدقايق والملف والوقت. ويبقى warning فى دورة البناء
وفailure فى دورة النشر."

Why it exists: from 03:29Z to 06:47Z on 2026-12-11 the details builder raised KeyError on its first row (55557fcbb
added two fields to HAS_FIELDS and not to `field_reads`) and nothing said so. The run was green - the push is
wrapped in `|| echo` - and the served index sat at 03:29:10Z for three hours while the lane was reported quiet.
Every number the details watch measured in that window described a three-hour-old file.

The age is measured on the file the worker serves, never on a local copy: a local file proves something wrote it,
not that anyone can see it. The message names the file, the age in minutes and the time it was generated, so the
line in the log is the finding and not a word for it.

The same age is measured on `match_center.json`, because that is the file that was actually late: on 2026-12-11
the centre the worker served was 2h43m behind the channels file while every run reported success. Both files are
read from the worker, and both carry their own age, so a stale centre and a stale details feed are told apart.

Exit 0 when the feed is fresh (a build cycle may proceed), 1 when it is older than the limit in publish mode and
whenever a served file cannot be read at all. Usage:
  feed_freshness_guard.py [--target match_details|match_center|all] [--url URL|--index FILE]
                          [--max-age-minutes 90] [--mode build|publish] [--now ISO]
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request

BASE = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/'
TARGETS = {
    'match_details': ('match_details/index.json', BASE + 'match_details/index.json'),
    'match_center': ('match_center.json', BASE + 'match_center.json'),
}
DEFAULT_MAX_AGE_MIN = 90


def read_index(url=None, path=None, timeout=20):
    if path:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def parse_utc(value):
    if not value:
        return None
    try:
        t = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if t.tzinfo is None:
        return None
    return t.astimezone(dt.timezone.utc)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', choices=('match_details', 'match_center', 'all'), default='match_details')
    ap.add_argument('--url', default=None, help='override the served url (one target only)')
    ap.add_argument('--index', default=None, help='a local file instead of the served one (tests, forensics)')
    ap.add_argument('--max-age-minutes', type=int, default=DEFAULT_MAX_AGE_MIN)
    ap.add_argument('--mode', choices=('build', 'publish'), default='build')
    ap.add_argument('--now', default=None)
    a = ap.parse_args(argv)

    now = parse_utc(a.now) or dt.datetime.now(dt.timezone.utc)
    names = list(TARGETS) if a.target == 'all' else [a.target]
    failed = False
    for name in names:
        label, url = TARGETS[name]
        if a.url:
            url = a.url
        try:
            doc = read_index(url, a.index)
        except (OSError, ValueError, urllib.error.URLError) as e:
            print('FAIL %s could not be read at all (%s): %s - a feed nobody can read is not a feed that is up to '
                  'date' % (label, a.index or url, type(e).__name__))
            failed = True
            continue
        # match_center.json carries `updated_at` and no `generated_at`; the age is read from whichever the file
        # actually states, and the field it came from is named in the line so the reader can check it.
        stamp_field = 'generated_at' if doc.get('generated_at') else 'updated_at'
        gen = parse_utc(doc.get(stamp_field))
        if gen is None:
            print('FAIL %s carries no readable generated_at or updated_at (%r): its age cannot be measured, and an '
                  'unmeasured age is not a fresh one' % (label, doc.get('generated_at') or doc.get('updated_at')))
            failed = True
            continue
        age_min = int((now - gen).total_seconds() // 60)
        if age_min <= a.max_age_minutes:
            print('ok   %s %s %sZ, %d minutes old, limit %d (%s)'
                  % (label, stamp_field, gen.strftime('%Y-%m-%dT%H:%M:%S'), age_min, a.max_age_minutes, a.mode))
            continue
        line = ('%s says %s %sZ and is %d minutes old, past the %d-minute limit; the served feed is not being '
                'rebuilt (%s). Nothing in this file describes the last %d minutes.'
                % (label, stamp_field, gen.strftime('%Y-%m-%dT%H:%M:%S'), age_min, a.max_age_minutes, a.mode, age_min))
        if a.mode == 'publish':
            print('FAIL ' + line)
            failed = True
        else:
            print('WARN ' + line)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

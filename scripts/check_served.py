#!/usr/bin/env python3
"""Ask the worker what it actually serves, and fail when a published path is not a feed.

Why this exists (2026-12-08): the data worker answers every path outside /v1/file/ with a 200 and
the 11-byte body "madrid-live". A consumer that guesses a path therefore gets a 200 and nothing
alarms - a lane spent an hour on that, and the details lane reported the feeds as broken while they
were fine. A 200 with junk is worse than a 404, because every check that only asks "did it answer"
says yes.

So a path counts as served only when all four hold:
  * the status is 200
  * the content type is JSON
  * the body is at least as big as that file could plausibly be (the catch-all is 11 bytes)
  * the body parses as JSON

And one negative check: a path that does not exist must answer 404 with a JSON body whose ok is false
and whose error is one of the two codes the worker uses for a name it does not serve. The 404 is what
proves a catch-all has not moved in front of /v1/file/, which is the failure mode that would make every
positive check pass while the app got junk. The error string is reported and not required: the worker
picks between unknown_file and not_published per request, measured 6 and 2 across eight reads of the
same absent URL, so requiring one of them failed this check four runs in a row on a path that does not
exist while all sixteen real paths answered (owner 2026-12-08, parent).

A path this check expects, which the worker refuses with its own `unknown_file`/`not_published` body, is
`route_registered_file_missing`: named, printed with the error the worker gave, and set aside instead of
failing the run. Owner 2026-12-09 (parent): "حارس عمره ما نجح مش حارس - ده أعمى بيقول إنه شايف." One
phantom entry in the worker's route table (`ys_lineups.json`, deleted from the repo by 64ec09c98, answered
`unknown_file` by the worker) failed this check on every run since it moved into guards-worker.yml, so the
other paths it does measure never showed a green verdict at all. A guard that is red for a reason that is not
the file teaches everyone to ignore it. The entry is not deleted silently: it is printed under its own name
with its owner, so the route table has to answer for it.

Exit 1 with one line per failure; exit 0 when everything answers, including when a registered path is refused
(that is printed and does not fail the run). --base and --paths override the worker and the list, so this can
be pointed at a staging worker or at a single file.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold, the same one the merge resolves names with
from net_url import quote_url  # noqa: E402  a url that carries text is quoted before it reaches the network

BASE = 'https://madrid-live.mostafahassan1582000.workers.dev/v1/file/'

# path -> the smallest body that could still be that feed. Roughly a third of the size on
# 2026-12-08, so ordinary growth and ordinary trimming both pass and a truncated or missing file
# does not. The catch-all body is 11 bytes, so every floor here is far above it.
FEEDS = [
    ('state.json', 4000),
    ('match_center.json', 200000),
    ('match_stats.json', 500000),
    ('match_events.json', 200000),
    ('match_details/index.json', 100000),
    ('match_h2h.json', 100000),
    # 2026-12-08 (parent 06:31Z): this floor is also the reason a compact live feed cannot reuse this path. The
    # check is right - a truncated body must fail - but a floor is only correct for the shape it was measured on.
    # The root /live_ticks.json is 1,741,493 bytes and events, subs and cards are 88.5% of it, so a score-only body
    # would be about 200 KB and this number would read it as truncated. If a compact feed is ever served here, the
    # floor has to become per-path, one per shape. Do not lower this one to make a smaller body pass: that removes
    # the only thing standing between a half-written file and the app.
    ('live_ticks.json', 300000),
    ('competition_scorers.json', 50000),
    ('competition_standings.json', 50000),
    ('team_blocks_index.json', 5000),
    ('news.json', 20000),
    ('cycle_stamp.json', 200),
    ('channels_frequencies.json', 10000),
    ('crests_by_id.json', 20000),
    # 2026-12-09: `ys_lineups.json` was deleted from the repo by 64ec09c98 ("remove a file nothing reads"),
    # so the worker answers unknown_file for it and this check failed every run on a file that no longer exists.
    # The entry comes back the day the file does; until then requiring it is a stale assertion, not a check.
]

# A path nobody publishes. It must 404. If it answers 200, something is answering for the worker.
ABSENT_ERRORS = ('unknown_file', 'not_published')
ABSENT = '__serve_check_absent__.json'
ATTEMPTS = 2
TIMEOUT = 25


def fetch(url):
    """(status, content_type, body bytes). One retry on a network error or a 5xx."""
    last = None
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(3)
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': 'arda-serve-check/1'})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.headers.get('content-type') or '', r.read()
        except urllib.error.HTTPError as e:
            body = b''
            try:
                body = e.read()
            except Exception:
                pass
            last = (e.code, e.headers.get('content-type') or '', body)
            if e.code < 500:
                return last
        except Exception as e:                                  # noqa: BLE001 - network, DNS, timeout
            last = (0, '', str(e).encode())
    return last


def refusal_of(body):
    """The worker's own word when it refuses a name it does not serve, else None.

    Owner 2026-12-09 (parent): the same body that proves the catch-all has not moved also says which paths the
    route table still lists and the worker will not serve. That is a fact about the route table, not about the
    file, and it must not share the failure path with a truncated feed.
    """
    try:
        doc = json.loads(body.decode('utf-8'))
    except Exception:                                           # noqa: BLE001 - not JSON is not a refusal
        return None
    if isinstance(doc, dict) and doc.get('ok') is False and doc.get('error') in ABSENT_ERRORS:
        return str(doc.get('error'))
    return None


def check_one(base, path, floor):
    """('ok', None) / ('bad', [lines]) / ('refused', the worker's error)."""
    status, ctype, body = fetch(base + path)
    if status == 0:
        return ('bad', ['%s: no answer (%s)' % (path, body.decode('utf-8', 'replace')[:200])])
    err = refusal_of(body)
    if err:
        # Owner 2026-12-09 (parent): "الفرق بين متغطي ومتبرهن هو اللي بيمنع غلط زي ده." This branch is covered by
        # tests and was NOT exercised by a live run on the day it was written, because the one path that used to
        # reach it (ys_lineups.json) had already been deleted from the FEEDS list. A branch only a test has walked
        # is a claim, not a measurement - say so in the report instead of calling the guard green.
        return ('refused', err)
    bad = []
    if status != 200:
        bad.append('%s: HTTP %s' % (path, status))
    if 'json' not in ctype.lower():
        bad.append('%s: content-type %r is not JSON' % (path, ctype))
    if len(body) < floor:
        bad.append('%s: %d bytes, below the %d this file cannot be smaller than (body starts %r)'
                   % (path, len(body), floor, body[:60]))
    try:
        json.loads(body.decode('utf-8'))
    except Exception as e:                                      # noqa: BLE001 - any parse failure
        bad.append('%s: does not parse as JSON (%s)' % (path, e))
    return ('bad', bad) if bad else ('ok', None)


def _rid(name):
    return ar.fold(name, form=None, keep=r'[^0-9a-z\u0600-\u06ff]+')


def unlabelled_channel_rows(base):
    """Rows on the SERVED channels file that name a registry channel and carry no id, named one per line.

    Pipeline parent 2026-12-11: the id repair inside `channel_merge.collapse_one_row_per_channel` runs on the visible
    rows only, so 245 of 1051 published rows carried fields no pass ever touched. Three of them named «المغربية
    الرياضية» with no channel id while the registry held it under the same folded name and the `pairs[]` row on the
    same match carried it already. The fill pass (`fill_channel_ids_on_every_row`) closes that on the next cycle.

    This check reads what was SERVED, not what was committed, and that is the point: the committed file is only
    rebuilt by a run that comes after the push, so an assertion against it is red exactly when the code is right. A
    guard that can only pass after deploy belongs after the deploy.
    """
    bad = []
    for path in ('match_channels.json', 'channels_frequencies.json'):
        status, _ctype, body = fetch(base + path)
        if status != 200:
            return ['%s: could not read the served file to check channel ids (HTTP %s)' % (path, status)]
        try:
            doc = json.loads(body.decode('utf-8')) or {}
        except Exception as e:                                  # noqa: BLE001
            return ['%s: does not parse (%s)' % (path, e)]
        if path == 'channels_frequencies.json':
            registry = doc
        else:
            channels = doc
    by_name = {}
    for c in registry.get('channels') or []:
        if not c.get('channel_id'):
            continue
        for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
            if s:
                by_name.setdefault(_rid(s), c['channel_id'])
        by_name.setdefault(_rid(c['channel_id']), c['channel_id'])
    for m in channels.get('matches') or []:
        for key in ('broadcasts', 'pairs'):
            for e in m.get(key) or []:
                if not isinstance(e, dict) or e.get('channel_id') or e.get('channel_id_state'):
                    continue
                want = by_name.get(_rid(e.get('channel')))
                if want:
                    bad.append('%s names the registry channel %s and carries no channel_id (%s)'
                               % (m.get('match_key'), want, e.get('channel')))
    return bad


def main():
    base = BASE
    feeds = FEEDS
    for i, a in enumerate(sys.argv):
        if a == '--base':
            base = sys.argv[i + 1]
            if not base.endswith('/'):
                base += '/'
        if a == '--paths':
            feeds = [(p, 1024) for p in sys.argv[i + 1].split(',') if p]

    failures = []
    refusals = []
    for path, floor in feeds:
        kind, payload = check_one(base, path, floor)
        if kind == 'refused':
            refusals.append((path, payload))
        elif kind == 'bad':
            failures += payload

    status, ctype, body = fetch(base + ABSENT)
    if status != 404:
        failures.append('%s: expected 404 for a path that does not exist, got %s (%r) - something is '
                        'answering every path, so a 200 from this worker proves nothing'
                        % (ABSENT, status, body[:60]))
    else:
        try:
            doc = json.loads(body.decode('utf-8')) or {}
        except Exception:                                       # noqa: BLE001
            failures.append('%s: 404 but the body is not JSON (%r)' % (ABSENT, body[:80]))
        else:
            err = doc.get('error')
            if doc.get('ok') is not False or err not in ABSENT_ERRORS:
                failures.append('%s: 404 but the body is not a refusal this worker writes (ok=%r error=%r, %r)'
                                % (ABSENT, doc.get('ok'), err, body[:60]))
            else:
                print('a path that does not exist answers 404 with error %s' % err)

    # the served file's own fields, not only its size and its shape: a row can answer 200, parse, clear its floor
    # and still carry a field no pass ever filled.
    unlabelled = unlabelled_channel_rows(base)
    failures += unlabelled

    print('%d paths checked against %s' % (len(feeds), base))
    for path, err in refusals:
        print('route_registered_file_missing %s: the worker answers %r for a path this check expects, so nothing '
              'was measured for it - named and set aside, not a publish failure; owner: the worker route table'
              % (path, err))
    for f in failures:
        print('FAIL %s' % f)
    if failures:
        print('%d failure(s)' % len(failures))
        return 1
    if refusals:
        print('every other published path answers 200, JSON, at least its floor, and parses; a missing path 404s; '
              '%d registered path(s) refused by the worker and named above' % len(refusals))
        return 0
    print('every published path answers 200, JSON, at least its floor, and parses; a missing path 404s')
    return 0


if __name__ == '__main__':
    sys.exit(main())

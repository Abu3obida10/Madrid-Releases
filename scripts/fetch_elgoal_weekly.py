#!/usr/bin/env python3
"""Fetch the weekly commentator table and write the snapshot the centre lane reads.

Owner 2026-12-10 (parent): `elgoal_weekly.py` is a complete reader - `parse_page`, `match`, `apply`, `load` - and
`build_match_center.py` calls `elgoal_weekly.apply(...)` on every build. Nothing fetched the page. The module has no
network code and no `__main__`, no workflow named it, and `pipeline/elgoal_weekly.json` sat at 2026-12-09T22:16:00Z
while every centre build reported success: a reader reading a memory nobody refreshed.

This is the missing half, and it fails loudly. A fetch that cannot happen does not leave the old snapshot looking
current: the previous rows stand (they are still the last thing the page said) and the file carries `fetch_failed`
with the time, the attempt count and the error, which `channels_age_guard.py` turns into a red run once the
snapshot is older than its cadence.

One GET per run. `--page` replays a saved page instead, so the parse path is testable without the network.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import elgoal_weekly  # noqa: E402  (the reader that already exists; this file only supplies the page)
from net_url import quote_url  # noqa: E402  a url that carries text is quoted before it reaches the network

SNAPSHOT = elgoal_weekly.SNAPSHOT
SOURCE_URL = elgoal_weekly.SOURCE_URL
UA = 'madrid-live-bot/1.0 (+https://github.com/Abu3obida10/Madrid-Releases; one request per run)'


def arg(argv, name, default=None):
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + '='):
            return a.split('=', 1)[1]
    return default


def stamp():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


LAST_RESPONSE = {}

# Words a challenge or a block leaves in the markup. Presence is a fact to record, never something to work around:
# the owner's rule is that nothing sits behind a protection or a login and no captcha is solved.
BLOCK_MARKERS = ('cf-challenge', 'challenge-platform', 'captcha', 'just a moment', 'attention required',
                 'cf-browser-verification', '__cf_chl', 'access denied', 'forbidden')


def say_why_it_parsed_to_nothing(html, page_path=None):
    """What came back, in facts, on stderr - never the body itself.

    Owner 2026-12-16 20:57 (parent): the auditor read the same page at 18:46Z and got 110 rows over 7 days, so the
    source answers and the difference is the environment. This prints the facts that tell the two apart - status,
    size, content type, and whether the markup carries a challenge - and stops there.
    """
    low = (html or '').lower()
    hit = [m for m in BLOCK_MARKERS if m in low]
    resp = LAST_RESPONSE or {}
    raw_len = resp.get('bytes')
    if raw_len is None:
        raw_len = len((html or '').encode('utf-8'))
    sys.stderr.write('elgoal: the page parsed to zero rows\n')
    sys.stderr.write('elgoal: source=%s\n' % ('a local --page file' if page_path else SOURCE_URL))
    sys.stderr.write('elgoal: http_status=%s content_type=%s bytes=%s decoded_chars=%d\n'
                     % (resp.get('status') if resp.get('status') is not None else 'not fetched',
                        resp.get('content_type') or 'not fetched',
                        raw_len, len(html or '')))
    sys.stderr.write('elgoal: block_markers=%s\n' % (', '.join(hit) if hit else 'none'))
    # 2026-12-18 (parent 09:36 EET): a 20 byte answer from the runner against 227,854 bytes from a laptop is an
    # environment fault, and the facts that tell them apart are the ones a short body carries: which server, which
    # edge node, what the body starts with. The rule against logging the body was written to stop a page being
    # copied into a log, not to stop a fault being diagnosable - so this prints only under a kilobyte, where there
    # is no page to copy, and never for a body that parsed.
    if (resp.get('bytes') or 0) < 1024:
        sys.stderr.write('elgoal: short_body server=%s cf_ray=%s head=%r\n'
                         % (resp.get('server') or 'none', resp.get('cf_ray') or 'none',
                            (resp.get('head') or '')[:60]))
    sys.stderr.write('elgoal: recorded, not worked around - nothing here tries to pass a challenge\n')


def get(url, timeout=45):
    # 2026-12-12 (parent): `SOURCE_URL` carries the page's Arabic path, and `Request(url)` encodes the request line
    # as ascii before any connection is made - so every run since this file landed failed with
    # `UnicodeEncodeError: 'ascii' codec can't encode characters in position 5-10`, the snapshot never moved off
    # 2026-12-09T22:16:00Z, and it read like elgoal not answering. `net_url.quote_url` is the documented fix and is
    # safe on an already-encoded url.
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        # Owner 2026-12-16 20:57 (parent): the caller has to say what came back when the page parses to nothing,
        # and it must say it in facts, not by pasting the body. Recorded here because this is the only place the
        # response object exists.
        LAST_RESPONSE.clear()
        # 2026-12-18: `getattr(r, 'status', None)` was None on the runner's answer and the report said "not fetched"
        # for a response that came back - the facts were lost exactly when they were needed. getcode() is the same
        # number on every response object urllib returns.
        LAST_RESPONSE['status'] = getattr(r, 'status', None) or (r.getcode() if hasattr(r, 'getcode') else None)
        # a response object that carries no headers still has to be readable here - a test's stand-in and a
        # hand-rolled transport both reach this line, and a guard that crashes on its own input reports nothing.
        _h = getattr(r, 'headers', None) or {}
        LAST_RESPONSE['content_type'] = _h.get('Content-Type')
        LAST_RESPONSE['server'] = _h.get('Server')
        LAST_RESPONSE['cf_ray'] = _h.get('CF-RAY')
        raw = r.read()
        LAST_RESPONSE['bytes'] = len(raw)
        if len(raw) < 1024:
            # a short body is not a page, so quoting its first line copies nothing a reader would miss
            LAST_RESPONSE['head'] = raw.decode('utf-8', 'replace').replace('\n', ' ').replace('\r', ' ').strip()
    return raw.decode('utf-8', 'replace')


def build_doc(html, previous=None, at=None):
    """The snapshot as the reader wants it: the rows the page states, plus when they were read."""
    at = at or stamp()
    rows = elgoal_weekly.parse_page(html)
    doc = dict(previous or {})
    doc.setdefault('schema', 1)
    if previous and previous.get('rule'):
        doc['rule'] = previous['rule']
    doc['source'] = 'elgoal.net'
    doc['source_url'] = SOURCE_URL
    doc['read_at_utc'] = at
    # 2026-12-15 (parent 20:59 Cairo): the page is not the whole record. Measured on run n3496 (18:57Z): the fetch
    # wrote 95 rows where origin/main carries 97 - `pipeline/elgoal_weekly.json` lost the Chelsea v Aston Villa and
    # Athletic v Betis fixtures of 2026-12-21 - and the content guard refused the centre's push three times, so the
    # centre stopped publishing at 18:28:40Z. A fixture that falls off a weekly page has not stopped being a fixture;
    # the row is CARRIED from the previous snapshot with the reason on it, and the page's own list is what the next
    # read replaces. Nothing is invented: a carried row is the last thing the page said, word for word.
    def _key(r):
        return (tuple(r.get('date') or []), r.get('cairo_time'), r.get('home_ar'), r.get('away_ar'))
    seen = {_key(r) for r in rows}
    carried = []
    for old_row in (previous or {}).get('rows') or []:
        if _key(old_row) in seen:
            continue
        keep = dict(old_row)
        keep['carried'] = True
        keep['carried_reason'] = 'the page no longer lists this fixture; the row is the last thing it stated'
        carried.append(keep)
    doc['rows'] = rows + carried
    doc['carried_rows'] = len(carried)
    doc['covers_dates'] = sorted({tuple(r.get('date') or []) for r in doc['rows'] if r.get('date')})
    doc.pop('fetch_failed', None)
    doc['last_fetch'] = {'at': at, 'rows': len(rows)}
    return doc


def fail(previous, error, at=None):
    """The snapshot that stands, marked with the fetch that did not happen. Never a silent fallback."""
    at = at or stamp()
    doc = dict(previous or {})
    prev = (doc.get('fetch_failed') or {})
    doc['fetch_failed'] = {'at': at, 'attempts': int(prev.get('attempts') or 0) + 1,
                           'error': '%s: %s' % (type(error).__name__, error),
                           'first_failed_at': prev.get('first_failed_at') or at,
                           'note': ('the rows below are the last table the page stated, and read_at_utc is when '
                                    'that read happened - not this run')}
    return doc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    write = '--dry-run' not in argv
    page_path = arg(argv, '--page')
    previous = {}
    try:
        with open(SNAPSHOT, encoding='utf-8') as f:
            previous = json.load(f)
    except (OSError, ValueError):
        previous = {}
    try:
        html = open(page_path, encoding='utf-8', errors='replace').read() if page_path else get(SOURCE_URL)
    except Exception as e:  # noqa: BLE001 - a source having a bad day must not look like a quiet one
        doc = fail(previous, e)
        print('elgoal fetch FAILED: %s | attempts %d | the snapshot stands at %s with %d row(s)'
              % (doc['fetch_failed']['error'], doc['fetch_failed']['attempts'],
                 previous.get('read_at_utc') or 'never', len(previous.get('rows') or [])))
        if write:
            json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return 1
    doc = build_doc(html, previous)
    print('elgoal read %s: %d row(s) over %d date(s)'
          % (doc['read_at_utc'], len(doc['rows']), len(doc['covers_dates'])))
    if not doc['rows']:
        # a page that parsed to nothing is a page whose markup moved, not a week without football
        say_why_it_parsed_to_nothing(html, page_path)
        doc = fail(previous, ValueError('the page parsed to zero rows'))
        print('elgoal fetch FAILED: %s | the snapshot stands at %s'
              % (doc['fetch_failed']['error'], previous.get('read_at_utc') or 'never'))
        if write:
            json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return 1
    if write:
        json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', SNAPSHOT)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Read the ysscores match pages and write `ys_match_page.json`, one page at a time, each with its own stamp.

Why this exists (parent, 2026-12-10 14:56): `ys_match_page.json` had four readers in this repo and no writer. Its 222
pages carried one stamp for the whole file (`generated_at` 2026-12-06T01:11:48Z), so every referee, round and stadium
the centre drew out of it was exactly as old as that file and nobody could refresh a single page. The fresher page
stores do not overlap it - `data/ys_probe_pages.json` shares 0 of its page ids and `channel_ys_layer.json` shares 2 of
222 - so the only way those pages get younger is to read them again.

What it does, and what it refuses to do:
  * one GET per page, `--delay` seconds apart (default 3), never two at once;
  * the fields the page states are written per page: comp, round, stadium, referee. A field the read did not produce
    is left out of the new record; this script never invents a value;
  * each page carries `read_at_utc` = the moment it was read, so the age of a value is the age of its own read, not
    of the file (build_match_center.load_ys_match_pages reads that stamp);
  * it STOPS on 403, 429, a challenge page, or five failures in a row, writes what it has, and says how many pages
    came back 200. It does not retry a blocked request, change identity, or route around a block.

Usage:
  read_ys_match_pages.py                     # refresh the pages whose read is older than --max-age-days
  read_ys_match_pages.py --limit 30          # at most 30 pages this run (resumable)
  read_ys_match_pages.py --pages 123 456     # named page ids only
  read_ys_match_pages.py --dry-run           # print the order it would read, fetch nothing

Exit: 0 read everything it planned, 2 nothing to do, 3 stopped on a block, 4 stopped on repeated errors.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, 'ys_match_page.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
# Pipeline parent 2026-12-11: the early channel read had a reader and no writer - pipeline/channel_early_reads.json
# sat at 2026-12-09 while 93 of 95 fixtures inside 48 hours had never been read at all, and nothing in the cycle
# called anything that would write it. This lane already opens each followed fixture's own page in the cycle, so
# the attempt is recorded here: the page was read, the time is its own, and it named no channel this lane can
# parse. `read_no_channel_box` is not `not_listed` - that would say the page printed «غير مدرج», a fact this lane
# never read - and it is not silence either: the attempt is the whole point.
EARLY_READS = os.path.join(ROOT, 'pipeline', 'channel_early_reads.json')
READ_NO_CHANNEL_BOX = 'read_no_channel_box'

# Pipeline parent 2026-12-11: `not_listed` means "looked and found none", and the file was saying it for fixtures
# whose commentator box nobody had read - only the channel box was ever read. The page in hand carries both, so the
# attempt on the commentator box is recorded beside the channel one: a name, a box that named nobody (the page
# prints «فور إعلانه» and leaves the cell empty), or no box this lane can parse. `not_announced_yet` then stops
# being an inference from a missing pair and becomes a read with a time on it.
COMMENTATOR_NAMED = 'named'
COMMENTATOR_PENDING = 'not_announced_yet'
READ_NO_COMMENTATOR_BOX = 'read_no_commentator_box'


def commentator_attempt(html):
    """What this page's commentator box said, from the same block the channel lane reads.

    The block prints the channel and the commentator side by side. A channel with no name beside it is a box that
    named nobody, which is `not_announced_yet` - the page has not been told yet - and never `not_listed`, which
    would claim the page said «غير مدرج». A block that does not read at all is `read_no_commentator_box`: the
    attempt is recorded, the answer is not invented.
    """
    try:
        import ys_channel_layer as ysl
    except Exception:  # noqa: BLE001 - the reader must never fail because a helper moved
        return None
    got = ysl.extract(html or '') or {}
    if got.get('commentator'):
        return {'state': COMMENTATOR_NAMED, 'commentator_ar': got['commentator']}
    # the block's own heading, whether or not the values under it parsed: a box that is there and names nobody is
    # the page saying «not told yet», and a page with no box at all is a different answer
    flat = ysl.flat(html or '')
    if got.get('channel') or re.search(r'القناة \| المعلق', flat) or re.search(r'المعلق \|', flat):
        return {'state': COMMENTATOR_PENDING, 'commentator_ar': None}
    return {'state': READ_NO_COMMENTATOR_BOX, 'commentator_ar': None}


def record_early_read(match_key, source_url, read_at, row=None, http_status=None, path=None, commentator=None):
    """Write the attempt into the early-read store, keeping every row already there."""
    path = path or EARLY_READS
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {'schema': 'channel-early-reads/1', 'rows': []}
    rows = doc.get('rows')
    if not isinstance(rows, list):
        rows = []
    entry = {'match_key': match_key, 'source_url': source_url, 'read_at_utc': read_at,
             'channel_state': READ_NO_CHANNEL_BOX, 'channel_ar': None}
    if row:
        for k in ('kickoff_utc', 'home_ar', 'away_ar'):
            if row.get(k):
                entry[k] = row[k]
    if http_status is not None:
        entry['http_status'] = http_status
    if commentator:
        # the box was read: the state it supports, what it named, and the time of that read. A name recorded here
        # is evidence about the page, not a published value - the channel lane is the one that publishes a name.
        entry['commentator_state'] = commentator.get('state')
        entry['commentator_ar'] = commentator.get('commentator_ar')
        entry['commentator_read_at_utc'] = read_at
    # 2026-12-13 (parent): the store is written by path, and a checkout without `pipeline/` crashed the run after
    # thirteen pages had already been read - the work was paid for and the record of it was lost. The directory is
    # made here, so a reader run anywhere (a fresh clone, a scratch tree, a person's own box) writes its row.
    os.makedirs(os.path.dirname(path), exist_ok=True)
    kept = [r for r in rows if r.get('match_key') != match_key]
    kept.append(entry)
    doc['rows'] = kept
    doc['generated_utc'] = read_at
    doc['reader'] = 'scripts/read_ys_match_pages.py'
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return entry
URL = 'https://www.ysscores.com/ar/match/%s/x'
UA = 'MadridTV-personal-app (+https://madrid-live.mostafahassan1582000.workers.dev)'
BLOCK_STATUS = (403, 429)
CHALLENGE_WORDS = ('captcha', 'cf-challenge', 'just a moment', 'access denied', 'are you a robot',
                   'unusual traffic')


def now_utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_at(at):
    for fmt in ('%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S.%fZ'):
        try:
            return datetime.datetime.strptime(at, fmt)
        except (TypeError, ValueError):
            continue
    return None


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _text(html, pattern):
    m = re.search(pattern, html, re.S)
    if not m:
        return None
    v = re.sub(r'<[^>]+>', ' ', m.group(1))
    v = re.sub(r'\s+', ' ', v).strip()
    return v or None


def _after_label(html, label):
    """The text of the first anchor that follows a labelled block: <div class="title">label</div> ... <a>text</a>."""
    i = html.find(label)
    if i < 0:
        return None
    m = re.search(r'<a\b[^>]*>(.*?)</a>', html[i:i + 1200], re.S)
    if not m:
        return None
    v = re.sub(r'<[^>]+>', ' ', m.group(1))
    return re.sub(r'\s+', ' ', v).strip() or None


def recount(doc):
    """The summary block is counted from the pages on every write, never carried over.

    Pipeline parent 2026-12-10 (15:23): the file arrived with `counts: {pages: 222, with_stadium: 129,
    with_referee: 74, with_pairs: 146}` while the pages underneath carried 219 stadiums and 154 referees - the block
    described an older read of the same file, which is the same defect as a label naming a read that never happened.
    Nothing reads it; a number that is wrong on its own file is still a number that will be believed.
    """
    pages = doc.get('pages') or {}

    def carries(field):
        return sum(1 for v in pages.values()
                   if isinstance(v, dict) and v.get(field) not in (None, '', [], {}))

    doc['counts'] = {'pages': len(pages), 'with_stadium': carries('stadium'),
                     'with_referee': carries('referee'), 'with_pairs': carries('pairs')}
    return doc['counts']


# What one read of a page can state. A key outside this set is not written by this lane any more, and a key nothing
# writes is removed rather than carried: 146 pages hold `pairs`, an older parse's match-info stat rows
# («البطاقات الصفراء» / «1»), and on 101 of them the vote-confirmation string «تم تسجيل تصويتك — شكراً لمشاركتك!» - the
# health gate read the file as `fail` on 101 dashes inside a field no reader opens. `page.update(got)` kept every one
# of them, because the parse has not produced `pairs` since 2026-12-11.
STATED_FIELDS = ('comp', 'round', 'stadium', 'referee')
# what the lane records about the read itself, on the page it leaves behind
READ_FIELDS = ('read_at_utc', 'read_url', 'for_match_key', 'kickoff_utc_read', 'attendance_state',
               'referee_reread_before_kickoff')


def parse_page(html):
    """What the page states, in the shape ys_match_page.json holds: comp, round, stadium, referee."""
    out = {
        'comp': _text(html, r'class="mm-league-name"[^>]*>(.*?)</span>'),
        'round': _text(html, r'class="mm-league-round"[^>]*>(.*?)</span>'),
        'stadium': _after_label(html, 'ملعب المباراة'),
        'referee': _text(html, r'class="match-info-referees__name"[^>]*>(.*?)</a>'),
    }
    return {k: v for k, v in out.items() if v}


def next_page(prev, got, read_at, url):
    """The page as this read leaves it: what the page states now, plus what the lane records about the read.

    A field this read did not produce does not survive the read. Merging over the old page let a value outlive the
    parse that wrote it, and the file then states a field the lane cannot re-produce from the page it names.
    """
    page = {k: v for k, v in (got or {}).items()
            if k in STATED_FIELDS and v not in (None, '', [], {})}
    for k in READ_FIELDS:
        if k in (got or {}) and got[k] not in (None, ''):
            page[k] = got[k]
        elif k != 'attendance_state' and isinstance(prev, dict) and prev.get(k) not in (None, ''):
            page[k] = prev[k]
    page['read_at_utc'] = read_at
    page['read_url'] = url
    return page


def drop_unstated_fields(doc):
    """Remove the keys on a page this lane no longer states, so the file cannot keep a field nobody writes."""
    dropped = 0
    for page in (doc.get('pages') or {}).values():
        if not isinstance(page, dict):
            continue
        for k in [k for k in page if k not in STATED_FIELDS + READ_FIELDS]:
            page.pop(k, None)
            dropped += 1
    return dropped


def url_names_match(url, page_id, route):
    p = urlsplit(url)
    return (p.scheme == 'https' and p.netloc in ('www.ysscores.com', 'ysscores.com')
            and bool(re.fullmatch(r'/ar/' + route + r'/' + re.escape(str(page_id)) + r'(?:/[^/]*)?/?', p.path)))


def page_is_fixture(html, rec, page_id, route):
    key = str(rec.get('match_key') or '').split('|')
    if len(key) != 4 or not all(re.fullmatch(r'ys:\d+', k) for k in key[2:]):
        return False
    events = []
    for content in re.findall(r'<script\b[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            obj = json.loads(content)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get('@type') == 'SportsEvent':
            events.append(obj)
    if len(events) != 1:
        return False
    event = events[0]
    start = str(event.get('startDate') or '').replace('+00:00', 'Z')
    if not url_names_match(str(event.get('url') or ''), page_id, route) or start != rec.get('kickoff_utc'):
        return False
    for side, tid in zip(('homeTeam', 'awayTeam'), key[2:]):
        team = event.get(side)
        if not isinstance(team, dict):
            return False
        team_url = urlsplit(str(team.get('url') or ''))
        if team_url.netloc not in ('www.ysscores.com', 'ysscores.com') or not re.match(
                r'^/ar/team/' + re.escape(tid[3:]) + r'(?:/|$)', team_url.path):
            return False
    return True


def read_one(page_id, timeout):
    req = urllib.request.Request(URL % page_id, headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if not url_names_match(r.geturl(), page_id, 'match'):
            raise ValueError('redirected to a different page')
        return r.status, r.read().decode('utf-8', 'replace')


MC = os.path.join(ROOT, 'match_channels.json')


def pages_the_rows_name(rows):
    """page id -> the fixture row whose own record names that page.

    Pipeline parent 2026-12-11: seven of the eighteen fixtures inside 48 hours carry their page id on the row
    (`pairs[].source_url`) and the centre never mapped them, so the lane read the page and recorded nothing - it
    had no match key to record it against. The id comes from the row's own record, and the page is only accepted
    when it states that row's own kickoff and teams, so a wrong id is refused by name instead of being recorded
    against a fixture it does not belong to.
    """
    out, collisions = {}, set()
    for r in rows or []:
        if not isinstance(r, dict) or not r.get('match_key'):
            continue
        ids = set()
        for p in r.get('pairs') or []:
            m = re.search(r'/ar/match/(\d+)/', str(p.get('source_url') or ''))
            if m:
                ids.add(m.group(1))
        m = re.search(r'/ar/match/(\d+)/', str(r.get('source_url') or ''))
        if m:
            ids.add(m.group(1))
        if len(ids) != 1:
            continue
        pid = ids.pop()
        if pid in out and out[pid].get('match_key') != r['match_key']:
            collisions.add(pid)
        out[pid] = r
    return {pid: r for pid, r in out.items() if pid not in collisions}


def row_named_match_id(rec):
    """Candidate only; the fetched page must still prove kickoff and both team IDs."""
    urls = [rec.get('source_url')] + [p.get('source_url') for p in rec.get('pairs') or [] if isinstance(p, dict)]
    ids = set()
    for url in urls:
        if not isinstance(url, str):
            continue
        m = re.match(r'^/ar/match/(\d+)(?:/|$)', urlsplit(url).path)
        if m and url_names_match(url, m[1], 'match'):
            ids.add(m[1])
    return ids.pop() if len(ids) == 1 else ''


def page_omits_attendance(html):
    """Only assert absence when the match-information block itself was present."""
    return 'match-info-item' in html and not re.search(r'الحضور|عدد الجمهور|attendance|spectators', html, re.I)


def targets_in_order(pages, centre_rows, max_age_days):
    """Pages to read, most useful first: the ones behind the most drawn cells, then the oldest read."""
    uses = {}
    for rec in centre_rows:
        for key, val in rec.items():
            if not key.endswith('_provenance') or not isinstance(val, dict):
                continue
            label = str(val.get('source_label') or '')
            m = re.match(r'ys_match_page\.json#(\S+)', label)
            if m:
                uses[m.group(1)] = uses.get(m.group(1), 0) + 1
    cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=max_age_days)
    out = []
    for pid, page in pages.items():
        at = parse_at((page or {}).get('read_at_utc'))
        if at and at >= cutoff:
            continue
        out.append((-uses.get(str(pid), 0), at or datetime.datetime(1970, 1, 1), str(pid)))
    return [pid for _u, _a, pid in sorted(out)]


def new_targets(pages, centre_rows, now=None):
    """Pages for followed fixtures that no page in the store covers, each with the row that proves its id.

    Prefer the ID a listing read states with the same kickoff. For nearby fixtures with no listing ID, the row's
    single allowed match URL can nominate a candidate. The fetched page still has to prove the fixture.
    """
    out = {}
    collisions = set()
    for rec in centre_rows:
        if not rec.get('followed'):
            continue
        ids = set()
        for src in rec.get('kickoff_sources') or []:
            if not isinstance(src, dict) or src.get('kind') != 'listing_read':
                continue
            mid = str(src.get('match_id') or '')
            if not mid.isdigit():
                continue
            if src.get('value_utc') != rec.get('kickoff_utc'):
                ids = set()
                break
            ids.add(mid)
        if not ids and not any(src.get('kind') == 'listing_read' and src.get('match_id')
                               for src in rec.get('kickoff_sources') or [] if isinstance(src, dict)):
            at = parse_at(rec.get('kickoff_utc'))
            # Bound the new candidate pool; the existing reader still verifies the actual page.
            if now is not None and at is not None and abs(now - at) <= datetime.timedelta(hours=48):
                named = row_named_match_id(rec)
                if named:
                    ids.add(named)
        if len(ids) == 1:
            mid = ids.pop()
            if mid not in pages:
                if mid in out and out[mid].get('match_key') != rec.get('match_key'):
                    collisions.add(mid)
                out[mid] = rec
    return {mid: rec for mid, rec in out.items() if mid not in collisions}


# ---- the page that said "no referee" gets one more look before the match --------------------------------
# Owner 2026-12-13 (parent): a page that answered "no referee" was re-read only when its own stamp passed
# `--max-age-days` (two days), and the one rule that read it again did so AFTER kickoff - which is too late, because
# a referee is announced before the match, not after it. Measured that day on the served centre: of the seven
# fixtures inside the 72-hour window with no referee, five had had their page read and the page named nobody, and
# those reads were three to thirty-seven hours old - the next read was due after kickoff or not at all.
#
# So a page whose row says `page_has_no_referee` is read once more when its kickoff is between two and six hours
# away, and only then: the window is where an announcement lands. One read per match in that window - the page
# records `referee_reread_before_kickoff` - so a page that answers "no referee" again is not asked a third time
# before the same match.
REFEREE_REREAD_WINDOW_HOURS = (2, 6)


def referee_rereads(pages, centre_rows, now):
    """{page id: row} for the pages due one pre-kickoff re-read because their fixture still has no referee."""
    low, high = REFEREE_REREAD_WINDOW_HOURS
    out = {}
    for rec in centre_rows or []:
        if str(rec.get('referee_source_absent') or '') != 'page_has_no_referee':
            continue
        if (rec.get('referee_ar') or '').strip() or (rec.get('referee_latin') or '').strip():
            continue
        at = parse_at(rec.get('kickoff_utc'))
        if not at:
            continue
        hours = (at - now).total_seconds() / 3600.0
        if not (low <= hours <= high):
            continue
        mid = row_named_match_id(rec)
        if not mid:
            # measured 2026-12-13: none of the rows that said page_has_no_referee carried a source_url, so the id
            # the row names is empty for exactly the rows this rule is for. The page already records the fixture it
            # was read for, so the page is found by that instead of by a url the row does not hold.
            for pid, page in pages.items():
                if isinstance(page, dict) and page.get('for_match_key') == rec.get('match_key'):
                    mid = str(pid)
                    break
        if not mid or str(mid) not in pages:
            continue
        if (pages.get(str(mid)) or {}).get('referee_reread_before_kickoff'):
            continue
        out[str(mid)] = rec
    return out


GMT_STAMP = re.compile(r'\b[A-Z][a-z]{2}, (\d{1,2}) ([A-Z][a-z]{2}) (\d{4}) (\d\d):(\d\d):(\d\d) GMT')


def page_kickoff_utc(html):
    """The kickoff the page states in GMT, as an ISO string, or None. The page prints its clock in another zone."""
    m = GMT_STAMP.search(html or '')
    if not m:
        return None
    try:
        t = datetime.datetime.strptime(' '.join(m.groups()), '%d %b %Y %H %M %S')
    except ValueError:
        return None
    return t.strftime('%Y-%m-%dT%H:%M:%SZ')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', nargs='*', default=None, help='page ids to read (default: every stale page)')
    ap.add_argument('--limit', type=int, default=0, help='stop after N pages (0 = no limit)')
    ap.add_argument('--delay', type=float, default=3.0, help='seconds between requests')
    ap.add_argument('--timeout', type=float, default=25.0)
    ap.add_argument('--max-age-days', type=float, default=2.0, help='a page read more recently than this is skipped')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    doc = load(STORE, {})
    pages = doc.get('pages') or {}
    if not pages:
        print('no pages in %s - nothing to refresh' % STORE)
        return 2
    centre = (load(CENTRE, {}) or {}).get('matches') or []
    fresh = new_targets(pages, centre, now=datetime.datetime.utcnow())
    # the pages that said "no referee" and whose match is two to six hours away: one more read, before kickoff
    rereads = referee_rereads(pages, centre, datetime.datetime.utcnow())
    # a fixture whose own row names the page, so `--pages <id>` can read one the centre never mapped
    by_page = pages_the_rows_name((load(MC, {}) or {}).get('matches') or [])
    todo = args.pages or (sorted(rereads) + sorted(fresh) + targets_in_order(pages, centre, args.max_age_days))
    if args.limit:
        todo = todo[:args.limit]
    print('pages in the file: %d | stale: %d | no-referee re-reads due: %d | reading this run: %d | delay %.1fs'
          % (len(pages), len(targets_in_order(pages, centre, args.max_age_days)), len(rereads), len(todo), args.delay))
    if args.dry_run:
        print('would read: %s' % ' '.join(todo[:40]))
        return 0

    ok = 0
    failures = 0
    stopped = None
    for i, pid in enumerate(todo):
        if i:
            time.sleep(args.delay)
        try:
            status, html = read_one(pid, args.timeout)
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUS:
                stopped = 'http %d on page %s' % (e.code, pid)
                break
            failures += 1
            print('  %s -> http %d' % (pid, e.code))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        except Exception as e:  # timeout, dns, tls: count it, do not retry it
            failures += 1
            print('  %s -> %s' % (pid, e.__class__.__name__))
            if failures >= 5:
                stopped = 'five failures in a row'
                break
            continue
        low = html.lower()
        if status in BLOCK_STATUS or any(w in low for w in CHALLENGE_WORDS):
            stopped = 'challenge page on %s (http %d)' % (pid, status)
            break
        _row_named = by_page.get(str(pid)) or {}
        if _row_named and str(pid) not in fresh:
            # the row named this page, so the page has to be this fixture: same kickoff, same teams, same url
            said = page_kickoff_utc(html)
            if said != _row_named.get('kickoff_utc') or not page_is_fixture(html, _row_named, pid, 'match'):
                failures += 1
                print('  %s -> not recorded: the row named this page but the page is not this fixture '
                      '(page kickoff %s, row %s)' % (pid, said, _row_named.get('kickoff_utc')))
                if failures >= 5:
                    stopped = 'five failures in a row'
                    break
                continue
        got = parse_page(html)
        had_fields = bool(got)
        if str(pid) in fresh and had_fields:
            # a page new to the store is stored only when it states the row's own kickoff
            said = page_kickoff_utc(html)
            if said != fresh[str(pid)].get('kickoff_utc') or not page_is_fixture(html, fresh[str(pid)], pid, 'match'):
                failures += 1
                print('  %s -> not stored: fixture identity or kickoff does not match (page kickoff %s, row %s)'
                      % (pid, said, fresh[str(pid)].get('kickoff_utc')))
                if failures >= 5:
                    stopped = 'five failures in a row'
                    break
                continue
            got['for_match_key'] = fresh[str(pid)]['match_key']
            got['kickoff_utc_read'] = said
        elif _row_named and had_fields:
            got['for_match_key'] = _row_named['match_key']
            got['kickoff_utc_read'] = said
        if got.get('for_match_key') and page_omits_attendance(html):
            got['attendance_state'] = 'not_published'
        if not got:
            failures += 1
            print('  %s -> read, but the page stated none of the fields' % pid)
            if failures >= 5:
                stopped = 'five pages in a row with no fields'
                break
            continue
        failures = 0
        ok += 1
        pages[pid] = next_page(pages.get(pid), got, now_utc(), URL % pid)
        page = pages[pid]
        if str(pid) in rereads:
            # read once in the window. Whether it named a referee or not, it is not asked again before this match.
            page['referee_reread_before_kickoff'] = page['read_at_utc']
            if not (page.get('referee') or '').strip():
                print('  %s -> still no referee in the pre-kickoff re-read' % pid)
        _row = fresh.get(str(pid)) or by_page.get(str(pid)) or {}
        _key = page.get('for_match_key') or _row.get('match_key')
        if _key:
            record_early_read(_key, URL % pid, page['read_at_utc'], _row, http_status=status,
                              commentator=commentator_attempt(html))
        print('  %s -> %s' % (pid, ', '.join('%s=%s' % (k, got[k]) for k in sorted(got))))
        doc['pages'] = pages
        drop_unstated_fields(doc)
        doc['generated_at'] = now_utc()
        doc['ingested_at'] = doc.get('ingested_at') or doc['generated_at']
        recount(doc)
        with open(STORE, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)

    if not ok:
        # nothing was read, so no page's read stamp moves; but a field this lane no longer states is still removed and
        # the counts recounted, because the file's content changed even though nothing was read this run.
        dropped = drop_unstated_fields(doc)
        if dropped:
            recount(doc)
            with open(STORE, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            print('removed %d value(s) in a field this lane no longer states (nothing writes it, nothing reads it)'
                  % dropped)

    print('\nread %d page(s) with fields | %d of %d attempted' % (ok, ok, len(todo)))
    if stopped:
        print('STOPPED: %s' % stopped)
        print('wrote %s with %d page(s) carrying their own read time' % (STORE, ok))
        return 3 if 'challenge' in stopped or 'http 4' in stopped else 4
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())

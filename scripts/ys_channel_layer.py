#!/usr/bin/env python3
"""Fill match channels and commentators from the ysscores match page.

Why this source: the ysscores per-match page (/ar/match/<id>/x) server-renders a
"معلومات اللقاء" block that names the broadcaster, the commentator, the stadium and the
referee. Verified 2026-12-06 00:47Z on two pages from two competitions that the goal.com/ar
daily table does not cover at all (Ajax-Utrecht -> "دبي الرياضية 1" / "أحمد العبيدلي";
Erzurumspor-Kocaelispor -> "beIN Sports HD 2 TR" / "غير مدرج").

Rules this script follows:
  * one GET per page, 62 s apart (the data owners' rule for ysscores), honest UA;
  * nothing is invented: a row gets a channel only when the page names one, copied verbatim
    with its source; a placeholder ("غير مدرج", "غير متوفر") becomes null, never a value;
  * it writes channel_ys_layer.json ONLY. match_channels.json is written by one lane
    (refresh_channels.py + --apply here, run by the publisher), so the scheduled Action
    that fills this layer is never a second writer on the published file.

Usage:
  ys_channel_layer.py --max-pages 14      refresh the layer for upcoming fixtures
  ys_channel_layer.py --backfill --max-pages 50   read every match page not read yet, nearest first
  ys_channel_layer.py --apply             merge the layer into match_channels.json (no network)
  ys_channel_layer.py --dry-run           print what would be fetched / applied
"""
import feed_stamp  # the one place that writes the read clock
import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata
import http.cookiejar
import urllib.parse
import urllib.request

import commentator_lane  # noqa: E402  (one owner for a commentator, and the lane that named it)
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# MR_ROOT lets the publisher lane run this from /downloads against the checked-out tree in /tmp/mr,
# where git reset --hard origin/main has just brought the newest layer and match_channels.json.
CHANNELS = os.path.join(ROOT, 'match_channels.json')
# The follow decision is not in match_channels.json (it carries no followed flag at all), so the fetch round
# reads it from the centre. 2026-12-09: the round was spending its one-GET-per-page budget on
# competitions outside the 34 the feed follows.
CENTRE = os.path.join(ROOT, 'match_center.json')
LAYER = os.path.join(ROOT, 'channel_ys_layer.json')
# Rows read by hand from a ysscores match page that no cycle will ever read again: a past fixture has left the day
# listing, so the refresh has no path back to its page. 2026-12-09 03:04 Cairo: a row won once must
# not ride on a data patch the next refresh overwrites - "what gets added in a way that disappears in half an hour
# is not added". These are merged on every load, so a refresh that rebuilds the layer cannot lose them.
ADDITIONS = os.path.join(ROOT, 'data', 'ys_layer_additions.json')
# every join that needed the close-name rule is written down, with the candidate it chose, so a
# channel that reached the published file through name similarity can be reviewed afterwards.
NAME_LOG = os.path.join(ROOT, 'pipeline', 'ys_name_match_log.json')
# the fetch round rides the publisher's cycle now (its own GitHub Action never fired), so it keeps its own
# state and a written record of every round: a lane that stops has to say so.
FETCH_STATE = os.path.join(ROOT, 'pipeline', 'ys_fetch_state.json')
FETCH_LOG = os.path.join(ROOT, 'pipeline', 'ys_fetch_log.json')
LAST_FETCH = {'pages': 0, 'added': 0, 'first_error': None}
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
BASE = 'https://www.ysscores.com'
# 2026-12-07: some match pages come back empty on the main domain and work on this mirror with the
# same content, so it is the fallback for a page that yielded nothing (never a second source of truth).
FALLBACK = 'https://api.madplay.app/scores/_ys/ar/match/%s'
TODAY_PAGES = ['/ar/today_matches', '/ar/tomorrow_matches']
GAP = 62          # seconds between two ysscores GETs
PLACEHOLDERS = ('غير مدرج', 'غير متوفر', 'غير معروف', 'غير محدد', 'لا يوجد', 'بدون معلق', '-')
STALE_H = 30
LOOKBACK_H = 2    # keep filling rows whose kickoff just passed
LOOKAHEAD_H = 40  # and the next day and a half
REFRESH_H = 6     # re-check a page at most this often when it named no channel yet
CLOSE_MIN = 0.88      # a close-name join needs at least this similarity
CLOSE_MARGIN = 0.08   # ... and at least this much daylight over the next candidate
SOON_H = 12       # ... but every run once the match is this close
REFEREE_AFTER_MIN = 45   # a page that named no referee is read again this long after its kickoff
REFEREE_WINDOW_H = 24    # ... and up to this long after it, because the page keeps the referee it named

# The channel block's own column headings. They sit in the header row above the row that carries the values,
# and reading one of them as data is how "المعلق" reached the published file as a broadcaster (2026-12-06).
LABELS = ('القناة', 'المعلق', 'المعلقين', 'القنوات الناقلة والمعلقين')


def is_label(v):
    return (v or '').strip() in LABELS


def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(d=None):
    return (d or now()).strftime('%Y-%m-%dT%H:%M:%SZ')


BACKOFF = (30, 90)                      # seconds before attempt 2 and 3: three attempts in all
RETRY_STATUS = (429, 500, 502, 503, 504)
_REFUSED = {'count': 0}                 # 429s seen in this round; two of them stop the round asking again
# Pipeline parent 2026-12-10 (0237): one entry per page this round asked for, in order - the HTTP status on a page
# that answered, the code on a page that refused, 'error' when there was no code at all. The round's log line kept
# `first_error` and nothing else, so "did the source refuse us, and after how many pages" could only be inferred from
# a count of pages that happened to be small. A refusal that leaves no record is a question nobody can answer later.
PAGE_STATUSES = []


def _retry_after(err):
    try:
        v = err.headers.get('Retry-After')
        return min(int(v), 300) if v else None
    except Exception:
        return None


def get(url):
    """One GET, with a real backoff when the site refuses: 3 attempts, 30 s then 90 s apart, Retry-After honoured.

    2026-12-08: ysscores answered 429 to this runner and the lane recorded that as "no rows today",
    so a refused fetch looked like an empty day and the run stayed green. A refusal is not an empty day, and it is
    also not something to hammer: two 429s in one round set _REFUSED and the round stops asking, so the run ends
    with the reason instead of retrying every page on a server that is refusing it.
    """
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    started, last, made = time.time(), None, 0
    for wait in (0,) + BACKOFF:
        if wait:
            time.sleep(wait)
        made += 1
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                _REFUSED['count'] = 0
                PAGE_STATUSES.append(getattr(r, 'status', None) or 200)
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e
            if getattr(e, 'code', None) not in RETRY_STATUS:
                PAGE_STATUSES.append(getattr(e, 'code', None) or 'error')
                raise
            if getattr(e, 'code', None) == 429:
                _REFUSED['count'] += 1
            pause = _retry_after(e)
            if pause is not None:
                time.sleep(pause)
    raise RuntimeError('%s: %s after %d attempts in %ds'
                       % (type(last).__name__, last, made, time.time() - started))


def flat(page):
    """Page -> one pipe-separated line of visible text (scripts and tags removed)."""
    t = re.sub(r'<script.*?</script>|<style.*?</style>', '', page, flags=re.S)
    t = re.sub(r'<[^>]+>', ' | ', t)
    t = html.unescape(re.sub(r'\s+', ' ', t))
    return re.sub(r'(\s*\|\s*)+', ' | ', t)


def clean(v):
    v = (v or '').strip(' |')
    if not v or any(p in v for p in PLACEHOLDERS):
        return None
    return re.sub(r'\s+', ' ', v)


BLOCK_TITLE = 'القنوات الناقلة والمعلقين'


def strip_tags(v):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', v or '')))


def channel_pairs(page):
    """[(channel, commentator)] for the channel block, one entry per sub item, in page order.

    The block is a collapse: a header row holding the two column headings, then one "match-info-item sub" per
    channel, whose title cell names the channel and whose content cell names that channel's commentator. Read
    this way the pairing is the one the page states, not one guessed from two neighbouring cells.
    """
    i = page.find(BLOCK_TITLE)
    if i < 0:
        return []
    j = page.find('match-block-item', i + len(BLOCK_TITLE))
    chunk = page[i:j] if j > 0 else page[i:i + 20000]
    out = []
    for part in re.split(r'class="match-info-item sub"', chunk)[1:]:
        t = re.search(r'<div class="title">(.*?)</div>', part, re.S)
        c = re.search(r'<div class="content">(.*?)</div>', part, re.S)
        ch = clean(strip_tags(t.group(1))) if t else None
        cm = clean(strip_tags(c.group(1))) if c else None
        if is_label(ch):
            ch = None
        if is_label(cm):
            cm = None
        if ch or cm:
            out.append((ch, cm))
    return out


def flat_channel_commentator(t):
    """(channel, commentator) from the flattened page, when the block's markup did not parse.

    The block's heading row puts the two headings side by side (القناة | المعلق) and the values under them, so
    the values are read after the labels; the older label/value/label/value shape stays for pages that write
    it that way. When the heading row is there but the row under it does not read, the page claims neither: a
    heading is not a channel and the cell beside it is not a commentator.
    """
    m = re.search(r'القناة \| المعلق(?:ين)? \| ([^|]{2,70}?) \| ([^|]{2,70}?)( \||$)', t)
    if m:
        return clean(m.group(1)), clean(m.group(2))
    m = re.search(r'القناة \| ([^|]{2,70}?) \| المعلق \| ([^|]{2,70}?)( \||$)', t)
    if m:
        return clean(m.group(1)), clean(m.group(2))
    if re.search(r'القناة \| المعلق(?:ين)?( \||$)', t):
        return None, None
    m = re.search(r'القناة \| ([^|]{2,70}?)( \||$)', t)
    ch = clean(m.group(1)) if m else None
    m = re.search(r'المعلق \| ([^|]{2,70}?)( \||$)', t)
    return ch, (clean(m.group(1)) if m else None)


def extract(page):
    """channel / commentator / stadium / referee from a match page, or {} when absent."""
    t = flat(page)
    out = {}
    pairs = channel_pairs(page)
    if pairs:
        # the page states the pairing: the channel is the sub item's title cell, its commentator that same
        # row's content cell. Rows are never crossed - a commentator belongs to the channel above it.
        ch = next((p[0] for p in pairs if p[0]), None)
        cm = next((p[1] for p in pairs if p[0] == ch), None) if ch else next((p[1] for p in pairs if p[1]), None)
    else:
        ch, cm = flat_channel_commentator(t)
    # a page's own column heading is never a value
    if is_label(ch):
        ch = None
    if is_label(cm):
        cm = None
    if ch:
        out['channel'] = ch
    if cm:
        out['commentator'] = cm
    # Pipeline parent 2026-12-10: the round joins the same block, so the centre can take its round witness from a
    # row that carries the read that produced it. The block prints `الجولة | الجولة 16 - مباراة الذهاب`, the same
    # string the frozen ys_match_page.json held, and it costs no request: this page is already in hand.
    for label, key in (('ملعب المباراة', 'stadium'), ('الحكم', 'referee'), ('الجولة', 'round')):
        m = re.search(label + r' \| ([^|]{2,70}?)( \||$)', t)
        if m:
            out[key] = clean(m.group(1))
        elif page:
            # 2026-12-12: the pipe form this loop was written against is gone from the page. Measured on
            # ysscores.com/ar/match/5868168 (Real Madrid x Osasuna): the referee block is
            # `<div class="title">الحكم</div><div class="content match-info-referees__content">
            # <a class="match-info-referees__name">أليخاندرو كوينتيرو</a>`, the stadium is the same shape with
            # `match-info-stadium`, and there is no `|` anywhere near either. So the referee was on the page and the
            # reader returned nothing, and the details lane counted that as "the source has no referee".
            _v = _html_block_value(page, label, key)
            if _v:
                out[key] = _v
    return {k: v for k, v in out.items() if v}


_HTML_BLOCK_KEYS = {
    'referee': r'match-info-referees__name',
    'stadium': r'match-info-(?:stadium|venue)[a-z_-]*',
    'round': r'mm-league-round',
}


def _html_block_value(raw, label, key):
    """The value in the markup the page actually serves, for a label whose pipe form is gone.

    Returns None when the block is not there, which is a different fact from a block that is there and empty: the
    caller keeps whatever the pipe form said, and a missing block leaves the field absent.
    """
    cls = _HTML_BLOCK_KEYS.get(key)
    if not cls or not raw:
        return None
    # the label's own block: the class the site gives it, holding one anchor or span with the value
    m = re.search(cls + r'[^>]*>\s*(?:<a[^>]*>)?\s*([^<>]{2,70}?)\s*(?:</a>)?\s*<', raw, re.S)
    if not m:
        return None
    value = clean(re.sub(r'\s+', ' ', m.group(1)))
    if key == 'round' and value.startswith(label):
        value = clean(value[len(label):])
    return value or None


def norm(s):
    s = ar.fold(s, letters=ar.LETTERS_WIDE,
                strip_after=r'\b(سبور|الرياضي|نادي|فريق|كلوب|sc|fc)\b')
    s = re.sub('هيرنفين', 'هيرينفين', s)
    s = re.sub('كولمب(?!ي)', 'كولمبي', s)
    return re.sub('حوريا', 'هوريا', s)


MONTHS_EN = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
             'October', 'November', 'December')
FIXTURE_ROW = (r'href="https://www\.ysscores\.com/ar/match/(\d+)/([^"]+)"[^>]*'
               r'home_name="([^"]*)"\s+away_name="([^"]*)"')


def day_locale(day):
    """The date field the fixtures page itself carries: `#get_date` holds `data-locale="December 9,2026"`.

    Built from the date, never from a string typed once: the endpoint takes this format, and a format that
    changes has to show up as a day the endpoint answered with nothing rather than as a quiet wrong day.
    """
    return '%s %d,%d' % (MONTHS_EN[day.month - 1], day.day, day.year)


def _parse_fixtures(page):
    """{match_id: (home, away)} from one fixtures block."""
    out = {}
    for mid, _slug, h, a in re.findall(FIXTURE_ROW, page or '', re.S):
        out[mid] = (html.unescape(h), html.unescape(a))
    return out


def fetch_day(day):
    """One day's fixtures from the site's own day endpoint. Raises when the endpoint refuses or answers nothing.

    The listing pages are a dead end for any day but today: `/ar/tomorrow_matches` answers 404 and
    `/ar/fixtures` carries one `data-date`, so a fixture that is not today's could never be indexed and every
    target beyond today was answered "no ys fixture ... left empty" without a page ever being read. The site's
    own date control posts the day to `match_date_to`; this is that block. The cookie is the fixtures page's own
    session cookie, no login, one GET for it.
    """
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [('User-Agent', UA), ('Accept-Language', 'ar,en;q=0.8')]
    opener.open(BASE + '/ar/fixtures', timeout=35).read()
    body = urllib.parse.urlencode({'get_date': day_locale(day)}).encode()
    req = urllib.request.Request(BASE + '/ar/match_date_to', data=body, headers={
        'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8',
        'X-Requested-With': 'XMLHttpRequest', 'Referer': BASE + '/ar/fixtures',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'})
    with opener.open(req, timeout=35) as r:
        return r.read().decode('utf-8', 'replace')


def ys_index(need_tomorrow=True, gap=GAP):
    """{match_id: (home, away)} for the days we need, from the day endpoint, falling back to the old page.

    Fails safe in one direction only: a day the endpoint does not answer falls back to the listing page the lane
    read before, so a broken endpoint costs tomorrow its channels and never costs today its own. An endpoint that
    answers with no fixture row is treated as a failure, not as an empty day.
    """
    today = dt.datetime.now(dt.timezone.utc).date()
    days = [today] + ([today + dt.timedelta(days=1)] if need_tomorrow else [])
    idx = {}
    for n, day in enumerate(days):
        if n:
            time.sleep(gap)
        got, how = {}, None
        try:
            got = _parse_fixtures(fetch_day(day))
            how = 'day endpoint'
        except Exception as e:  # noqa: BLE001  (any refusal is a fallback, not a crash)
            print('day %s: the day endpoint failed (%s: %s) - falling back to the listing page'
                  % (day, type(e).__name__, e))
        if not got:
            if how:
                print('day %s: the day endpoint answered with no fixture row at all, so the date field or the '
                      'markup changed - falling back to the listing page instead of writing an empty day' % day)
            path = TODAY_PAGES[n]
            try:
                got = _parse_fixtures(get(BASE + path))
                how = 'listing page %s' % path
            except Exception as e:  # noqa: BLE001
                print('day page %s failed: %s' % (path, e))
                how = None
        print('day %s: +%d fixtures (%s)' % (day, len(got), how or 'nothing answered'))
        idx.update(got)
    return idx


def best_match(home, away, idx):
    """(score, match_id, swapped) for the closest ys fixture, or (0, None, False)."""
    nh, na = norm(home), norm(away)
    best = (0.0, None, False)
    for mid, (yh, ya) in idx.items():
        same = difflib.SequenceMatcher(None, nh, norm(yh)).ratio() + difflib.SequenceMatcher(None, na, norm(ya)).ratio()
        swap = difflib.SequenceMatcher(None, nh, norm(ya)).ratio() + difflib.SequenceMatcher(None, na, norm(yh)).ratio()
        if max(same, swap) > best[0]:
            best = (max(same, swap), mid, swap > same)
    return best


def kickoff(row):
    try:
        return dt.datetime.strptime(row['kickoff_utc'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def has_channel(row):
    return any((p.get('channel') or '').strip() for p in (row.get('pairs') or []))


def _stamp_dt(value):
    try:
        return dt.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def read_after_kickoff(rec, when=None):
    """Whether a read of this fixture's page happened at or after the fixture's own kickoff.

    The row's kickoff is the clock this whole lane already uses, so the answer is about the same minute
    the window and the sort are about.
    """
    rec = rec or {}
    k = kickoff(rec)
    t = _stamp_dt(when) if when else _stamp_dt(rec.get('fetched_at'))
    return bool(k and t and t >= k)


def referee_reread_due(row, prev, t0):
    """True when this fixture's page named no referee on a read taken before its own kickoff.

    The page states the referee for a fixture that has been played, and for many competitions only from
    the day of the match. A read taken before the whistle answers every other question and none for this
    one, so the same page is read once more after the match instead of the absence being written down as
    final. `referee_read_after_kickoff_at` on the row is the record that the second read happened: a page
    that names no referee after kickoff has answered, and is not asked again.
    """
    if not prev or prev.get('referee') or prev.get('referee_read_after_kickoff_at'):
        return False
    k = kickoff(prev) or kickoff(row)
    if not k:
        return False
    if t0 < k + dt.timedelta(minutes=REFEREE_AFTER_MIN):
        return False
    if t0 > k + dt.timedelta(hours=REFEREE_WINDOW_H):
        return False
    was = _stamp_dt(prev.get('fetched_at'))
    return was is not None and was < k


def merge_additions(have, path=None):
    """{match_key: row} with the hand-read rows a refresh cannot reach added in. A stored row always wins.

    The additions are not a second writer: they never replace a row the layer already holds, and each carries the
    page it came from and the time it was read. A fixture that comes back into a listing is refreshed by the normal
    path and keeps the fresher row.
    """
    doc = load(path or ADDITIONS, None) or {}
    added = 0
    for rec in doc.get('rows') or []:
        k = rec.get('match_key')
        if k and k not in have:
            have[k] = rec
            added += 1
    return have, added


def load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        return default


def write(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def recount(layer):
    """The counts describe the rows this file holds, not the rows an earlier pass held.

    2026-12-10: the published channel_ys_layer.json said `counts.rows: 60` over a list of 58, and 48 with a
    channel over 46. The fetch pass computes the counts from the list it is about to write, but `--apply`
    collapses two rows for one ysscores page, dedupes them by key after a key migration and drops rows whose
    kickoff is older than STALE_H - and then wrote the file with the counts the fetch pass had left there. A
    count that is carried instead of derived is a count that lies the moment the list changes under it.
    """
    rows = layer.get('matches') or []
    layer['counts'] = {'rows': len(rows),
                       'with_channel': sum(1 for r in rows if r.get('channel')),
                       'with_commentator': sum(1 for r in rows if r.get('commentator'))}
    return layer['counts']


def followed_keys():
    """The fixture keys the feed follows, read from the centre.

    2026-12-09: the fetch round reads one page per GET, 62 s apart, and it was walking every
    competition in match_channels.json - a file that carries no followed flag at all, so the filter cannot live
    there. The centre is where the follow decision is made. A missing or empty centre returns an empty set, and
    the caller then does not filter: reading everything is the old behaviour, reading nothing is a new failure.
    """
    doc = load(CENTRE, None)
    if not doc or not doc.get('matches'):
        return set()
    return {r.get('match_key') for r in doc['matches'] if r.get('match_key') and r.get('followed')}


def fetch(args):
    global LAST_FETCH
    LAST_FETCH = {'pages': 0, 'added': 0, 'first_error': None}
    _REFUSED['count'] = 0
    PAGE_STATUSES[:] = []
    max_pages = int(args.get('--max-pages', '14'))
    dry = '--dry-run' in args
    # --verify-existing also fetches rows that already carry a channel, so a second source can
    # confirm or contradict what the app shows today. Empty rows still come first (they are the
    # bigger gap), then the ones already filled.
    verify = '--verify-existing' in args
    pub = load(CHANNELS, None)
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found next to this script')
    layer = load(LAYER, {'schema': 1, 'matches': []})
    have = {r['match_key']: r for r in layer.get('matches', [])}
    have, _additions = merge_additions(have)
    if _additions:
        print('hand-read rows merged from %s: %d' % (ADDITIONS, _additions))

    # Parent 2026-12-06 08:14Z: a layer row's key is copied from the published row at fetch time, so when the
    # publisher migrates a key every stored row keeps the old one and the key join can never succeed again -
    # that is why 0 of 38 keys matched. Re-key the stored rows against today's published file here, where it
    # costs no network, instead of paying for the same repair inside --apply on every cycle.
    pub_by_key = {r.get('match_key'): r for r in pub['matches']}
    pub_by_legacy = {}
    for r in pub['matches']:
        for lk in r.get('legacy_keys') or []:
            pub_by_legacy.setdefault(lk, []).append(r)
    # the fixture tier: same kickoff and the same two names after norm(). norm() folds the three ysscores
    # spellings that differ from ours, so those rows land here instead of waiting for the apply-time fallback.
    pub_by_fixture = {}
    for r in pub['matches']:
        pub_by_fixture.setdefault((r.get('kickoff_utc'), norm(r.get('home_name_ar') or r.get('home') or ''),
                                   norm(r.get('away_name_ar') or r.get('away') or '')), []).append(r)
    rekeyed = 0
    new_have = {}
    for k, rec in have.items():
        target = pub_by_key.get(k)
        if target is None:
            old = pub_by_legacy.get(k) or []
            if len(old) == 1:
                target = old[0]
        if target is None:
            hits = pub_by_fixture.get((rec.get('kickoff_utc'), norm(rec.get('home') or ''),
                                       norm(rec.get('away') or ''))) or []
            if len(hits) == 1:
                target = hits[0]
        if target is not None and target.get('match_key') and target['match_key'] != rec.get('match_key'):
            hist = set(rec.get('key_history') or [])
            hist.add(rec['match_key'])
            rec['key_history'] = sorted(hist)[-6:]
            rec['match_key'] = target['match_key']
            rekeyed += 1
        new_have[rec['match_key']] = rec
    if rekeyed:
        print('layer keys re-keyed to the published form: %d' % rekeyed)
    have = new_have

    t0 = now()
    todo = []
    referee_due = set()
    backfill = bool(args.get('--backfill'))
    followed = set() if args.get('--all-competitions') else followed_keys()
    outside_scope = 0
    for row in pub['matches']:
        k = kickoff(row)
        if followed and row.get('match_key') not in followed:
            outside_scope += 1
            continue
        prev = have.get(row.get('match_key'))
        # a page read before the whistle could not have stated this fixture's referee, so the row it
        # wrote is not an answer about the referee. It is due one more read, whatever the channel says.
        rr = False if backfill else referee_reread_due(row, prev, t0)
        if rr:
            referee_due.add(row.get('match_key'))
        if backfill:
            # 2026-12-07: every match, not only the next day and a half. The page is where the
            # channel, the commentator and the referee live, so a fixture outside the live window still
            # needs its page read; nearest kickoff first, still one GET per page 62 s apart.
            if not k:
                continue
        elif not rr and (not k or not (t0 - dt.timedelta(hours=LOOKBACK_H) <= k <= t0 + dt.timedelta(hours=LOOKAHEAD_H))):
            continue
        if has_channel(row) and not verify and not rr:
            continue
        if prev and backfill and not verify:
            continue  # already read once: a backfill never re-reads a page that answered
        if prev and not rr:
            fetched = prev.get('fetched_at')
            try:
                age_h = (t0 - dt.datetime.strptime(fetched, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)).total_seconds() / 3600
            except Exception:
                age_h = 99
            close = k - t0 < dt.timedelta(hours=SOON_H)
            if prev.get('channel') or (age_h < REFRESH_H and not close):
                continue
        todo.append((has_channel(row), k, row))
    todo.sort(key=lambda x: (x[0], x[1]) if not backfill else (x[0], x[1]))
    print('targets without a channel in the window: %d (this run: %d, skipped outside the followed set: %d, '
          'referee re-reads due: %d)'
          % (len(todo), min(len(todo), max_pages), outside_scope, len(referee_due)))
    if not todo:
        return 0

    need_tomorrow = any(k.date() > t0.date() for _h, k, _r in todo[:max_pages])
    gap = float(args.get('--gap', GAP))
    idx = ys_index(need_tomorrow, gap)
    if not idx:
        print('no ys fixtures parsed - nothing fetched, layer unchanged')
        return 0

    got = 0
    for i, (_hc, k, row) in enumerate(todo[:max_pages]):
        home = row.get('home_name_ar') or row.get('home')
        away = row.get('away_name_ar') or row.get('away')
        score, mid, swapped = best_match(home, away, idx)
        if not mid or score < 1.35:
            print('  no ys fixture for %s - %s (best %.2f) - left empty' % (home, away, score))
            continue
        url = '%s/ar/match/%s/x' % (BASE, mid)
        if dry:
            print('  WOULD GET %s  (%s - %s, score %.2f)' % (url, home, away, score))
            continue
        if got:
            time.sleep(gap)
        # 2026-12-18 (parent 23:26 EET): `pages` counted the GETs that came back, so a round that asked nothing and a
        # round that asked and was refused both read `pages=0`. Measured on match-channels-file #473:
        # `pages=0 ok=0 refused=0 first_error=None` - the round selected no page because nothing was due, and the
        # stamp guard refused the marker as if the source had failed. `requested` counts the GETs this round
        # attempted, so the two states are two numbers.
        LAST_FETCH['requested'] = (LAST_FETCH.get('requested') or 0) + 1
        try:
            page = get(url)
        except Exception as e:
            print('  GET failed %s: %s' % (url, e))
            if not LAST_FETCH['first_error']:
                LAST_FETCH['first_error'] = str(e)
            if _REFUSED['count'] >= 3:
                print('  source is refusing this runner (a whole page of 429s) - stopping this round instead of '
                      'asking the rest of the pages')
                break
            continue
        got += 1
        LAST_FETCH['pages'] = got
        info = extract(page)
        if not info:
            alt = FALLBACK % mid
            try:
                alt_info = extract(get(alt))
                if alt_info:
                    info, url = alt_info, alt
                    print('  empty on the main domain, read from the fallback: %s' % alt)
            except Exception as e:  # noqa: BLE001
                print('  fallback GET failed %s: %s' % (alt, e))
        rec = {'match_key': row.get('match_key'), 'ys_match_id': mid, 'url': url,
               'home': home, 'away': away, 'competition': row.get('competition'), 'competition_ar': row.get('competition'),
               'kickoff_utc': row.get('kickoff_utc'), 'fetched_at': stamp(),
               'source': 'ysscores', 'match_score': round(score, 2), 'home_away_swapped': swapped}
        rec.update(info)
        if not rec.get('referee') and read_after_kickoff(rec):
            # read after this fixture's own kickoff and the page named no referee: that is the page
            # answering, not a read that has not happened yet. Recorded so the question is not paid for
            # twice and so the feed can tell a page that names none from a page nobody has opened.
            rec['referee_read_after_kickoff_at'] = rec['fetched_at']
        sc, rg = scope_of(info.get('channel'), row.get('competition'))
        rec['broadcast_scope'], rec['region'] = sc, rg
        rec['channel_state'] = 'listed' if info.get('channel') else 'not_listed'
        if row['match_key'] not in have:
            LAST_FETCH['added'] += 1
        have[row['match_key']] = rec
        print('  %-30s %-24s channel=%s commentator=%s' % (
            (home + ' - ' + away)[:30], (row.get('competition') or '')[:24],
            info.get('channel'), info.get('commentator')))
        if row.get('match_key') in referee_due:
            print('  referee re-read after kickoff: %s'
                  % ('named %s' % info['referee'] if info.get('referee') else 'the page still names none'))

    if dry:
        return 0
    layer['matches'] = sorted(have.values(), key=lambda r: (r.get('kickoff_utc') or '', r.get('match_key') or ''))
    layer['schema'] = 1
    # `updated` = الساعة، و`last_read_at` = أقصى قراية في الصفوف (owner 2026-12-16).
    feed_stamp.stamp_from_rows(layer)
    layer['source'] = 'ysscores match pages (/ar/match/<id>/x), "معلومات اللقاء" block'
    layer['note'] = ('Channel/commentator layer for match_channels.json. One GET per match page, 62 s apart. '
                     'A row carries only what the page named; placeholders became null. Applied into '
                     'match_channels.json by this script --apply, never by the Action that fills it.')
    recount(layer)
    write(LAYER, layer)
    print('layer written: %d rows, %d with a channel, %d with a commentator' % (
        layer['counts']['rows'], layer['counts']['with_channel'], layer['counts']['with_commentator']))
    return 0


def chan_id(c):
    t = (c or '').lower()
    t = re.sub(r'\bbe ?in\b|\bbein\b|بي إن|بي ان|بى إن', 'bein', t)
    t = t.replace('سبورت', 'sports').replace('إتش دي', 'hd')
    return re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', t).strip()


COUNTRY_CODES = {'TR', 'NL', 'DE', 'FR', 'IT', 'ES', 'PT', 'US', 'BR', 'ZA', 'SA', 'EG', 'MA', 'TN', 'DZ',
                 'GB', 'EN', 'CH', 'AT', 'BE', 'GR', 'PL', 'CZ', 'SK', 'HR', 'RS', 'UA', 'RU', 'SE',
                 'NO', 'DK', 'JP', 'KR', 'AU', 'MX', 'AR', 'IQ', 'AE', 'QA', 'KW', 'JO', 'LB', 'LY',
                 'SD', 'SY', 'YE', 'OM', 'BH', 'IR', 'IL', 'CA', 'CN', 'IN', 'NG', 'KE'}
ARABIC_MARKERS = ('bein', 'بي إن', 'بي ان', 'بى إن', 'stc', 'شاهد', 'mbc', 'ثمانية', 'thmanyah',
                  'دبي الرياضية', 'دبي', 'ssc', 'أون سبورت', 'on sport', 'اون سبورت', 'النهار', 'dmc',
                  'الشروق', 'المغربية', 'الرياضية', 'الرياضيه', 'أبوظبي', 'ابوظبي', 'الكويت الرياضية',
                  'السعودية الرياضية', 'تليفزيون', 'قناة', 'starzplay', 'starz play', 'شاشا', 'shasha',
                  'shahid', 'osn', 'watch it', 'watchit', 'jawwy', 'جوي', 'تود', 'tod tv', 'الكأس',
                  'time sport', 'on time', 'الحدث', 'extra news', 'cbc', 'صدى البلد')
# broadcaster -> the country whose feed it is. Only names that are unambiguous go in here; anything
# else keeps region null rather than a guess (the app branches on this enum, so a wrong region is
# worse than no region).
LOCAL_BROADCASTERS = (
    ('ziggo', 'NL'), ('espn', 'US'), ('fox sports', 'US'), ('supersport', 'ZA'), ('movistar', 'ES'),
    ('canal+', 'FR'), ('canal plus', 'FR'), ('sky sport', 'DE'), ('sky sports', 'GB'), ('dazn', 'GB'),
    ('sport1', 'DE'), ('tnt sports', 'GB'), ('tnt', 'BR'), ('premiere', 'BR'), ('globosat', 'BR'),
    ('spor toto', 'TR'), ('tivibu', 'TR'), ('trt', 'TR'), ('digiturk', 'TR'), ('ssc', 'SA'),
    ('sky italia', 'IT'), ('now tv', 'IT'), ('dazn italia', 'IT'), ('rtl', 'DE'), ('ard', 'DE'),
    ('zdf', 'DE'), ('rtbf', 'BE'), ('vtm', 'BE'), ('play sports', 'BE'), ('eleven', 'PT'),
    ('sport tv', 'PT'), ('cosmote', 'GR'), ('nova sport', 'GR'), ('arena sport', 'RS'),
    ('sport klub', 'SK'), ('ct sport', 'CZ'), ('polsat', 'PL'), ('canal+ sport', 'PL'),
)
COMP_REGION = (
    ('التركي', 'TR'), ('الهولندي', 'NL'), ('البرتغالي', 'PT'), ('السويسري', 'CH'), ('النمساوي', 'AT'),
    ('التونسية', 'TN'), ('المغربية', 'MA'), ('الجزائرية', 'DZ'), ('جنوب إفريقيا', 'ZA'),
    ('الأمريكي', 'US'), ('البرازيل', 'BR'), ('الإنجليزي', 'GB'), ('الإسباني', 'ES'),
    ('الإيطالي', 'IT'), ('الفرنسي', 'FR'), ('الألماني', 'DE'), ('السعودي', 'SA'),
    ('الأردني', 'JO'), ('العراقي', 'IQ'), ('المصري', 'EG'), ('الإماراتي', 'AE'), ('القطري', 'QA'),
    ('الكويتي', 'KW'), ('البحريني', 'BH'), ('العماني', 'OM'), ('اليمني', 'YE'), ('السوري', 'SY'),
    ('اللبناني', 'LB'), ('الليبي', 'LY'), ('السوداني', 'SD'), ('اليوناني', 'GR'), ('الروسي', 'RU'),
    ('البلجيكي', 'BE'), ('الدنماركي', 'DK'), ('السويدي', 'SE'), ('النرويجي', 'NO'), ('البولندي', 'PL'),
    ('التشيكي', 'CZ'), ('الكرواتي', 'HR'), ('الصربي', 'RS'), ('الأوكراني', 'UA'), ('الياباني', 'JP'),
    ('الكوري', 'KR'), ('الأسترالي', 'AU'), ('المكسيكي', 'MX'), ('الأرجنتيني', 'AR'),
)


def scope_of(channel, competition=None):
    """(broadcast_scope, region) for one channel name.

    arabic  - a pan-Arab or Arabic-language broadcaster the user in Egypt can actually watch;
    local   - the broadcaster of the country the match is played in (beIN Sports HD 2 TR);
    unknown - named by neither table, so nothing is claimed.
    """
    c = (channel or '').lower()
    if not c:
        return None, None
    # A feed that names its own country ("beIN Sports HD 2 TR") is the host country's broadcaster even
    # though the brand is Arabic, so the country token is checked before the Arabic markers.
    for m in re.finditer(r'\b([A-Z]{2})\b', channel or ''):
        if m.group(1) in COUNTRY_CODES:
            return 'local', m.group(1)
    for m in ARABIC_MARKERS:
        if m in c:
            return 'arabic', None
    # A name written in Arabic is an Arabic channel; the competition's country says nothing about the
    # language of the feed (StarzPlay is Arabic even on a Serie A match).
    if re.search(r'[\u0621-\u064a]', channel or ''):
        return 'arabic', None
    region = None
    for name, reg in LOCAL_BROADCASTERS:
        if name in c:
            region = reg
            break
    if region is None and competition:
        for key, reg in COMP_REGION:
            if key in competition:
                region = reg
                break
    m = re.search(r'\b([A-Z]{2})\b', channel or '')
    if region is None and m:
        region = m.group(1)
    return 'local', region


def round_entry(last_fetch, max_pages, statuses, at=None):
    """The line one fetch round writes: how many pages, and what the source said to each of them.

    Pipeline parent 2026-12-10 (0237): `pages` alone cannot tell a quiet round from a refused one - 9 pages read is
    the same number whether the tenth page answered 200 or 403. `page_statuses` keeps the answers in order (the last
    forty), `pages_refused` counts the ones that were not 200, and `refused_codes` names them, so the next refusal
    is a fact in the file rather than something worked out from an absence.
    """
    statuses = list(statuses or [])
    ok = sum(1 for x in statuses if x == 200)
    refused = [x for x in statuses if x != 200]
    return {'at': at or stamp(), 'pages': (last_fetch or {}).get('pages') or 0,
            'pages_requested': (last_fetch or {}).get('requested') or 0,
            'rows_added': (last_fetch or {}).get('added') or 0, 'max_pages': max_pages,
            'first_error': (last_fetch or {}).get('first_error'),
            'page_statuses': statuses[-40:], 'pages_ok': ok, 'pages_refused': len(refused),
            'refused_codes': sorted({str(x) for x in refused})}


def maybe_fetch_in_cycle(max_pages=6, gap_min=30):
    """Fetch a small round from inside the publisher's cycle.

    The dedicated GitHub Action for this fetch never fired once (0 runs while every other scheduled
    workflow on the repo ran), so the fetch rides the cycle that is known to run. Bounded on purpose:
    a few pages per round, the same 62 s gap the data owner asked for, and at most one round every
    gap_min minutes. Every round writes a line to pipeline/ys_fetch_log.json - time, pages, rows
    added, first error - because the failure being fixed is a lane that stops without saying so.
    """
    state = load(FETCH_STATE, {'schema': 1})
    try:
        age_min = (now() - dt.datetime.strptime(state.get('last_round_at') or '',
                                                '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
                   ).total_seconds() / 60
    except Exception:
        age_min = 1e9
    if age_min < gap_min:
        print('ys fetch round skipped: last round %.0f min ago (gap %d min)' % (age_min, gap_min))
        return 0
    global LAST_FETCH
    LAST_FETCH = {'pages': 0, 'requested': 0, 'added': 0, 'first_error': None}
    _REFUSED['count'] = 0
    try:
        fetch({'--max-pages': str(max_pages), '--verify-existing': True})
    except SystemExit as e:
        LAST_FETCH['first_error'] = str(e)
    except Exception as e:
        LAST_FETCH['first_error'] = '%s: %s' % (type(e).__name__, e)
    entry = round_entry(LAST_FETCH, max_pages, PAGE_STATUSES)
    log = load(FETCH_LOG, {'schema': 1, 'rounds': []})
    log['rounds'] = (log.get('rounds') or []) + [entry]
    log['rounds'] = log['rounds'][-400:]
    log['updated'] = entry['at']
    os.makedirs(os.path.dirname(FETCH_LOG), exist_ok=True)
    write(FETCH_LOG, log)
    state['schema'] = 1
    state['last_round_at'] = entry['at']
    write(FETCH_STATE, state)
    print('ys fetch round %s: pages_requested=%d pages=%d ok=%d refused=%d %s rows_added=%d first_error=%s'
          % (entry['at'], entry['pages_requested'], entry['pages'], entry['pages_ok'], entry['pages_refused'],
             ','.join(entry['refused_codes']) or '-', entry['rows_added'], entry['first_error']))
    return 0


def _reg_key(nm):
    return ar .fold (nm ,form =None ,keep =r'[^0-9a-z\u0600-\u06ff]+')


_REG_IDS = None


def _registry_ids():
    """Folded channel name -> channel_id, from channels_frequencies.json. Read once."""
    global _REG_IDS
    if _REG_IDS is None:
        out = {}
        try:
            doc = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
            chans = doc.get('channels') or []
        except (OSError, ValueError):
            chans = []
        for c in chans:
            cid = c.get('channel_id')
            if not cid:
                continue
            for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
                k = _reg_key(s)
                if k:
                    out.setdefault(k, cid)
            out.setdefault(_reg_key(cid), cid)
        _REG_IDS = out
    return _REG_IDS


def pair_channel_id(channel):
    """(channel_id, state): a registry key, or None and the reason there is none.

    2026-12-09: this lane wrote chan_id(ch) into channel_id, and chan_id folds a name into a
    slug, so the served row for 2026-12-09|13:00 carried channel_id «الوطنية 2» - a display name where an id belongs,
    which the gate's registry rule names and which the centre cannot place. The tvguide lane stopped doing this on
    2026-12-07 ("an id comes from the registry or it is null"); this lane kept it.

    No fuzzy matching: the name is an exact registry name, alias, or key after folding, and otherwise there is no id
    and the pair says so.
    """
    k = _reg_key(channel)
    cid = _registry_ids().get(k) if k else None
    if cid:
        return cid, 'registry name'
    return None, 'not a registry name, alias or key after folding, so no id is claimed'


def make_pair(ch, cm, sc, rg, url=None, read_at=None):
    """The pair this lane writes, carrying the id it can prove and the page it read the name off.

    2026-12-10: the lane reads the fixture's ysscores match page - `channel_ys_layer.json`
    records `url` and `fetched_at` on the very row this pair is built from - and the pair it wrote named the site
    and not the page. 107 of the 225 names on the card had no page because of it. The page and the moment are
    passed in, not invented: a caller with neither still writes a pair with neither.
    """
    cid, cid_state = pair_channel_id(ch)
    pair = {'channel': ch, 'commentator': cm or None,
            'sources': ['ysscores'], 'platform': None,
            'tags': [{'origin': 'ys', 'source': 'ysscores'}],
            'origin': 'ys', 'origin_set': ['ys'],
            'source_label': 'ysscores.com', 'channel_id': cid,
            'broadcast_scope': sc, 'region': rg}
    if url:
        pair['source_url'] = url
    if read_at:
        pair['checked_at'] = read_at
        if (cm or '').strip():
            # the page was read and the name was taken off it in the same read: this is the moment the NAME was
            # read, which is what a reader asking "when did you learn this" needs
            pair['commentator_read_at_utc'] = read_at
    if cid is None:
        pair['channel_id_state'] = cid_state
    return pair


def apply_layer(args):
    dry = '--dry-run' in args
    pub = load(CHANNELS, None)
    layer = load(LAYER, None) or {'schema': 1, 'matches': []}
    # The hand-read rows are merged before anything reads the layer: a refresh that rebuilt the file without them
    # must still apply them, and the file gets them back below. Merging after the join would be too late - the row
    # would be in memory and not in the file, which is the same half-hour window in another place.
    _have, _additions = merge_additions({r['match_key']: r for r in layer.get('matches') or []})
    layer['matches'] = list(_have.values())
    if _additions:
        print('hand-read rows merged from %s: %d' % (ADDITIONS, _additions))
    if not pub or 'matches' not in pub:
        sys.exit('match_channels.json not found')
    if not layer or not layer.get('matches'):
        print('no layer rows to apply')
        return 0
    by_key = {r.get('match_key'): r for r in pub['matches']}
    # The published file is rebuilt every few minutes and its keys move with the team ids it resolves, so a layer row
    # can lose its key while still describing the same fixture. Join on kickoff + names as a fallback, and only when
    # that is unambiguous: a channel attached to the wrong match is worse than one that is not attached.
    by_fixture = {}
    for r in pub['matches']:
        k = (r.get('kickoff_utc'), norm(r.get('home_name_ar') or r.get('home')),
             norm(r.get('away_name_ar') or r.get('away')))
        by_fixture.setdefault(k, []).append(r)

    # the publisher now rewrites keys into a stable form and keeps the old ones on each row, so a layer row written
    # before that change still finds its fixture through legacy_keys.
    by_legacy = {}
    for r in pub['matches']:
        for lk in r.get('legacy_keys') or []:
            by_legacy.setdefault(lk, []).append(r)

    def find_row(rec):
        row = by_key.get(rec.get('match_key'))
        if row is not None:
            return row, 'key'
        old = by_legacy.get(rec.get('match_key')) or []
        if len(old) == 1:
            return old[0], 'legacy'
        hits = by_fixture.get((rec.get('kickoff_utc'), norm(rec.get('home')), norm(rec.get('away')))) or []
        if len(hits) == 1:
            return hits[0], 'fixture'
        # Close names: same kickoff AND same competition, and the winner has to be unambiguous.
        # Parent 2026-12-06 01:49Z: the competition has to agree and a second candidate rejects the tier.
        # Parent 2026-12-06 08:14Z: a channel matched by name similarity to the wrong fixture is worse than a
        # missing channel - an empty footer is honest, a wrong broadcaster is a quiet lie nobody can catch by
        # looking. So the tier is now closed unless the best candidate clears CLOSE_MIN and beats the runner-up
        # by CLOSE_MARGIN. Anything else is left unmatched and counted, with both names printed.
        scored = name_candidates(rec)
        if not scored:
            return None, None
        best_ratio, best_row = scored[0]
        runner = scored[1][0] if len(scored) > 1 else 0.0
        if best_ratio < CLOSE_MIN or (best_ratio - runner) < CLOSE_MARGIN:
            ambiguous.append({'fixture': '%s - %s' % (rec.get('home'), rec.get('away')),
                              'kickoff_utc': rec.get('kickoff_utc'),
                              'competition': rec.get('competition'), 'competition_ar': rec.get('competition'),
                              'best': '%s - %s' % (best_row.get('home_name_ar') or best_row.get('home'),
                                                   best_row.get('away_name_ar') or best_row.get('away')),
                              'best_ratio': round(best_ratio, 3), 'runner_up_ratio': round(runner, 3),
                              'reason': 'ambiguous close-name match, left unmatched'})
            return None, None
        return best_row, 'names'

    def name_candidates(rec):
        a = norm((rec.get('home') or '') + (rec.get('away') or ''))
        comp = norm(rec.get('competition') or '')
        scored = []
        for r in pub['matches']:
            if r.get('kickoff_utc') != rec.get('kickoff_utc'):
                continue
            if norm(r.get('competition') or '') != comp:
                continue
            b = norm((r.get('home_name_ar') or '') + (r.get('away_name_ar') or ''))
            ratio = difflib.SequenceMatcher(None, a, b).ratio()
            if ratio >= 0.80:
                scored.append((ratio, r))
        scored.sort(key=lambda x: -x[0])
        return scored

    # One fixture can be in the layer twice: the same ysscores page fetched under two key shapes (the key moved
    # when the publisher re-resolved the teams), with the names spelled a little differently each time. Collapse
    # those before the join - two rows for one page are one row, and leaving both in makes the unmatched count lie.
    def page_identity(r):
        if r.get('ys_match_id'):
            return ('ys', r['ys_match_id'])
        return ('f', r.get('kickoff_utc'), norm(r.get('home') or ''), norm(r.get('away') or ''))
    by_page = {}
    for r in layer['matches']:
        k = page_identity(r)
        prev = by_page.get(k)
        if prev is None:
            by_page[k] = r
            continue
        # A row that names nothing on a field holds None, and comparing that to a str raises rather than ranking:
        # 2026-12-12 the whole channels lane died here on `'>' not supported between 'NoneType' and 'str'`, so the
        # file it publishes was never written. The comparison asks which row is richer, so a field that says nothing
        # counts as the empty string and the two rows rank instead of crashing the lane.
        def _ranked(r):
            return tuple('' if r.get(f) is None else str(r.get(f)) for f in ('channel', 'commentator'))
        richer = r if _ranked(r) > _ranked(prev) else prev
        other = prev if richer is r else r
        for f in ('channel', 'commentator', 'channel_state', 'ys_match_id', 'url', 'fetched_at', 'home', 'away'):
            if not richer.get(f) and other.get(f):
                richer[f] = other[f]
        richer['key_history'] = sorted(set((richer.get('key_history') or []) + (other.get('key_history') or [])
                                           + [other.get('match_key') or '']))[-6:]
        by_page[k] = richer
    collapsed = len(by_page) != len(layer['matches'])
    if collapsed:
        print('layer rows collapsed by ysscores page: %d -> %d' % (len(layer['matches']), len(by_page)))
        layer['matches'] = sorted(by_page.values(), key=lambda r: (r.get('kickoff_utc') or '', r.get('match_key') or ''))

    added = pairs_added = comm_added = migrated = 0
    # 2026-12-06 19:19Z (main): the block's own headings are not values. A layer row or a published row that
    # carries one is a parse artefact from before the read was fixed, so it is cleared here too - the corrected
    # value comes back from the layer in this same pass, and the artefact never survives a cycle.
    purged = 0
    for rec in layer['matches']:
        for f in ('channel', 'commentator'):
            if is_label(rec.get(f)):
                rec[f] = None
                purged += 1
    for row in pub['matches']:
        for f in ('channel', 'commentator_ar'):
            if is_label(row.get(f)):
                row[f] = None
                purged += 1
        pairs_now = row.get('pairs') or []
        keep = [p for p in pairs_now if not is_label(p.get('channel')) and not is_label(p.get('commentator'))]
        if len(keep) != len(pairs_now):
            purged += len(pairs_now) - len(keep)
            row['pairs'] = keep
            # the app reads row['channel'] and row['commentator_ar']: after the artefact goes they have to name
            # the pair that is still there, not the value the artefact left behind
            nxt = next((p for p in keep if p.get('channel')), None)
            row['channel'] = nxt.get('channel') if nxt else None
            row['commentator_ar'] = nxt.get('commentator') if nxt else None
        conflicts = row.get('broadcast_conflict') or []
        if conflicts:
            # a conflict recorded against a heading is the artefact talking to itself, not a second source
            kept_c = []
            for c in conflicts:
                if is_label(c.get('chosen')):
                    purged += 1
                    continue
                kept_after = [k for k in (c.get('kept_after') or []) if not is_label(k)]
                if kept_after:
                    c['kept_after'] = kept_after
                    kept_c.append(c)
            row['broadcast_conflict'] = kept_c or None
    if purged:
        print('page headings purged from channel/commentator values: %d' % purged)
    name_hits = []
    ambiguous = []
    joined_by = {'key': 0, 'legacy': 0, 'fixture': 0, 'names': 0, 'missed': 0}
    # every pair in the file carries a scope, not only the ones this run touched: the app sorts on it
    scoped = 0
    rescore = '--rescore' in args
    for r0 in pub['matches']:
        for pr in r0.get('pairs') or []:
            if 'broadcast_scope' not in pr or rescore:
                sc0, rg0 = scope_of(pr.get('channel'), r0.get('competition'))
                pr['broadcast_scope'], pr['region'] = sc0, rg0
                scoped += 1
    if scoped:
        print('scope backfilled on %d pairs' % scoped)
    for rec in layer['matches']:
        row, how = find_row(rec)
        joined_by[how or 'missed'] += 1
        if row is None:
            continue
        if how != 'key' and row.get('match_key') and row['match_key'] != rec.get('match_key'):
            # Rewrite the stored key into the publisher's current form the first time a row joins any other way,
            # so legacy_keys is a one-cycle bridge instead of a permanent dependency.
            old = rec.get('match_key')
            if how == 'names':
                name_hits.append({'ratio': round((name_candidates(rec) or [(0, None)])[0][0], 3),
                                  'from': old, 'to': row['match_key'],
                                  'fixture': '%s - %s' % (rec.get('home'), rec.get('away')),
                                  'candidate': '%s - %s' % (row.get('home_name_ar') or row.get('home'),
                                                            row.get('away_name_ar') or row.get('away')),
                                  'competition': rec.get('competition'), 'competition_ar': rec.get('competition'),
                                  'kickoff_utc': rec.get('kickoff_utc'),
                                  'joined': how, 'at': stamp()})
            hist = [h for h in (rec.get('key_history') or []) if h != old]
            if old:
                hist.append(old)
            rec['key_history'] = hist[-6:]
            rec['match_key'] = row['match_key']
            migrated += 1
        changed = False
        ch, cm = rec.get('channel'), rec.get('commentator')
        if ch:
            ids = {chan_id(p.get('channel')) for p in (row.get('pairs') or [])}
            if chan_id(ch) not in ids:
                sc, rg = rec.get('broadcast_scope'), rec.get('region')
                pair = make_pair(ch, cm, sc, rg, url=rec.get('url'), read_at=rec.get('fetched_at'))
                previous = [p.get('channel') for p in (row.get('pairs') or []) if p.get('channel')]
                # Parent 2026-12-06 00:51Z: keep the old pair (nothing is deleted) but the app must show
                # the channel that is true today. ysscores is a live read of today's page and agreed with
                # the goal.com/ar table on the one row we could check both ways, so its pair goes FIRST and
                # the single field the app reads is set to it. The disagreement stays on the row.
                row.setdefault('pairs', []).insert(0, pair)
                if previous:
                    # a conflict list cleared by the purge is null, not a list: append to whatever is there
                    row['broadcast_conflict'] = (row.get('broadcast_conflict') or []) + [{
                        'kept_after': previous, 'chosen': ch, 'source': 'ysscores',
                        'fetched_at': rec.get('fetched_at'),
                        'reason': 'ysscores match page names a different channel than the one already '
                                  'published; the published value is kept as a later pair, not deleted'}]
                row['channel'] = ch
                if cm:
                    pair['commentator_source'] = 'ysscores'
                    # the row's channel just moved to this pair, so its commentator follows the pair: a name
                    # read for the channel that was published before is not a name for this one
                    commentator_lane.set_commentator(row, cm, 'ysscores', field='commentator_ar',
                                                     source_key='commentator_ar_source',
                                                     previous_key='commentator_ar_previous', force=True)
                pairs_added += 1
                changed = True
            elif cm:
                for p in row['pairs']:
                    if chan_id(p.get('channel')) == chan_id(ch):
                        had = (p.get('commentator') or '').strip()
                        # 2026-12-07: the page is asked again on every build, not only when
                        # the pair is empty; the name this lane replaces stays visible on the pair
                        moved = commentator_lane.set_commentator(p, cm, 'ysscores')
                        if not had or moved:
                            # the page named this channel's commentator: the pair now rests on two sources
                            if 'ysscores' not in (p.get('sources') or []):
                                p.setdefault('sources', []).append('ysscores')
                            origins_set = set(p.get('origin_set') or ([p['origin']] if p.get('origin') else []))
                            origins_set.add('ys')
                            p['origin_set'] = sorted(origins_set)
                            commentator_lane.set_commentator(
                                row, cm, 'ysscores', field='commentator_ar',
                                source_key='commentator_ar_source', previous_key='commentator_ar_previous')
                            comm_added += 1
                            changed = True
                        break
        if changed:
            for pr in row.get('pairs') or []:
                if 'broadcast_scope' not in pr or rescore:
                    sc2, rg2 = scope_of(pr.get('channel'), row.get('competition'))
                    pr['broadcast_scope'], pr['region'] = sc2, rg2
            origins = set()
            for p in row.get('pairs') or []:
                origins.update(p.get('origin_set') or [p.get('origin')] if p.get('origin') else [])
            row['kickoff_time_sources'] = 'confirmed' if len(origins) >= 2 else 'single_source'
            row['channel_state'] = 'listed'
            # 2026-12-07: no note is written into the served file (it named the source).
            if any(p.get('commentator') for p in row.get('pairs') or []):
                row['commentator_state'] = 'announced'
            added += 1
    # one layer row per fixture: after key migration two rows can land on the same key, keep the richer one
    dedup = {}
    for rec in layer['matches']:
        k = rec.get('match_key')
        prev = dedup.get(k)
        if prev is None:
            dedup[k] = rec
            continue
        richer = rec if (rec.get('channel'), rec.get('commentator')) > (prev.get('channel'), prev.get('commentator')) else prev
        other = prev if richer is rec else rec
        for f in ('channel', 'commentator', 'channel_state', 'ys_match_id', 'url', 'fetched_at'):
            if not richer.get(f) and other.get(f):
                richer[f] = other[f]
        richer['key_history'] = sorted(set((richer.get('key_history') or []) + (other.get('key_history') or [])))[-6:]
        dedup[k] = richer
    if len(dedup) != len(layer['matches']):
        print('layer rows deduped by key: %d -> %d' % (len(layer['matches']), len(dedup)))
        layer['matches'] = sorted(dedup.values(), key=lambda r: (r.get('kickoff_utc') or '', r.get('match_key') or ''))
        collapsed = True
    # a fixture that kicked off more than a day ago is no longer something the layer can usefully apply (the
    # published row already carries whatever it learned), so the unmatched count does not grow with old rows
    cutoff = (now() - dt.timedelta(hours=STALE_H)).strftime('%Y-%m-%dT%H:%M:%SZ')
    stale = [r for r in layer['matches'] if (r.get('kickoff_utc') or '') < cutoff]
    if stale:
        print('layer rows dropped, kickoff older than %dh: %d' % (STALE_H, len(stale)))
        layer['matches'] = [r for r in layer['matches'] if (r.get('kickoff_utc') or '') >= cutoff]
        collapsed = True
    total_joined = sum(joined_by.values())
    print('layer rows joined: %d by key, %d by legacy key, %d by kickoff+names, %d by close names, %d unmatched'
          % (joined_by['key'], joined_by['legacy'], joined_by['fixture'], joined_by['names'], joined_by['missed']))
    if migrated:
        print('keys rewritten to the published form: %d (next cycle should join them by key)' % migrated)
    if total_joined and joined_by['key'] == 0:
        print('!! KEY JOIN FAILED: 0 of %d layer rows matched the published key. The layer is riding a fallback '
              'path; if this is not the cycle that migrates the keys, the layer is silently detached.' % total_joined)
    if ambiguous:
        print('close-name ambiguous, left unmatched: %d' % len(ambiguous))
        for a in ambiguous:
            print('  LEFT UNMATCHED %s  ~  %s  (%s; best %.3f vs runner-up %.3f)' % (
                a['fixture'], a['best'], a['competition'], a['best_ratio'], a['runner_up_ratio']))
    if name_hits:
        log = load(NAME_LOG, {'schema': 1, 'matches': []})
        log['matches'] = (log.get('matches') or []) + name_hits
        log['matches'] = log['matches'][-300:]
        log['updated'] = stamp()
        os.makedirs(os.path.dirname(NAME_LOG), exist_ok=True)
        write(NAME_LOG, log)
        for h in name_hits:
            print('  close-name join: %s  ->  %s  (%s, ratio %s)' % (
                h['fixture'], h['candidate'], h['competition'], h.get('ratio')))
    if not added and not scoped and not migrated and not collapsed and not purged and not _additions:
        print('layer already applied - no change')
        return 0
    if dry:
        print('WOULD apply: %d rows, %d pairs, %d commentators' % (added, pairs_added, comm_added))
        return 0
    # both stamps: `updated` is this script's own log field, `updated_at` is the one a reader sees. Writing only
    # `updated` left match_channels.json's updated_at frozen at the last full build while --apply changed rows
    # (2026-12-07: ys-backfill and backfill-channel-layer patch a file a previous run wrote).
    pub['updated'] = stamp()
    pub['updated_at'] = pub['updated']
    # 2026-12-16 (parent 23:53 EET): no fallback. Measured on origin/main: this file's header read
    # `last_read_at 2026-12-16T19:54:30Z` while the newest read stamp in its own rows was `2026-12-16T05:41:57Z` -
    # 14 hours apart - and 802 of 1254 rows carry no read stamp at all. The fallback was another file's clock
    # standing in for a read, so the header said "fresh" about a file nobody had read. A field that says "last read"
    # is the newest read in the rows, or null: a stamp carried from another file is not a stamp.
    feed_stamp.stamp_from_rows(pub)
    pub['broadcast_scope_rule'] = ('broadcast_scope: arabic = a pan-Arab or Arabic-language channel the user '
                                   'in Egypt can watch; local = the broadcaster of the country the match is '
                                   'played in (region = ISO country); unknown = neither table names it, so '
                                   'nothing is claimed. Arabic sorts first in broadcasts.')
    from refresh_channels import channel_state_of
    for m in pub['matches']:
        m['channel_state'] = channel_state_of(m)
    write(CHANNELS, pub)
    if migrated or collapsed or _additions:
        feed_stamp.stamp_from_rows(layer)
        recount(layer)
        write(LAYER, layer)
    print('applied: %d rows, %d channel pairs, %d commentators, %d pairs scoped, %d keys migrated, %d headings purged' % (
        added, pairs_added, comm_added, scoped, migrated, purged))
    return 0


def main():
    args = dict()
    mode = 'fetch'
    i = 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == '--apply':
            mode = 'apply'
        elif a.startswith('--') and a in ('--max-pages', '--gap'):
            i += 1
            args[a] = sys.argv[i]
        else:
            args[a] = True
        i += 1
    return apply_layer(args) if mode == 'apply' else fetch(args)


if __name__ == '__main__':
    sys.exit(main())

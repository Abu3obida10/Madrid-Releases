"""A desk whose own site lists its articles is read from that list, not from a Google News mirror.

A Google News query answers with `news.google.com/rss/articles` links and nothing else, so a desk read through
one keeps no rows at all: measured 2026-12-10, five desks answered 30 rows each and all 150 were mirror links.
The publisher's own page carries the article's address and its own publish time, which is what a row needs.

Two rules hold for every reader here. A time comes from the article, never from the moment it was fetched: a
row whose page carries no readable date is counted and left out, because a guessed time puts an old story on the
screen as new. And a reader that fails returns nothing and says why - the build skips the desk and reports it,
and never goes red over one desk.
"""
import datetime as dt
import html as _html
import re
import urllib.request

from net_url import quote_url  # an article link carries Arabic, and the request line has to be ascii

BROWSER_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/121.0 Safari/537.36')
# A build runs every five minutes, so a reader that opened every link on a front page would be a crawler and
# would spend the build's whole minute on one desk. The cap is the bound; the window test below decides what is
# kept.
MAX_ARTICLES = 12
WINDOW_HOURS = 24


def _get(url, timeout=20):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': BROWSER_UA,
                                                          'Accept-Language': 'ar,en;q=0.8'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode('utf-8', 'replace')


def _utc(iso):
    when = dt.datetime.fromisoformat(iso.strip().replace('Z', '+00:00'))
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return when.astimezone(dt.timezone.utc)


def _stamp(when):
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


def filgoal(src, now, diag=None, window_hours=WINDOW_HOURS, fetch=None):
    """filgoal's front page lists its newest articles; each article page carries its own datePublished.

    The sitemap is not a road here: measured 2026-12-10, every one of its sections ended at 2025-12-30 while the
    front page was carrying article 543777 published that morning. The front page is the live list.
    """
    fetch = fetch or _get
    home = fetch(src['url'])
    if diag is not None:
        diag['code'] = 200
        diag['checked_at'] = _stamp(now)
    seen, ids = set(), []
    for m in re.finditer(r'href="/articles/(\d+)', home):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            ids.append(m.group(1))
    # the front page's order is not the newest first, and the cap has to keep the newest: the id is the order
    ids.sort(key=int, reverse=True)
    if diag is not None:
        diag['items'] = len(ids)
    rows = []
    for aid in ids[:MAX_ARTICLES]:
        if diag is not None:
            diag['opened'] = diag.get('opened', 0) + 1
        try:
            page = fetch('https://www.filgoal.com/articles/%s' % aid)
        except Exception:  # noqa: BLE001 - one article that will not load is not the desk going quiet
            continue
        found = re.search(r'"datePublished"\s*:\s*"([^"]+)"', page)
        if not found:
            if diag is not None:
                diag['undated'] = diag.get('undated', 0) + 1
            continue
        try:
            when = _utc(found.group(1))
        except ValueError:
            if diag is not None:
                diag['undated'] = diag.get('undated', 0) + 1
            continue
        if (now - when).total_seconds() > window_hours * 3600:
            continue
        title = re.search(r'<title>(.*?)</title>', page, re.S)
        title = _html.unescape(title.group(1)).strip() if title else ''
        # the page's own title is "FilGoal | <section> | <headline>"; only the headline belongs on the strip
        title = re.sub(r'^FilGoal\s*\|\s*[^|]{0,40}\|\s*', '', title).strip()
        if not title:
            continue
        rows.append((_stamp(when), title, 'https://www.filgoal.com/articles/%s' % aid, False, ''))
    rows.sort(key=lambda r: r[0], reverse=True)
    return rows


READERS = {'filgoal': filgoal}


def read_desk(src, now, diag=None):
    """The rows a desk's own page carries, or [] when it carries none. Never raises for a page that will not load."""
    reader = READERS.get(src.get('page_kind'))
    if reader is None:
        return []
    try:
        return reader(src, now, diag)
    except Exception as exc:  # noqa: BLE001 - the desk is skipped and named; the build is not this desk's
        if diag is not None:
            diag['error'] = '%s: %s' % (type(exc).__name__, str(exc)[:120])
        return []

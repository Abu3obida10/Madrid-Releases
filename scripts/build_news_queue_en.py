#!/usr/bin/env python3
"""English football items, held in a queue, untranslated, never served.

Owner 2026-12-07 (parent): the worldwide feed is four outlets, not all sites. BBC Sport football, ESPN soccer,
Football365 and the Evening Standard carry almost all of the English items that are new; Sky adds one in
nineteen and talkSPORT mixes in the NFL, boxing and horse racing, so neither is in the list.

Nothing here reaches news.json. The ticker serves Arabic only and a Latin character on that bar is worse than
one fewer headline, so an English item waits in this queue until a translation step exists. When it does, the
merge is a translation of `title_en` plus this item's source, url and published_at - not a rebuild.

The duplicate count is honest about its own limit: it compares English items against other English items. An
English item cannot be matched to an Arabic one before it is translated, so the true duplicate rate across
both feeds is higher than this file reports, never lower.

Usage: build_news_queue_en.py [--write] [--now ISO]
"""
import datetime as dt
import hashlib
import html as _html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'news_queue_en.json')
UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per feed)'
WINDOW_H = 24

# Owner 2026-12-07 (parent): four outlets. A feed that stops earning its place is removed, not widened.
FEEDS = (
    ('bbc', 'BBC Sport football', 'https://feeds.bbci.co.uk/sport/football/rss.xml'),
    ('espn', 'ESPN soccer', 'https://www.espn.com/espn/rss/soccer/news'),
    ('f365', 'Football365', 'https://www.football365.com/feed'),
    ('standard', 'Evening Standard', 'https://www.standard.co.uk/sport/football/rss'),
)

# what touches him: his clubs, his leagues, the big clubs, and the players a football reader follows. A story
# that names one of these is ours on its own.
STRONG = ('real madrid', 'arsenal', 'ahly', 'al ahly', 'la liga', 'laliga', 'champions league',
          'premier league', 'egypt', 'uefa', 'fifa', 'world cup', 'ancelotti', 'mbappe', 'bellingham',
          'vinicius', 'barcelona', 'liverpool', 'manchester', 'man utd', 'man city', 'chelsea',
          'tottenham', 'spurs', 'bayern', 'juventus', 'psg', 'milan', 'inter', 'dortmund', 'napoli',
          'atletico', 'sevilla', 'betis', 'zamalek', 'pyramids')
# these only carry a story when the line is football at all: "conference final" is not a football word
WEAK = ('transfer', 'signs', 'signing', 'sacked', 'sack', 'injury', 'injured', 'final')
FOOTBALL_WORD = ('football', 'soccer', 'club', 'manager', 'fc', 'goal', 'league', 'cup', 'striker',
                 'midfielder', 'defender', 'keeper', 'derby', 'squad', 'boss', 'coach', 'fixture')

# a feed that carries other sports too: an item that names one of these and no football word is not ours
OTHER_SPORT = ('nfl', 'nba', 'mlb', 'nhl', 'boxing', 'fury', 'joshua', 'horse racing', 'cricket',
               'rugby', 'tennis', 'golf', 'formula 1', 'f1', 'darts', 'ufc', 'olympics')

STOP = set('the a an and or of to in for on at with from by is are was were be been will would could '
           'his her their its this that as after before over under new says say said win wins beat '
           'beats out up down into more than about'.split())


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def get(url, timeout=20):
    req = urllib.request.Request(quote_url(url), headers={
        'User-Agent': UA,
        'Accept': 'application/rss+xml,application/xml,text/xml,*/*',
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _when(raw):
    raw = (raw or '').strip()
    if not raw:
        return None
    import email.utils
    try:
        at = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            at = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except ValueError:
            return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.timezone.utc)
    return at.astimezone(dt.timezone.utc)


def parse_feed(raw):
    """[(title, url, published_at)] from an RSS or Atom document, undated items dropped."""
    out = []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return out
    for node in root.iter():
        if node.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        title, link, when = None, None, None
        for ch in node:
            tag = ch.tag.split('}')[-1]
            if tag == 'title' and ch.text:
                title = ' '.join(_html.unescape(ch.text).split())
            elif tag == 'link':
                link = (ch.text or '').strip() or ch.attrib.get('href')
            elif tag in ('pubDate', 'updated', 'published') and ch.text:
                when = _when(ch.text)
        if title and link and when:
            out.append((title, link.strip(), when))
    return out


def is_his_football(title):
    """Football, and a story that touches him. A generic word like "final" on its own is not enough."""
    t = (title or '').lower()
    football = any(w in t for w in FOOTBALL_WORD) or any(w in t for w in STRONG)
    if any(w in t for w in OTHER_SPORT) and not football:
        return False
    if any(w in t for w in STRONG):
        return True
    return football and any(w in t for w in WEAK)


def tokens(title):
    return {w for w in re.findall(r"[a-z']{4,}", (title or '').lower()) if w not in STOP}


def item_id(title):
    return hashlib.sha1(' '.join((title or '').lower().split()).encode('utf-8')).hexdigest()[:12]


def collect(feeds, now, fetch=get):
    """(items, counts). One item per story: a second outlet reporting it joins `also_in`, never a second row."""
    items, per, seen = [], {}, []
    seen_total = in_window = his = dups = 0
    for key, name, url in feeds:
        try:
            rows = parse_feed(fetch(url))
        except Exception as e:  # noqa: BLE001 - a dead feed must not stop the queue
            per[key] = {'name': name, 'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:80]),
                        'items': 0}
            continue
        seen_total += len(rows)
        kept = 0
        for title, link, when in rows:
            if now - when > dt.timedelta(hours=WINDOW_H):
                continue
            in_window += 1
            if not is_his_football(title):
                continue
            his += 1
            kept += 1
            tk = tokens(title)
            match = next((it for it, prev in zip(items, seen) if len(tk & prev) >= 2), None)
            if match is not None:
                dups += 1
                if name not in match['also_in']:
                    match['also_in'].append(name)
                continue
            seen.append(tk)
            items.append({'id': item_id(title), 'title_en': title, 'source': key, 'source_name': name,
                          'url': link, 'published_at': when.strftime('%Y-%m-%dT%H:%M:%SZ'),
                          'also_in': [], 'needs': 'translation'})
        per[key] = {'name': name, 'ok': True, 'items': kept}
    items.sort(key=lambda i: i['published_at'], reverse=True)
    counts = {'feeds_read': sum(1 for v in per.values() if v['ok']), 'feeds_total': len(feeds),
              'items_seen': seen_total, 'items_in_window': in_window, 'his_football': his,
              'unique_after_dedupe': len(items), 'duplicates': dups}
    return items, {'counts': counts, 'per_feed': per}


def main(argv):
    args = set(argv[1:])
    now = now_utc()
    for a in list(args):
        if a.startswith('--now='):
            now = dt.datetime.strptime(a.split('=', 1)[1], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    items, meta = collect(FEEDS, now)
    doc = {
        'run_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'window_hours': WINDOW_H,
        'served': False,
        'note': ('English items held for translation. This file is never served: news.json carries Arabic only, '
                 'because a Latin character on the ticker is worse than one fewer headline. title_en is the '
                 "source's own words; an item enters news.json only after a translation step writes its Arabic "
                 'headline, and it carries its source, url and published_at with it. The duplicate count here is '
                 'English against English: an English item cannot be matched to an Arabic one before translation, '
                 'so the true duplicate rate across both feeds is higher than this number, never lower.'),
        'counts': meta['counts'],
        'per_feed': meta['per_feed'],
        'items': items,
    }
    print('feeds %d/%d, seen %d, in window %d, his football %d, unique %d, duplicates %d'
          % (doc['counts']['feeds_read'], doc['counts']['feeds_total'], doc['counts']['items_seen'],
             doc['counts']['items_in_window'], doc['counts']['his_football'],
             doc['counts']['unique_after_dedupe'], doc['counts']['duplicates']))
    for it in items[:10]:
        print('  %s  [%s]  %s' % (it['published_at'], it['source_name'], it['title_en'][:90]))
    if '--write' in args:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('written %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

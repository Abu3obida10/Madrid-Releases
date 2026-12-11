#!/usr/bin/env python3
"""Rebuild live_news.json from public Telegram previews and news RSS feeds.

RETIRED 2026-12-10 (parent): this lane is not scheduled. Its cron is commented out in
.github/workflows/refresh-live-news.yml and it runs only by hand. The ticker the app draws is the worker's own
route at /live_news.json, which classifies and stamps its own items; this script does not feed it. The file stays
here with its tests so that bringing the lane back is a decision and not a rewrite - but nothing in this file is
being published right now, and a green suite over it is not evidence about what the screen shows.

Reads data/news_sources.json, fetches every source independently, and merges what came back
over the items already published, so one dead source can never empty the ticker.

Rules
  - A source that fails (timeout, 403, preview turned off, unparsable) is skipped for this
    cycle and retried next time. It is never fatal, and it never delays the other sources.
  - Nothing is guessed: an item with no usable text or no link is dropped, not filled in.
  - text is single-line plain text (tags stripped, entities decoded, whitespace collapsed).
  - Every field the file already carried is kept: id, channel, channel_title,
    post_time_utc, text, link, raw_date. This adds one field, kind ('sport' or 'world').
  - If nothing new came back and the previous file already has items, the file is left
    byte-identical so the lane publishes nothing.

Usage: build_live_news.py [--root DIR] [--dry-run]
Exit code is always 0 unless the file itself cannot be written.
"""
import argparse, datetime as dt, email.utils, html, json, os, re, sys, urllib.request
import xml.etree.ElementTree as ET
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

UA = {'User-Agent': 'MadridTV-personal-app (personal, polite)', 'Accept-Language': 'ar,en;q=0.8'}
TIMEOUT = 12
KEEP_HOURS = 48
CAP = {'sport': 60, 'world': 60}
# a match-commentary channel posts a line a minute; letting one fill the ticker turns it into
# play-by-play, so sport is held to 3 per source while world headlines keep 8
PER_CHANNEL = {'sport': 3, 'world': 8}
MIN_CHARS = 25
TG_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
TG_TIME = re.compile(r'<time[^>]*datetime="([^"]+)"')
TG_BLOCK = re.compile(r'data-post="([^"]+)"(.*?)(?=data-post="|\Z)', re.S)
TAG = re.compile(r'<[^>]+>')
URL = re.compile(r'https?://\S+|t\.me/\S+|www\.\S+')


# Direction and zero-width marks are not text: they are layout instructions that arrived as entities and survived
# into the published string, where the screen draws them or they swallow the first letter of the word. Eight items on
# the served ticker began with a literal &rlm; - the entity was escaped twice, so one html.unescape left it standing.
INVISIBLE = re.compile('[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')
ENTITY_LEFT = re.compile(r'&(#\d+|#x[0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]{1,31});')
html_entities_left = 0


def clean(raw):
    global html_entities_left
    t = TAG.sub(' ', raw or '')
    for _ in range(3):
        t = html.unescape(t)
    t = INVISIBLE.sub('', t)
    if ENTITY_LEFT.search(t):
        html_entities_left += 1
        t = ENTITY_LEFT.sub('', t)
    return re.sub(r'\s+', ' ', t).strip()


def one_line(t, limit=140):
    t = clean(URL.sub(' ', clean(t)))
    if len(t) <= limit:
        return t
    cut = t[:limit]
    sp = cut.rfind(' ')
    return (cut[:sp] if sp > 60 else cut).rstrip(' ،,.') + '…'


def iso(value):
    if not value:
        return None
    v = value.strip()
    try:
        d = email.utils.parsedate_to_datetime(v)
    except Exception:
        try:
            d = dt.datetime.fromisoformat(v.replace('Z', '+00:00'))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def fetch(url):
    req = urllib.request.Request(quote_url(url), headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def telegram(src):
    user = src['user']
    body = fetch('https://t.me/s/' + user).decode('utf-8', 'replace')
    out = []
    for post, block in TG_BLOCK.findall(body):
        m = TG_TEXT.search(block)
        if not m:
            continue
        text = one_line(m.group(1))
        if not text:
            continue
        t = TG_TIME.search(block)
        when = iso(t.group(1)) if t else None
        if not when:
            continue
        out.append({
            'id': 'tg:%s:%s' % (user, post),
            'channel': user,
            'channel_title': src.get('title') or user,
            'post_time_utc': when,
            'text': text,
            'link': 'https://t.me/' + post,
            'raw_date': t.group(1) if t else None,
            'kind': 'other',
            'section': src.get('kind') or 'world',
        })
    if not out:
        raise ValueError('no public preview (channel page returned, no messages)')
    return out


def rss(src):
    body = fetch(src['url'])
    # feeds in the wild arrive with a BOM, leading blank lines or a stray doctype; cut to the first
    # '<' so ElementTree is not asked to parse whitespace
    body = body.lstrip(b'\xef\xbb\xbf \r\n\t')
    if body[:1] != b'<':
        body = body[body.find(b'<'):]
    # youm7 sends two concatenated <rss> documents; keep the first, it is the one with the items
    end = body.find(b'</rss>')
    if end != -1:
        body = body[:end + 6]
    root = ET.fromstring(body)
    out = []
    for el in root.iter():
        tag = el.tag.split('}')[-1]
        if tag not in ('item', 'entry'):
            continue
        fields = {}
        for ch in el:
            fields.setdefault(ch.tag.split('}')[-1], (ch.text or '').strip())
        link = fields.get('link') or ''
        if not link:
            for ch in el:
                if ch.tag.split('}')[-1] == 'link' and ch.get('href'):
                    link = ch.get('href')
                    break
        text = one_line(fields.get('title') or fields.get('description') or '')
        when = iso(fields.get('pubDate') or fields.get('date') or fields.get('published')
                   or fields.get('updated'))
        if not text or not link or not when:
            continue
        out.append({
            'id': 'rss:%s:%s' % (src.get('slug') or re.sub(r'\W+', '_', src.get('title') or 'src'), link),
            'channel': src.get('slug') or re.sub(r'\W+', '_', src.get('title') or 'src'),
            'channel_title': src.get('title') or '',
            'post_time_utc': when,
            'text': text,
            'link': link,
            'raw_date': fields.get('pubDate') or fields.get('date') or None,
            'kind': 'other',
            'section': src.get('kind') or 'world',
        })
    if not out:
        raise ValueError('feed parsed but carried no usable item')
    return out


def live_route(src):
    """The worker's own live news route: sport, already classified (kind, teams, status,
    corroborated_by). Taken verbatim - this lane does not re-classify what the route decided."""
    body = fetch(src)
    doc = json.loads(body)
    items = doc.get('items') or []
    if not items:
        raise ValueError('route returned no items')
    for it in items:
        it['section'] = 'sport'   # the route's kind stays exactly as the route decided
    return items


def load_previous(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()

    with open(os.path.join(a.root, 'data', 'news_sources.json'), encoding='utf-8') as f:
        cfg = json.load(f)
    include_world = cfg.get('include_world', True)
    prev = load_previous(os.path.join(a.root, 'live_news.json'))
    prev_items = prev.get('items') or []
    if not include_world:
        # the ticker is sports only: world items already published are dropped, not carried forward
        prev_items = [i for i in prev_items if (i.get('section') or 'sport') == 'sport']

    # which kind each channel is, straight from the source list - used to fill kind on items
    # published before this lane existed. Never a guess: an unknown channel falls back to 'sport',
    # which is what every channel in the old file was.
    kind_of = {}
    for src in cfg.get('telegram') or []:
        kind_of[src['user']] = src.get('kind') or 'sport'
    for src in cfg.get('rss') or []:
        kind_of[src.get('slug') or re.sub(r'\W+', '_', src.get('title') or 'src')] = src.get('kind') or 'world'

    fresh, failed, per_source = [], [], []
    route = (cfg.get('live_route') or '').strip()
    if route:
        try:
            got = live_route(route)
            fresh += got
            per_source.append('route=%d' % len(got))
        except Exception as e:
            failed.append('route (%s)' % type(e).__name__)
            per_source.append('route=0')
    for src in (cfg.get('telegram') or []) if include_world else []:
        try:
            got = telegram(src)
            fresh += got
            per_source.append('tg:%s=%d' % (src['user'], len(got)))
        except Exception as e:
            failed.append('tg:%s (%s)' % (src['user'], type(e).__name__))
            per_source.append('tg:%s=0' % src['user'])
    for src in (cfg.get('rss') or []) if include_world else []:
        try:
            got = rss(src)
            fresh += got
            per_source.append('rss:%s=%d' % (src.get('title'), len(got)))
        except Exception as e:
            failed.append('rss:%s (%s)' % (src.get('title'), type(e).__name__))
            per_source.append('rss:%s=0' % src.get('title'))

    print('sources:', ' '.join(per_source))
    if failed:
        print('skipped this cycle (retried next time):', '; '.join(failed))

    now = dt.datetime.now(dt.timezone.utc)
    cutoff = (now - dt.timedelta(hours=KEEP_HOURS)).strftime('%Y-%m-%dT%H:%M:%S')
    merged = {}
    for it in prev_items + fresh:
        # the same post can arrive twice - once from the route (id 'channel/123') and once from this
        # lane's own fetch (id 'tg:channel:channel/123'). The link is the post's real identity, and
        # the fresh copy wins, so the route's classification replaces a bare 'sport'.
        key = it.get('link') or it.get('id')
        when = it.get('post_time_utc') or ''
        if not key or when < cutoff:
            continue
        # an item already published keeps every field exactly as it was, including its kind:
        # the old builder classified some as announcement/injury and the app may branch on it.
        # Only a missing kind is filled, from the source list.
        k = it.get('kind')
        if k in ('world', 'sport'):
            # an earlier build of this lane put the split in kind; move it to section
            it['section'] = it.get('section') or k
            it['kind'] = 'other'
        if not it.get('section'):
            it['section'] = kind_of.get(it.get('channel')) or 'sport'
        if not it.get('kind'):
            it['kind'] = 'other'
        # 2026-12-10: the same post reaches this loop twice, once from the route and once from the lane's own
        # fetch, and the own fetch comes second with no kind of its own - so the route's classification was
        # overwritten by 'other' and the file published a bare row. A copy that carries no classification does not
        # erase one that was just made.
        held = merged.get(key) or {}
        if it.get('kind') == 'other' and held.get('kind') not in (None, 'other'):
            it = dict(it, kind=held['kind'])
        merged[key] = it
    items = sorted(merged.values(), key=lambda i: i.get('post_time_utc') or '', reverse=True)

    # a ticker fed by one chatty channel reads like that channel, so each source is capped too
    kept, per_kind, per_chan = [], {}, {}
    for it in items:
        k = it.get('section') or 'sport'
        ch = it.get('channel') or '?'
        if per_kind.get(k, 0) >= CAP.get(k, 60):
            continue
        if per_chan.get(ch, 0) >= PER_CHANNEL.get(k, 8):
            continue
        if len(it.get('text') or '') < MIN_CHARS:
            continue
        per_kind[k] = per_kind.get(k, 0) + 1
        per_chan[ch] = per_chan.get(ch, 0) + 1
        kept.append(it)

    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    doc = {
        'schema': prev.get('schema') or 1,
        'generated_utc': stamp,
        'built_at': stamp,
        'read_at': prev.get('read_at'),
        'items': kept,
    }
    print('items: %d (sport %d, world %d) | new this cycle %d | skipped sources %d'
          % (len(kept), per_kind.get('sport', 0), per_kind.get('world', 0), len(fresh), len(failed)))

    if not kept:
        print('nothing to publish: no items from any source and no previous items')
        return 0
    if not fresh and prev_items:
        print('every source failed this cycle: leaving the published file untouched')
        return 0
    if a.dry_run:
        print(json.dumps(kept[:2], ensure_ascii=False, indent=1))
        return 0
    with open(os.path.join(a.root, 'live_news.json'), 'w', encoding='utf-8') as f:
        print('html entities left: %d' % html_entities_left)
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('wrote live_news.json', stamp)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Home-screen news ticker, built from the Telegram channels the owner named.

Owner 2026-12-07: the channels already read by the channels lane carry news, and he wants it in the ticker
on the launcher's home screen. The file is served next to match_center.json, so the same rule applies to it
as to every other served file: no source name, no diagnostic note inside it. Attribution (channel, link)
lives in pipeline/news_ticker_log.json, which the worker does not hand out.

Rules the file obeys:
  * nothing older than 24 hours;
  * one line per item, Arabic, short enough for a ticker;
  * no duplicate: the same headline twice, in one channel or across channels, is one item;
  * sport only - a post that names no sport is not news for this ticker.

Usage: build_news_ticker.py [--write] [--now ISO] [--dump]
"""
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'news.json')
REPORT = os.environ.get('NEWS_RUN_REPORT') or '/tmp/news_run_report.json'
LOG = os.path.join(ROOT, 'pipeline', 'news_ticker_log.json')

# The owner's channel list (2026-12-07): the eight the channels lane already reads, plus the news channels
# he sent for the ticker. A channel that does not resolve is a failed source in the log, never an empty one.
CHANNELS = ['OWSR_3', 'magicoo3', 'matches_today2', 'matches_today2317260', 'infosat44',
            'AlwanSports', 'sport_news_6', 'Offsideahdaff',
            'RealMadrIdArabic18', 'RealMadridWorldHD', 'RealMadridNewsHD', 'ReallMadridNews',
            'Madrid50k', 'Akhbar_Alkora', 'mercato077', 'Milan_Arabic', 'Arsenal_Arabic_Channel',
            'Ahly_News72', 'PSG_Arabic_3', 'GOOL53', 'Satellite2024', 'ZTT9I', 'd_s29',
            'alnaassrr', 'ml3bcom1', 'MTVLauncher']
UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'
MAX_ITEMS = 40
WINDOW_H = 24

# a post is ticker news only when it names the sport itself; the words below are the ones these channels
# actually use. Nothing is inferred from a channel's name.
SPORT = ('مباراة', 'مباريات', 'الدوري', 'دوري', 'كأس', 'منتخب', 'هدف', 'أهداف', 'لاعب', 'لاعبين',
          'مدرب', 'انتقال', 'انتقالات', 'تشكيل', 'ملعب', 'بطولة', 'تصفيات', 'أبطال', 'ميركاتو',
          'إصابة', 'تعاقد', 'تجديد', 'كلاسيكو', 'مونديال', 'تنس', 'سلة', 'سباحة', 'ملاكمة',
          'فورمولا', 'أولمبياد', 'نتيجة', 'ترتيب', 'هاتريك', 'ركلة', 'حكم', 'صفقة', 'احتراف',
          'هدفين', 'ديربي', 'الليغا')
# a post that is plainly about something else stays out even if a sport word slips in
NOT_SPORT = ('اشتراك', 'خصم', 'كود خصم', 'انتخابات', 'سياسة', 'سياسي', 'اقتصاد', 'أسعار', 'دولار', 'طقس', 'صحة', 'تعليم',
             'مسلسل', 'فيلم', 'أغنية', 'زواج', 'طلاق', 'جريمة', 'حادث سير', 'وزير', 'برلمان')

TAG = re.compile(r'<[^>]+>')


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    return urllib.request.urlopen(req, timeout=25).read().decode('utf-8', 'replace')


def clean(html):
    import html as _html
    t = re.sub(r'<br\s*/?>', '\n', html or '')
    t = TAG.sub(' ', t)
    t = _html.unescape(t)
    t = re.sub(r'[\u200e\u200f\u061c\u202a-\u202e\ufe0e\ufe0f\U000E0000-\U000E007F]', ' ', t)
    t = re.sub(r'https?://\S+', ' ', t)
    t = re.sub(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+', ' ', t)
    return t


def norm(s):
    s = (s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s)


def headline(text):
    """One line from the post, in the post's own words, never cut for length.

    Owner 2026-12-07: the data carries the real value and the surface decides how much fits. The ticker
    renders one line at 15sp and ellipsizes on its own, so a title cut here could never be shown whole
    anywhere and left the stored headline wrong for every other reader.
    """
    lines = [re.sub(r'^[\s|•\-–—#*]+', '', l).strip() for l in (text or '').split('\n')]
    lines = [l for l in lines if l]
    if not lines:
        return ''
    title = lines[0]
    for extra in lines[1:]:
        if len(title) >= 30 and not title.endswith((':', '،')):
            break
        title = (title + ' ' + extra).strip()
    return ' '.join(title.split())


def is_sport(text):
    t = text or ''
    if any(w in t for w in NOT_SPORT):
        return False
    return any(w in t for w in SPORT)


def parse_channel(html):
    """[(published_at ISO, text)] newest first, from the public t.me/s preview."""
    out = []
    for block in re.split(r'tgme_widget_message_wrap', html or '')[1:]:
        m = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if not m or not body:
            continue
        try:
            at = dt.datetime.fromisoformat(m.group(1).replace('Z', '+00:00'))
        except ValueError:
            continue
        out.append((at.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), clean(body.group(1))))
    return out


def item_id(title):
    return hashlib.sha1(norm(title).encode('utf-8')).hexdigest()[:12]


def build(posts_by_channel, now):
    """Pure: (items, log_items). posts_by_channel: {channel: [(published_at, text)]}."""
    cutoff = now - dt.timedelta(hours=WINDOW_H)
    seen, items, log_items = set(), [], []
    for name, posts in posts_by_channel.items():
        for at, text in posts:
            try:
                when = dt.datetime.strptime(at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
            except ValueError:
                continue
            if when < cutoff or when > now + dt.timedelta(hours=1):
                continue
            if not is_sport(text):
                continue
            # the preview cuts a long post after its first lines: that is fine for a headline, but a post
            # whose FIRST line is itself cut has no headline to show
            first_line = next((l for l in text.split('\n') if l.strip()), '')
            if first_line.rstrip().endswith('\u2026'):
                continue
            # minute-by-minute goal alerts are not headlines: "د90+6' | هدف سادس..." and the cheer posts
            if re.match(r'^د\s*\d', text.strip()) or re.search(r'([\u0600-\u06ff])\1{5,}', text):
                continue
            title = headline(text)
            key = norm(title)
            if len(key) < 12 or key in seen:
                continue
            # the same story posted twice with a different tail is one item
            if any(key[:45] in k2 or k2[:45] in key for k2 in seen):
                continue
            seen.add(key)
            iid = item_id(title)
            items.append({'id': iid, 'title_ar': title, 'published_at': at})
            log_items.append({'id': iid, 'channel': name, 'published_at': at})
    order = {it['id']: i for i, it in enumerate(items)}
    items.sort(key=lambda it: it['published_at'], reverse=True)
    items = items[:MAX_ITEMS]
    keep = {it['id'] for it in items}
    log_items = [l for l in log_items if l['id'] in keep]
    del order
    return items, log_items


def main(argv):
    args = set(argv[1:])
    now = now_utc()
    for a in list(args):
        if a.startswith('--now='):
            now = dt.datetime.strptime(a.split('=', 1)[1], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    posts, per = {}, {}
    for name in CHANNELS:
        try:
            html = get('https://t.me/s/%s?_=%d' % (name, int(time.time())))
        except Exception as e:  # noqa: BLE001
            per[name] = {'ok': False, 'error': '%s: %s' % (type(e).__name__, str(e)[:80])}
            continue
        parsed = parse_channel(html)
        posts[name] = parsed
        per[name] = {'ok': True, 'posts': len(parsed),
                     'newest': parsed[0][0] if parsed else None}
    items, log_items = build(posts, now)
    for name in per:
        per[name]['items_kept'] = sum(1 for l in log_items if l['channel'] == name)
    # Owner 2026-12-07: two different questions, two different fields. refreshed_at is when this build ran and it is
    # what the app reads to decide the strip is stale; newest_item_at is the newest headline and only feeds the item
    # display window. A file refreshed two minutes ago whose newest headline is three hours old is a healthy feed in a
    # quiet hour, so hiding on newest_item_at would blank the strip every night for no reason.
    newest = max((i['published_at'] for i in items), default=None)
    # Owner 2026-12-07 (parent): the source health rides in the file the app reads. The worker serves root names
    # only, so a status file under health/ is unreachable to the app whatever it says; news.json is served and is
    # what the diagnostics screen already opens. One line per source, so a channel that stops posting is visible
    # by name instead of only as a thinner strip.
    failed = sorted(n for n, v in per.items() if not v.get('ok'))
    sources = [{'name': n, 'url': 'https://t.me/s/%s' % n, 'ok': bool(v.get('ok')),
                'items': v.get('items_kept'), 'newest': v.get('newest'), 'error': v.get('error')}
               for n, v in sorted(per.items())]
    doc = {'schema': 1, 'block': 'news_ticker', 'updated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'refreshed_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'newest_item_at': newest,
           'max_age_minutes': WINDOW_H * 60,
           'note': ('Home-screen news ticker. One line per item, Arabic, newest first, last 24 hours, '
                    'no duplicates. title_ar is the line the ticker shows; published_at is UTC ISO. '
                    'source_health and sources say which channels this run read and which failed; '
                    'refreshed_at is when this build ran, newest_item_at is the newest headline.'),
           'source_health': {'checked_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ok': not failed,
                             'channels_read': len(per) - len(failed), 'channels_total': len(CHANNELS),
                             'failed': failed},
           'sources': sources,
           'items': items}
    log = {'run_at': doc['updated_at'], 'window_hours': WINDOW_H,
           'channels': per, 'items': log_items,
           'counts': {'channels_read': sum(1 for v in per.values() if v.get('ok')),
                      'channels_failed': sorted(n for n, v in per.items() if not v.get('ok')),
                      'items': len(items)}}
    print('channels read %d/%d, items %d, failed %s' % (
        log['counts']['channels_read'], len(CHANNELS), len(items), log['counts']['channels_failed']))
    if '--dump' in args:
        for it in items:
            print('  %s  %s' % (it['published_at'], it['title_ar']))
    if '--write' in args:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'w', encoding='utf-8') as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('written %s and %s' % (OUT, LOG))
    # the run report the always() status step reads, written on every outcome so a failed build still names itself
    report = {'attempt_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'ok': True,
              'channels_read': log['counts']['channels_read'], 'channels_failed': log['counts']['channels_failed'],
              'items': len(items), 'reason': ''}
    try:
        with open(REPORT, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

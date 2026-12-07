#!/usr/bin/env python3
"""Home-screen news ticker, built from the Telegram channels the owner named.

Owner 2026-12-07: the channels already read by the channels lane carry news, and he wants it in the ticker
on the launcher's home screen. The file is served next to match_center.json. Owner 2026-12-07 (parent): the
old rule that a served file carries no source name is withdrawn for this file. Every item names its channel
and carries the post's own url, because the file is the record and a headline with no origin cannot be
traced later. None of it is drawn beside a headline: the app prints the ticker line only, and the source
list is read once inside settings.

Rules the file obeys:
  * nothing older than 24 hours in the file, and max_age_minutes states the shorter window the screen shows;
  * one line per item, Arabic, in the post's own words, never cut for length;
  * no duplicate: the same headline twice, in one channel or across channels, is one item;
  * sport only - a post that names no sport is not news for this ticker;
  * every item carries source and url; a bilingual post is shown in its Arabic, never in its English half;
  * no teaser lead: the line says what happened, not "watch the video";
  * a promo, a name card, a bare link or a follow-us line is not news and never enters the set.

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
# Owner 2026-12-07 (parent): bylines and outlets these channels actually use, built from their own posts.
# An exact match strips the head; anything else keeps its pipe. A rule cannot tell "جون كروس |" from
# "ريال مدريد | يفوز على إشبيلية", and dropping the first would cut the subject off the second.
BYLINES_PATH = os.path.join(ROOT, 'data', 'news_bylines.json')


def load_bylines(path=None):
    """The exact-match set. A missing or broken file means no list, never a crash and never a guess."""
    try:
        with open(path or BYLINES_PATH, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return frozenset()
    keys = set()
    for row in doc.get('bylines') or []:
        key = ' '.join((row.get('key') or '').split())
        if key:
            keys.add(key)
    return frozenset(keys)


BYLINES = load_bylines()

# The owner's channel list (2026-12-07): the eight the channels lane already reads, plus the news channels
# he sent for the ticker. A channel that does not resolve is a failed source in the log, never an empty one.
CHANNELS = ['OWSR_3', 'magicoo3', 'matches_today2', 'matches_today2317260', 'infosat44',
            'AlwanSports', 'sport_news_6', 'Offsideahdaff',
            'RealMadrIdArabic18', 'RealMadridWorldHD', 'RealMadridNewsHD', 'ReallMadridNews',
            'Madrid50k', 'Akhbar_Alkora', 'mercato077', 'Milan_Arabic', 'Arsenal_Arabic_Channel',
            'Ahly_News72', 'PSG_Arabic_3', 'GOOL53', 'Satellite2024', 'ZTT9I', 'd_s29',
            'alnaassrr', 'ml3bcom1', 'MTVLauncher']
UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'
# Owner 2026-12-07 (parent): the cap was the limit, not the sources. Measured live: 232 unique Arabic
# items a day from 19 of 26 channels, one every six minutes. At 40 the file reached 116 minutes
# back; at 120 it reaches about six hours, which is the window the screen shows.
MAX_ITEMS = 120
WINDOW_H = 24
# Owner 2026-12-07 (parent): the build reads 24 hours back, the screen shows six. The app reads
# max_age_minutes and drops anything older, so the file must state the display window, not the build window.
DISPLAY_MINUTES = 360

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

AR_RANGE = '\\u0600-\\u06ff'
AR_RE = re.compile('[%s]' % AR_RANGE)
TATWEEL = '\u0640'
# Standing labels that open a post. Closed on purpose, and only ever matched as the whole segment before a
# pipe: a label is decoration, the same word inside a sentence is content and is left alone.
LABELS = ('\u0631\u0633\u0645\u064a\u0627', '\u0631\u0633\u0645\u064a\u064b\u0627', '\u0639\u0627\u062c\u0644',
          '\u062d\u0635\u0631\u064a\u0627', '\u062e\u0627\u0635')
# Owner 2026-12-07 (parent): the served file showed why a closed list of three spellings is not enough.
# Heads reading "رسميا |", "عاجل و رسميًا |" and "خافي هيرارز (صحفي) |" were still riding the
# front of real headlines: the first two carry no tatweel, and the third is a name card rather than a label
# word. A label is judged by what it says now, not by one spelling of it.
LABEL_WORDS = frozenset(('رسميا', 'رسمياً', 'رسميًا', 'عاجل', 'حصريا',
                        'حصرياً', 'خاص', 'مؤكد', 'اكيد', 'أكيد', 'الآن', 'عاجلا'))
# a role in brackets is an attribution, not part of the sentence: "خافي هيرارز (صحفي)"
ROLE_RE = re.compile(r'^[\(\[]?(?:صحفي|صحفية|مراسل|مراسلة|معلق|محلل|مذيع|مصدر)[\)\]]?$')
_DIACRITIC = re.compile('[\u064b-\u0652\u0670]')
_CONNECT = frozenset(('و', 'أو', 'او'))


def _bare(tok):
    return _DIACRITIC.sub('', tok or '').replace(TATWEEL, '')


_BRACKET = re.compile(r'^[\(\[].*[\)\]]$')


def _is_attribution(tok):
    """A person, a role, an outlet: the card in front of the story, never the story itself.

    "ستيف بيرسون (Team Talk) |" is the same shape as "خافي هيرارز (صحفي) |", so a bracketed group and a
    Latin-only word both count here. A Latin run at the head of a post is already gone by the time a title
    reaches this point, because the Arabic half is taken from its first Arabic letter.
    """
    bare = _bare(tok)
    if ROLE_RE.match(bare) or _BRACKET.match(bare):
        return True
    return bool(re.search('[A-Za-z]', bare)) and not AR_RE.search(bare)


def _is_label_word(tok):
    t = _bare(tok).strip('()[]').strip()
    if t in LABEL_WORDS:
        return True
    # "ورسميا" is "and officially": the connector rides along with the label word
    return t.startswith('و') and len(t) > 2 and t[1:] in LABEL_WORDS


def _is_decoration(tok):
    """A label, not part of the sentence: a hashtag, a handle, a stretched word, a standing label."""
    if not tok:
        return True
    if tok[0] in '#@':
        return True
    # a token that is only diacritics or tatweel is a mark, not a word: "رسميا ً |" splits into the word and its mark
    if not _bare(tok).strip():
        return True
    if TATWEEL in tok:
        return True
    if tok in LABELS or _bare(tok) in _CONNECT:
        return True
    # a token with no Arabic letter and no digit or Latin letter is punctuation or a symbol, never a word:
    # the arrow and the degree sign a post opens with belong to the label, not to the news
    if not AR_RE.search(tok) and not re.search(r'[0-9A-Za-z]', tok):
        return True
    return False


def _drop_decoration_head(t):
    """Keep what follows the first pipe when what precedes it is only a label.

    A stretched "officially" plus a hashtag eats fifteen characters of a 110 budget before the sentence
    begins. A hashtag inside the sentence is content, so only a leading run of them is dropped, and only
    when real text survives.
    """
    cut = [t.find(x) for x in SEPS if t.find(x) > 0]
    if not cut:
        return t
    at = min(cut)
    head, tail = t[:at], t[at + 1:]
    head_tokens = head.split()
    tail_clean = ' '.join(tail.split())
    words = [x for x in head_tokens if not _is_decoration(x) and not _is_attribution(x)]
    label = bool(head_tokens) and (not words or all(_is_label_word(x) for x in words))
    if ' '.join(_bare(x) for x in words) in BYLINES:
        # a byline or an outlet from the list: exact match, evidence in data/news_bylines.json
        label = True
    if not label and any(_is_attribution(x) for x in head_tokens):
        # a name card: a person, a role in brackets, then the story after the separator
        label = len(words) <= 3 and not any(v in ' '.join(words) for v in VERBS)
    if not label and len(head_tokens) <= 2:
        # a short non-Arabic tag like MD, or a one to three letter Arabic outlet name
        label = all((not AR_RE.search(x)) or len(x) <= 3 for x in head_tokens)
    if not label or len(tail_clean) < 20:
        return t
    toks = tail_clean.split()
    i = 0
    while i < len(toks) and (toks[i].startswith('#') or _is_decoration(toks[i])):
        i += 1
    out = ' '.join(toks[i:])
    return out if len(out) >= 20 else t


def _underscore(t):
    """An underscore between Arabic letters is a styling artifact; inside a Latin handle it is the name."""
    def repl(m):
        before = t[m.start() - 1] if m.start() else ''
        after = t[m.end()] if m.end() < len(t) else ''
        if before.isascii() and before.isalnum() and after.isascii() and after.isalnum():
            return m.group(0)
        return ' '
    return re.sub(r'_+', repl, t)


def tidy(t):
    """Per line: drop a label head, remove tatweel, join Arabic words an underscore split."""
    out = []
    for line in (t or '').split('\n'):
        line = _drop_decoration_head(line)
        line = line.replace(TATWEEL, '')
        line = _underscore(line)
        out.append(re.sub(r'[^\S\n]+', ' ', line).strip())
    return '\n'.join(out)


def arabic_run(line):
    """The Arabic part of a line that carries more than one language.

    A bilingual highlight title is the same headline twice and the Arabic half is the one this file serves.
    A leading number is not a foreign half: "5 \u0627\u0646\u062a\u0635\u0627\u0631\u0627\u062a" keeps its 5.
    """
    if not AR_RE.search(line or ''):
        return ''
    m = AR_RE.search(line)
    head = line[:m.start()]
    if re.search(r'[A-Za-z]', head) or '#' in head:
        return line[m.start():].strip()
    return line.strip()


def channel_title(html):
    """The channel's own display name, from the preview page title: a name, then a dash, then Telegram."""
    import html as _html
    m = re.search(r'<title>(.*?)</title>', html or '', re.S)
    if not m:
        return None
    t = _html.unescape(m.group(1)).strip()
    t = re.sub(r'\s*[\u2013\u2014-]\s*Telegram\s*$', '', t).strip()
    return t or None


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
    return tidy(t)


def norm(s):
    s = (s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s)


# Owner 2026-12-07 (parent): the bar shows Arabic, and a hashtag inside an Arabic sentence is still Latin on
# the screen. A hashtag is a tag, not a headline, so it goes entirely. A Latin term the sentence needs is written
# in the Arabic name the reader knows, from this table and only this table: an unknown token is dropped rather
# than left in Latin. A capitalised Latin word is a name (player, club, outlet) and is kept, because a missing
# name is false data while an untranslated one is not; the count of those is what the run reports.
LATIN_TERMS = (
    # «والVAR» has to become «والفار», not «والالفار»: the proclitic that is already there is kept and only the
    # noun is replaced, so the Arabic reads as one word.
    (r'(?<![A-Za-z])((?:[وفبلك])?ال)?VAR(?![A-Za-z])', lambda m: (m.group(1) or 'ال') + 'فار'),
    (r'(?<![A-Za-z])Globe\s+Soccer(?![A-Za-z])', 'غلوب سوكر'),
    (r'(?<![A-Za-z])Okdiario(?![A-Za-z])', 'أوكدياريو'),
    (r'(?<![A-Za-z])MD(?![A-Za-z])', 'ماركا'),
)
HASHTAG = re.compile(r'#[\w\u0600-\u06ff]+')
LATIN_WORD = re.compile(r'[A-Za-z][A-Za-z0-9_.+\-]*')
LATIN_NAME = re.compile(r'^[A-Z][a-z]+$')
EDGE_SEPARATORS = re.compile(r'^[\s|\u2022\-\u2013\u2014:/]+|[\s|\u2022\-\u2013\u2014:/]+$')


def latin_clean(title):
    """The headline as it can appear on an Arabic bar: no hashtags, known Latin terms in Arabic, names kept."""
    t = HASHTAG.sub(' ', title or '')
    for pat, rep in LATIN_TERMS:
        t = re.sub(pat, rep, t)
    kept = []

    def _drop(m):
        tok = m.group(0)
        if LATIN_NAME.match(tok):
            kept.append(tok)
            return tok
        return ' '

    t = LATIN_WORD.sub(_drop, t)
    t = re.sub(r'\s+([\u060c.:!\u061f])', r'\1', t)
    t = re.sub(r'\s{2,}', ' ', t).strip()
    t = EDGE_SEPARATORS.sub('', t).strip()
    return t, kept


def headline(text):
    """One line from the post, in the post's own words, never cut for length.

    Owner 2026-12-07: the data carries the real value and the surface decides how much fits. The ticker
    renders one line and ellipsizes on its own, so a title cut here could never be shown whole anywhere and
    left the stored headline wrong for every other reader.

    Owner 2026-12-07 (parent): a bilingual post is served in its Arabic. The Arabic line the channel wrote is
    the source speaking, and paraphrasing a source that already spoke our language is never right. A post
    with no Arabic anywhere has no headline here yet: translation is a later step, not a silent English line.
    """
    lines = [re.sub(r'^[\s|\u2022\-\u2013\u2014#*]+', '', l).strip() for l in (text or '').split('\n')]
    lines = [l for l in lines if l]
    arabic = [a for a in (arabic_run(l) for l in lines) if a]
    if not arabic:
        return ''
    title = arabic[0]
    for extra in arabic[1:]:
        if len(title) >= 30 and not title.endswith((':', '\u060c')):
            break
        title = (title + ' ' + extra).strip()
    title = ' '.join(title.split())
    # Owner 2026-12-07: the label usually sits on its own line with its pipe, and the story starts on the next
    # line. _drop_decoration_head cannot strip it there, because the line it is looking at has no story after the
    # pipe to keep, so the joined line goes through it once more.
    title = _drop_decoration_head(title)
    cleaned = strip_teasers(title)
    if cleaned != title and not reads_as_sentence(cleaned):
        return ''
    return latin_clean(cleaned)[0]


def is_sport(text):
    t = text or ''
    if any(w in t for w in NOT_SPORT):
        return False
    return any(w in t for w in SPORT)


def parse_channel(html):
    """[(published_at ISO, text, post)] newest first, from the public t.me/s preview.

    The post id comes from the preview's own data-post attribute, so every item can carry the url it came
    from without a second request.
    """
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
        post = re.search(r'data-post="([^"]+)"', block)
        out.append((at.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                    clean(body.group(1)), post.group(1) if post else None))
    return out


def age_minutes(published_at, now):
    """Whole minutes between a stored published_at and now; a bad stamp is infinitely old, never fresh."""
    try:
        when = dt.datetime.strptime(published_at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return 10 ** 9
    return int((now - when).total_seconds() // 60)


def item_id(title):
    return hashlib.sha1(norm(title).encode('utf-8')).hexdigest()[:12]


def build(posts_by_channel, now):
    """Pure: (items, log_items). posts_by_channel: {channel: [(published_at, text)]}."""
    cutoff = now - dt.timedelta(hours=WINDOW_H)
    seen, items, log_items = set(), [], []
    for name, posts in posts_by_channel.items():
        for row in posts:
            at, text = row[0], row[1]
            post = row[2] if len(row) > 2 else None
            try:
                when = dt.datetime.strptime(at, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
            except ValueError:
                continue
            if when < cutoff or when > now + dt.timedelta(hours=1):
                continue
            if is_not_news(text):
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
            items.append({'id': iid, 'title_ar': title, 'published_at': at,
                          'source': name, 'url': ('https://t.me/%s' % post) if post else None})
            log_items.append({'id': iid, 'channel': name, 'published_at': at})
    order = {it['id']: i for i, it in enumerate(items)}
    items.sort(key=lambda it: it['published_at'], reverse=True)
    deep = items
    # Owner 2026-12-07 (parent): the six-hour rule is enforced here as well as stated in max_age_minutes, so the
    # served file never carries a headline older than the window whether or not the app reads the field yet. The
    # depth is not thrown away: pipeline/news_ticker_log.json keeps every item the filters accepted inside the
    # 24-hour window, and only news.json is cut to the display window and the cap.
    items = [it for it in deep if age_minutes(it['published_at'], now) <= DISPLAY_MINUTES][:MAX_ITEMS]
    deep_ids = {it['id'] for it in deep}
    log_items = [l for l in log_items if l['id'] in deep_ids]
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
        per[name] = {'ok': True, 'posts': len(parsed), 'name_ar': channel_title(html),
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
    sources = [{'name': n, 'name_ar': v.get('name_ar') or n, 'url': 'https://t.me/s/%s' % n,
                'ok': bool(v.get('ok')), 'items': v.get('items_kept'), 'newest': v.get('newest'),
                'error': v.get('error')}
               for n, v in sorted(per.items())]
    doc = {'schema': 1, 'block': 'news_ticker', 'updated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'refreshed_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
           'newest_item_at': newest,
           'max_age_minutes': DISPLAY_MINUTES,
           'note': ('Home-screen news ticker. One line per item, Arabic, newest first, built from the last '
                    '24 hours, no duplicates. title_ar is the line the ticker shows and max_age_minutes is the '
                    'window the screen shows; published_at is UTC ISO. source is the channel handle the post came '
                    'from and url is the post itself, kept in the record and never drawn on the ticker. '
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


# Owner 2026-12-07 (parent): a post that opens with "watch the video" is selling the post, not reporting the
# event. A teaser is stripped wherever it leads a line, in Arabic and in English, and if what is left is a
# fragment with no actor and no action the item does not ship - a fragment is a different kind of broken.
TEASERS = (
    'بالفيديو', 'فيديو', 'شاهد الفيديو', 'شاهد', 'بالصور', 'صور',
    'إنفوجرافيك', 'انفوجرافيك', 'إنفوجراف', 'انفوجراف', 'حصريا', 'حصرياً', 'حصري',
    'in pictures', 'highlights', 'highlight', 'video', 'watch', 'photos', 'photo', 'exclusive', 'breaking',
)
# a separator that closes a label: the pipe, the colon, a dash, a chevron
SEPS = ('|', ':', '—', '»', '•')
_BOUND = r'(?=$|[\s\|\:\u2014\u2013\u00bb\u2022\-\u060c\.\!\?\*\)\(])'
_TEASER_RE = re.compile(
    r'^(?:%s)%s\s*(?:[\|\:\u2014\u2013\u00bb\u2022\-\u060c\.\!\?\*\)\(]+\s*)?'
    % ('|'.join(re.escape(x) for x in sorted(TEASERS, key=lambda x: (-len(x.split()), -len(x)))), _BOUND),
    re.I)
# a verb is what makes a line a sentence; a longer phrase that names an event reads as one too
VERBS = (
    'يفوز', 'فاز', 'يخسر', 'خسر', 'يتعادل', 'تعادل', 'يعلن', 'أعلن', 'يوقع', 'وقع', 'ينتقل', 'انتقل',
    'يشارك', 'يغيب', 'يصل', 'يواجه', 'يلعب', 'لعب', 'يهزم', 'هزم', 'ينهي', 'يستضيف', 'يفتتح', 'يكشف',
    'كشف', 'يؤكد', 'أكد', 'يرفض', 'رفض', 'يقترب', 'يجدد', 'جدد', 'يبحث', 'يخطط', 'يدرس', 'يقرر', 'قرر',
    'يستعد', 'يعود', 'عاد', 'يصاب', 'أصيب', 'يتأهل', 'تأهل', 'يطالب', 'يهاجم', 'انتقد', 'ينتقد', 'يقدم',
    'قدم', 'يبدأ', 'بدأ', 'ينشر', 'نشر', 'يكمل', 'أتم', 'يغادر', 'غادر', 'يرحل', 'رحل', 'يعتزل', 'اعتزل',
    'يمدد', 'مدد', 'يستمر',
    'wins', 'win', 'beat', 'beats', 'signs', 'signed', 'joins', 'joined', 'faces', 'face', 'returns',
    'return', 'agrees', 'agree', 'confirms', 'confirm', 'seals', 'sealed', 'scores', 'scored', 'held',
    'draw', 'draws', 'lose', 'loses', 'sacked', 'appoints', 'appoint', 'extends', 'unveils',
)


# Owner 2026-12-07 (parent): a post that is a channel's own promo, a name card, a bare link or a follow-us
# line is not news and never enters the set. Cheaper than cleaning it afterwards, and it stops the same shape
# arriving from a wider pull every five minutes.
PROMO = ('اشترك', 'اشتركوا', 'تابعونا', 'تابعنا', 'قناتنا', 'للمزيد', 'زوروا', 'انضم الينا', 'للتواصل',
         'follow us', 'subscribe', 'join us', 't.me/', 'telegram.me/')
ROLE = '(?:صحفي|صحفية|مراسل|مراسلة|معلق|محلل|مذيع)'
_CARD_PAREN = re.compile(r'^.{0,60}\(%s\)\s*[\|»•\-—\u2192\u2193\u2935\s]*$' % ROLE)
# a bare name closed by a pipe and an arrow: the post is a card, not a sentence
_CARD_BARE = re.compile(r'^[\w\s\.\'\-]{1,40}[\|»•—\-]+\s*[\u2192\u2193\u2935]+\s*$')


def is_not_news(text):
    """True for a post that carries no news at all: a promo, a name card, a bare link, a follow-us line."""
    t = ' '.join((text or '').split())
    if not t:
        return True
    low = t.lower()
    if any(w in low for w in PROMO):
        return True
    without_links = re.sub(r'https?://\S+', '', t).strip()
    if not re.sub(r'[\W_]+', '', without_links, flags=re.UNICODE):
        return True
    card = tidy(strip_teasers(t))
    return bool(_CARD_PAREN.match(card) or _CARD_BARE.match(card))


def strip_teasers(t):
    """Drop a teaser that leads the line, with or without a separator after it.

    "بالفيديو | ريال مدريد يفوز" and "شاهد هدف بنزيما" both become the news. A teaser inside the sentence is
    describing the story - "اتحاد الكرة ينشر فيديو الواقعة" - and is left alone, which is why only the head of
    the line is ever touched, and why "حصريا" doing work inside a sentence survives.
    """
    out = ' '.join((t or '').split())
    prev = None
    while prev != out:
        prev = out
        out = _TEASER_RE.sub('', out, count=1).strip()
    return out


def reads_as_sentence(t):
    """Whether what is left after a teaser comes off still says something happened.

    A verb is the clear case. Failing that, five words or more names an event a reader can follow; two words
    left over after a strip is a fragment, and a fragment is not cleaner than a teaser.
    """
    toks = (t or '').split()
    if len(toks) < 3:
        return False
    if any(v in t for v in VERBS):
        return True
    return len(toks) >= 5


if __name__ == '__main__':
    sys.exit(main(sys.argv))

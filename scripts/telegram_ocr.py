#!/usr/bin/env python3
"""Read the Telegram schedule channels: the pictures AND the post text. A separate job, its own cadence.

Owner 2026-12-06: the schedule channels post pictures, not text, so a text reader reports nothing on the
days the schedule is a picture. This job reads the picture and writes what it could read; the channel merge
picks up whatever it last produced.

Owner 2026-12-10 (parent): that sentence was half true and it cost seven channels. Measured on t.me/s at 13:58Z,
all seven answer 200 with 15-20 posts and post today - and «OWSR_3» posts its daily channel table as TEXT
(«جدول القنوات العربية و العالمية الناقلة لمباريات ... الخميس | 10-12-2026»), as does «connecttechnologyplus»
(«ريال مدريد vs ارسنال https://...bein1.m3u8»). This job only looked at `tgme_widget_message_photo_wrap`, so a
channel that publishes the table as text reported `photos=0` - "no picture in the preview" - and read as an empty
channel when it was a blind reader. The post text is read here now, under the same rule, and the two ways of
reading are counted apart (`text_read`, `image_read`) so the report can say where each row came from.

Rules (the owner's, unchanged for OCR):
  1. an OCR read enters the merge as one more source;
  2. a line counts only when it names the fixture AND the channel resolves to a name already in the alias
     table - never a fuzzy match;
  3. a picture that is unreadable or only partly read contributes NOTHING and says why in the health line;
  4. an OCR guess never becomes a row.

Usage: telegram_ocr.py [--write] [--per-channel N]
Writes pipeline/telegram_ocr.json (not served: the merge reads it, the worker does not hand it out).
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import match_identity  # noqa: E402  the one scope rule
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'telegram_ocr.json')
ALIAS = os.path.join(ROOT, 'channel_alias_ar.json')
MC = os.path.join(ROOT, 'match_channels.json')
TESSDATA = os.environ.get('TESSDATA_PREFIX') or '/tmp/tessdata'
UA = {'User-Agent': 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'}
CHANNELS_ALL = ['OWSR_3', 'matches_today2', 'magicoo3', 'infosat44',
                'AlwanSports', 'sport_news_6', 'Offsideahdaff']
# Owner 2026-12-10 (parent 15:08): a channel closed in the shared registry is not read here either. This lane
# kept its own list, so a channel the other two lanes had stopped fetching was still costing six picture reads
# and six OCR runs every cycle - and matches_today2 was one of them. One registry, three lanes.
try:  # noqa: SIM105 - optional: a tree without the status module still reads its channels
    import telegram_channels_status as _tcs
    _NOT_FETCHED = _tcs.NOT_FETCHED
except Exception:  # noqa: BLE001
    _NOT_FETCHED = {}
CHANNELS = [c for c in CHANNELS_ALL if c not in _NOT_FETCHED]
# Owner 2026-12-09 (parent): `matches_today2317260` left CHANNELS, and the removal is recorded here rather than
# dropped in silence. The news lane checked it: t.me/s/matches_today2317260 answers with the «Contact @…»
# placeholder and no subscribers - the account does not exist - so this lane fetched it every cycle and could
# never produce a reading. The two channels that look dead and are not: `Satellite2024` and `alnaassrr` are
# alive (about 12k and 28k subscribers) and only preview-locked (302), which is a different fact and not a
# reason to remove them. If either is ever added here, it is because a human decided to, not because a 302
# looked like an empty page.
CHANNELS_REMOVED = {
    'matches_today2317260': {
        'removed_at': '2026-12-09',
        'why': 'the account does not exist: t.me/s/ answers with the «Contact @…» placeholder and no '
               'subscribers, so every cycle read nothing',
        'checked_by': 'news lane, 2026-12-09',
    },
}
# Owner 2026-12-10 (parent): the channel words the sources print themselves. The alias table is keyed by
# channel_id and does not carry «الوان» at all, so a line saying «الهلال × حوريا 10:00pm الوان4» could never
# count - the rule needs a label and there was none. «الوان» is stored as the channel name it is on the card and
# stays `unmapped` for a platform: an invented platform is worse than an empty one. The other three are the
# spellings the owner unified on the same date, so a text that says «شاشا» or «stc tv» names the platform.
TEXT_LABELS = {'الوان': 'الوان', 'شاهد': 'شاهد', 'stc tv': 'STC', 'شاشا': 'Shasha'}
TRAINED = {'ara': 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/ara.traineddata',
           'eng': 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata'}


def norm(s):
    return ar.fold(s, form=None, keep=r'[^0-9a-z\u0600-\u06ff]+')


def get(url, binary=False):
    r = urllib.request.Request(quote_url(url), headers=UA)
    data = urllib.request.urlopen(r, timeout=30).read()
    return data if binary else data.decode('utf-8', 'replace')


def ensure_tessdata():
    os.makedirs(TESSDATA, exist_ok=True)
    for lang, url in TRAINED.items():
        path = os.path.join(TESSDATA, lang + '.traineddata')
        if not os.path.exists(path):
            with open(path, 'wb') as f:
                f.write(get(url, binary=True))


def label_list(alias_doc):
    """Every channel word a line may name: the alias table's app names, then the sources' own spellings."""
    labels = [a.get('app_name') for a in (alias_doc or {}).get('aliases') or [] if a.get('app_name')]
    out = sorted({norm(l): l for l in labels if norm(l)}.items(), key=lambda kv: -len(kv[0]))
    extra = [(norm(k), v) for k, v in TEXT_LABELS.items() if norm(k)]
    return [v for _, v in out] + [v for _, v in extra]


def lines_to_hits(lines, rows, labels):
    """[(match_key, channel)] for every line that names both teams of exactly one fixture and a known channel.

    The rule is the owner's and is unchanged by where the text came from: two names, one fixture, one label that
    is already written down. A guess never becomes a row.
    """
    hits = []
    normed = [(norm(l), l) for l in labels if norm(l)]
    for line in lines:
        tn = norm(line)
        if len(tn) < 8:
            continue
        hit = next((l for n, l in normed if n in tn), None)
        if not hit:
            continue
        cand = []
        for r in rows:
            a_, b_ = norm(r.get('home_name_ar')), norm(r.get('away_name_ar'))
            if a_ and b_ and a_ in tn and b_ in tn:
                cand.append(r)
        if len(cand) != 1:
            continue
        hits.append((cand[0]['match_key'], hit))
    return hits


def post_texts(html):
    """The text of every post in the preview, as the page wrote it, one entry per post."""
    import html as _html  # noqa: PLC0415
    out = []
    for block in re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', html or '', re.S):
        text = _html.unescape(re.sub(r'<br\s*/?>', '\n', block))
        text = re.sub(r'<[^>]+>', '', text)
        if text.strip():
            out.append(text)
    return out


def ocr(path):
    env = dict(os.environ, TESSDATA_PREFIX=TESSDATA)
    try:
        r = subprocess.run(['tesseract', path, 'stdout', '-l', 'ara+eng'], capture_output=True,
                           timeout=120, env=env)
    except Exception as e:  # noqa: BLE001
        return '', '%s: %s' % (type(e).__name__, str(e)[:80])
    if r.returncode != 0:
        return '', (r.stderr or b'').decode('utf-8', 'replace')[:120]
    return r.stdout.decode('utf-8', 'replace'), None


def select_readable(name, photos, per=2, max_photos=6, fetch=None, ocr_fn=None, min_chars=40):
    """The pictures worth reading, from the newest backwards, and what each attempt returned.

    Owner 2026-12-10 (parent 15:00): the lane read the last `per` pictures and nothing else, so on a channel
    whose newest pictures carry no text it read the emptiest two and reported `read 0 characters` while a table
    sat four pictures back. Measured on t.me/s/infosat44, 22 pictures on the page: the last three read 0
    characters and picture 0 carries the day's fixture card. So the walk goes backwards over at most
    `max_photos` pictures and stops once `per` of them read: a channel is judged on the pictures that carry
    something, and `unreadable` counts the ones that carried nothing on the way.
    """
    fetch = fetch or (lambda url: get(url, binary=True))
    ocr_fn = ocr_fn or ocr
    readable, tried, last_error = [], 0, None
    for i, url in enumerate(reversed(list(photos))):
        if i >= max_photos or len(readable) >= per:
            break
        tried += 1
        path = '/tmp/tg_ocr_%s_%d.jpg' % (name, i)
        try:
            with open(path, 'wb') as f:
                f.write(fetch(url))
        except Exception as e:  # noqa: BLE001
            last_error = '%s: %s' % (type(e).__name__, str(e)[:60])
            continue
        text, err = ocr_fn(path)
        if err or len(norm(text)) < min_chars:
            last_error = err or 'read %d characters: too little to be a schedule' % len(norm(text))
            continue
        readable.append(text)
    return readable, tried, last_error


def main():
    write = '--write' in sys.argv
    per = int(sys.argv[sys.argv.index('--per-channel') + 1]) if '--per-channel' in sys.argv else 2
    # how many pictures to walk backwards through looking for `per` that read: the newest picture on a channel
    # is often an advert, and the lane used to stop there.
    max_photos = int(sys.argv[sys.argv.index('--max-photos') + 1]) if '--max-photos' in sys.argv else 6
    try:
        ensure_tessdata()
    except Exception as e:  # noqa: BLE001
        print('OCR unavailable: %s' % e)
    rows = match_identity.visible_rows(json.load(open(MC, encoding='utf-8'))['matches'])
    labels = label_list(json.load(open(ALIAS, encoding='utf-8')))

    health, matches = {}, {}
    for name in CHANNELS:
        h = {'ok': False, 'photos': 0, 'readable': 0, 'unreadable': 0, 'contributed': 0,
             'text_read': 0, 'image_read': 0, 'contributed_text': 0, 'contributed_image': 0}
        try:
            html = get('https://t.me/s/%s?_=%d' % (name, int(time.time())))
        except Exception as e:  # noqa: BLE001
            h['error'] = '%s: %s' % (type(e).__name__, str(e)[:80])
            health[name] = h
            continue
        photos = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", html)
        photos = photos[-per:]
        h['photos'] = len(photos)
        h['ok'] = True
        # the post text first: a channel that publishes the table as text is a source this lane used to be blind to
        texts = post_texts(html)
        h['text_read'] = len(texts)
        for text in texts:
            for key, channel in lines_to_hits(text.split('\n'), rows, labels):
                matches.setdefault(key, []).append({'channel': channel, 'source': 'telegram-text:%s' % name})
                h['contributed'] += 1
                h['contributed_text'] += 1
        if not photos:
            h['reason'] = ('no picture in the preview; %d text post(s) read' % len(texts)) if texts else \
                'no picture and no text post in the preview'
            if h['contributed_text']:
                h['reason'] = 'text read: %d line(s) named a fixture and a channel' % h['contributed_text']
            health[name] = h
            continue
        texts, tried, last_error = select_readable(name, photos, per=per, max_photos=max_photos)
        h['photos_tried'] = tried
        h['unreadable'] = max(0, tried - len(texts))
        if last_error:
            h['last_error'] = last_error
        for text in texts:
            h['readable'] += 1
            h['image_read'] += 1
            for key, hit in lines_to_hits(text.split('\n'), rows, labels):
                matches.setdefault(key, []).append({'channel': hit, 'source': 'telegram-ocr:%s' % name})
                h['contributed'] += 1
                h['contributed_image'] += 1
        if h['readable'] and not h['contributed']:
            h['reason'] = 'read, but no line named both a fixture and a known channel'
        health[name] = h
    doc = {'schema': 'telegram-ocr/1', 'run_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
           'rule': ('a line counts only when it names the fixture and the channel is a label already in the '
                    'alias table; an unreadable or partly read picture contributes nothing and says why'),
           'counts': {'matches': len(matches),
                      'records': sum(len(v) for v in matches.values()),
                      'readable': sum(v.get('readable', 0) for v in health.values()),
                      'unreadable': sum(v.get('unreadable', 0) for v in health.values())},
           'health': health, 'matches': matches}
    print('ocr: matches %d records %d readable %d unreadable %d'
          % (doc['counts']['matches'], doc['counts']['records'], doc['counts']['readable'],
             doc['counts']['unreadable']))
    for k, v in health.items():
        print(' ', k, {x: v[x] for x in ('photos', 'readable', 'unreadable', 'contributed') if x in v},
              v.get('reason') or v.get('error') or '')
    if write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())

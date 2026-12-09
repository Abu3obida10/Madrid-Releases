#!/usr/bin/env python3
"""Read the Telegram schedule pictures. A separate job, its own cadence.

Owner 2026-12-06: the schedule channels post pictures, not text, so a text reader reports nothing on the
days the schedule is a picture. This job reads the picture and writes what it could read; the channel merge
picks up whatever it last produced.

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
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'telegram_ocr.json')
ALIAS = os.path.join(ROOT, 'channel_alias_ar.json')
MC = os.path.join(ROOT, 'match_channels.json')
TESSDATA = os.environ.get('TESSDATA_PREFIX') or '/tmp/tessdata'
UA = {'User-Agent': 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'}
CHANNELS = ['OWSR_3', 'matches_today2', 'magicoo3', 'infosat44',
            'AlwanSports', 'sport_news_6', 'Offsideahdaff']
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
TRAINED = {'ara': 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/ara.traineddata',
           'eng': 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata'}


def norm(s):
    s = (s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'[^0-9a-z\u0600-\u06ff]+', '', s)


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


def main():
    write = '--write' in sys.argv
    per = int(sys.argv[sys.argv.index('--per-channel') + 1]) if '--per-channel' in sys.argv else 2
    try:
        ensure_tessdata()
    except Exception as e:  # noqa: BLE001
        print('OCR unavailable: %s' % e)
    rows = json.load(open(MC, encoding='utf-8'))['matches']
    labels = []
    for a in json.load(open(ALIAS, encoding='utf-8'))['aliases']:
        if a.get('app_name'):
            labels.append(a['app_name'])
    labels = sorted({l for l in labels if norm(l)}, key=len, reverse=True)

    health, matches = {}, {}
    for name in CHANNELS:
        h = {'ok': False, 'photos': 0, 'readable': 0, 'unreadable': 0, 'contributed': 0}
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
        if not photos:
            h['reason'] = 'no picture in the preview'
            health[name] = h
            continue
        for i, url in enumerate(photos):
            path = '/tmp/tg_ocr_%s_%d.jpg' % (name, i)
            try:
                with open(path, 'wb') as f:
                    f.write(get(url, binary=True))
            except Exception as e:  # noqa: BLE001
                h['unreadable'] += 1
                h['last_error'] = '%s: %s' % (type(e).__name__, str(e)[:60])
                continue
            text, err = ocr(path)
            if err or len(norm(text)) < 40:
                h['unreadable'] += 1
                h['last_error'] = err or 'read %d characters: too little to be a schedule' % len(norm(text))
                continue
            h['readable'] += 1
            for line in text.split('\n'):
                tn = norm(line)
                if len(tn) < 8:
                    continue
                hit = next((l for l in labels if norm(l) in tn), None)
                if not hit:
                    continue
                cand = []
                for r in rows:
                    a_, b_ = norm(r.get('home_name_ar')), norm(r.get('away_name_ar'))
                    if a_ and b_ and a_ in tn and b_ in tn:
                        cand.append(r)
                if len(cand) != 1:
                    continue
                matches.setdefault(cand[0]['match_key'], []).append(
                    {'channel': hit, 'source': 'telegram-ocr:%s' % name})
                h['contributed'] += 1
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

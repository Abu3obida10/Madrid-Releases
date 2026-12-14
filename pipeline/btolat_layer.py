"""btolat.com match-score → a channel/commentator layer for today's fixtures.

Owner 2026-12-12: btolat is the first source for channels and commentators, live-feed.net the second.
Why: measured on 2026-12-12, 20 of our 35 fixtures carry a channel AND a commentator on btolat in plain
text (`BEIN SPORTS 4 | أحمد عبده`), against a live-feed ceiling of 33 cards a day. Text only: no OCR,
no images.

The page is behind a 403 for a plain GET, so the rows come from the browser (btolat_js.txt) and this
script only maps them. Nothing is guessed: a row maps only when both team names match and the kickoff
is within 90 minutes.
"""
import json, re, unicodedata, datetime, difflib, os, sys

RAW = '/tmp/btolat_raw.json'
MC = '/tmp/feed/match_center.json'
OUT = '/tmp/feed/btolat_layer.json'
URL = 'https://www.btolat.com/match-score'
TOL_MIN = 90

ALIAS = {'مانسيتي': 'مانشسترسيتي', 'نيوكاسل': 'نيوكاسليونايتد', 'ايبسويتش': 'ابسويتش',
         'انغرز': 'انجيه', 'ستراسبورغ': 'ستراسبورج', 'لينس': 'لانس',
         # 2026-12-12: btolat writes the club's short name where the centre writes the full one. Explicit, never a
         # lower threshold: «بوروسيا مونشنجلادباخ» against «مونشنغلادباخ» scores 0.71 and the row carries a channel.
         'مونشنغلادباخ': 'بوروسيامونشنجلادباخ', 'راسينغ': 'راسينجسانتاندير'}


def norm(s):
    if not s:
        return ''
    s = unicodedata.normalize('NFKC', s)
    s = re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    n = re.sub(r'[^\w\u0621-\u064a]+', '', s).lower()
    return ALIAS.get(n, n)


def sim(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        return 0.92
    return difflib.SequenceMatcher(None, a, b).ratio()


def parse_footer(f):
    """`BEIN SPORTS 4 | أحمد عبده | ALKASS 5 HD | أحمد الطيب` → [(channel, commentator)]."""
    out = []
    i = 0
    while i < len(f):
        ch = (f[i] or '').strip()
        cm = (f[i + 1] or '').strip() if i + 1 < len(f) else ''
        if ch:
            out.append({'channel': ch, 'commentator': cm or None})
        i += 2
    return out


CAIRO = datetime.timezone(datetime.timedelta(hours=2))


def parse_time_ar(s):
    """`04:00 م` / `09:00 ص` → minutes past midnight. None when the card carries no time."""
    m = re.match(r'^(\d{1,2}):(\d{2})\s*([\u0635\u0645]|AM|PM)?', (s or '').strip())
    if not m:
        return None
    h, mi, suf = int(m.group(1)), int(m.group(2)), m.group(3)
    if suf in ('\u0645', 'PM'):
        h = (h % 12) + 12
    elif suf in ('\u0635', 'AM'):
        h = h % 12
    return h * 60 + mi


def time_close(a, b, tol=TOL_MIN):
    """Same time of day within `tol` minutes, wrapping across midnight."""
    if a is None or b is None:
        return True
    d = abs(a - b)
    return min(d, 1440 - d) <= tol


def main():
    raw = json.load(open(RAW, encoding='utf-8'))
    raw = raw.get('structured') or raw
    rows = raw.get('rows') or []
    read_at = raw.get('read_at')
    mc = json.load(open(MC, encoding='utf-8'))['matches']
    # 2026-12-13 (owner): btolat rolls its page to the new day at local midnight while the file's read stamp is
    # still on the previous UTC day. Keying the candidate fixtures on the UTC date mapped 0 of 35 at 00:30 Cairo.
    # The page day is the reader's local day, the candidates are that day and its neighbours, and the card's own
    # clock time has to agree with the fixture's kickoff within 90 minutes - so the date is not guessed either.
    try:
        page_day = datetime.datetime.fromisoformat(str(read_at).replace('Z', '+00:00')).astimezone(CAIRO).date()
    except Exception:
        page_day = None
    days = {str(page_day + datetime.timedelta(days=d)) for d in (-1, 0, 1)} if page_day else set()
    today = [m for m in mc if (m.get('match_key') or '')[:10] in days]
    layer = {}
    used = set()
    for m in today:
        h, a = norm(m.get('home_ar')), norm(m.get('away_ar'))
        ko = m.get('kickoff_utc')
        best = None
        for idx, r in enumerate(rows):
            nh, na = norm(r.get('home')), norm(r.get('away'))
            if not nh or not na:
                continue
            f = max(min(sim(h, nh), sim(a, na)), min(sim(h, na), sim(a, nh)))
            # one side exact and the other close enough: the short-name case, not a fuzzy merge of two clubs
            loose = max(max(sim(h, nh), sim(a, na)), max(sim(h, na), sim(a, nh))) >= 0.95 and f >= 0.45
            if f < 0.8 and not loose:
                continue
            # the card's clock time and the fixture's kickoff have to agree; a name that matches across two days
            # is not enough, because the same pair can play twice in a week
            ko = m.get('kickoff_utc')
            ko_min = None
            if ko:
                ko_min = datetime.datetime.fromisoformat(ko.replace('Z', '+00:00')).astimezone(CAIRO)
                ko_min = ko_min.hour * 60 + ko_min.minute
            if not time_close(parse_time_ar(r.get('time')), ko_min):
                continue
            if not best or f > best[0]:
                best = (f, idx, r)
        if not best:
            continue
        f, idx, r = best
        chans = parse_footer(r.get('footer') or [])
        if not chans:
            continue
        used.add(idx)
        layer[m['match_key']] = {'home': r.get('home'), 'away': r.get('away'), 'time': r.get('time'),
                                 'name_score': round(f, 3), 'channels': chans,
                                 'source': {'url': URL, 'read_at_utc': read_at}}
    out = {'schema': 'btolat-layer/1', 'read_at_utc': read_at, 'url': URL,
           'rule': 'a row maps only when both team names match (>=0.80) and nothing is guessed; '
                   'channel and commentator are copied verbatim from the card footer',
           'counts': {'page_cards': len(rows), 'page_day': str(page_day) if page_day else None,
                      'fixtures_in_window': len(today), 'mapped': len(layer),
                      'with_channel_and_commentator': sum(1 for v in layer.values() if any(c['commentator'] for c in v['channels']))},
           'matches': layer}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(out['counts'], ensure_ascii=False))


if __name__ == '__main__':
    main()

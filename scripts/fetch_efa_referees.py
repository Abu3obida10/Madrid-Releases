#!/usr/bin/env python3
"""Read the Egyptian FA's referee appointments: the crew for each Egyptian league match, before kickoff.

Why this source and not a stats page: the EFA referees committee prints the appointment itself, one article per
match day, headed "حكام مباريات ...", and lists for every match that day the referee, his two assistants, the
fourth official, the assessor and the match observer. Measured 2026-12-13 (parent's assignment, article
"حكام مباريات الجمعة في الحولة 16 لدوري المحترفين"): published 00:50 on the day of the matches for kickoffs at
14:30, so the names are on the page about 14 hours before the whistle. No stats API we read states an Egyptian
referee before the match ends: filgoal prints `RefereeName` only on match day (null 40 hours out, stated 8-11
hours before kickoff on 2026-12-10), ysscores states no referee at all on an upcoming page, btolat states none,
and yallakora states none. So this file is the official route, and filgoal is the second read behind it.

The lane's own network is the question every run answers here: efa.com.eg answers 403 to a plain request from
our sandbox and 200 through a browser session, so each URL keeps its http status and a refusal is written as
`refused`, never as "the EFA names no referee". A source that has not passed a real request does not enter the
feed, and this file says which it was.

Matching: an appointment names two clubs. It is placed on a fixture only when both of its names match that
fixture's two names on the day the article is about (the published date, else the day after), through the same
club-name fold the filgoal matcher uses. A line that matches no single fixture is counted in `unplaced`; two
fixtures that both match are counted in `ambiguous` and neither is placed. Nothing is guessed onto a row.

Usage: fetch_efa_referees.py [--write] [--probe]
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_filgoal_pages import match_fold  # noqa: E402  one club-name fold for every matcher in this repo

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = 'data/efa_referee_appointments.json'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36'
# The news index, not the referees committee page: the appointments are published as news and the committee page
# only links them. Both are kept so a moved index is one line to change.
INDEX_URLS = ('https://www.efa.com.eg/ar/%D8%A7%D9%84%D8%A3%D8%AE%D8%A8%D8%A7%D8%B1/',
              'https://www.efa.com.eg/ar/')
APPOINTMENT_TITLE = 'حكام مباريات'
CAIRO = datetime.timezone(datetime.timedelta(hours=2))

ROLE_LABELS = (
    ('حكم الفار', 'var'), ('حكما للفار', 'var'), ('حكم فيديو', 'var'),
    ('حكما للساحة', 'referee'), ('حكم الساحة', 'referee'), ('حكم ساحة', 'referee'),
    ('مساعدين', 'assistants'), ('مساعدا', 'assistants'), ('مساعد', 'assistants'),
    ('حكما رابعا', 'fourth'), ('حكم رابع', 'fourth'), ('رابعا', 'fourth'),
    ('مقيما للحكام', 'assessor'), ('مقيم الحكام', 'assessor'),
    ('مراقبا للمباراة', 'observer'), ('مراقب المباراة', 'observer'),
)


# 2026-12-13 (parent): efa.com.eg answers a browser with 200 and every non-browser client with 403 and the
# header `cf-mitigated: challenge` - a Cloudflare JavaScript challenge, not an IP block and not a rate limit.
# A runner cannot execute the challenge, so the lane would record a refusal every cycle and read as "the source
# said no". The owner's rule is that a protection challenge is never worked around, so the lane names it once,
# writes `skipped`, and stops asking. Measured from the sandbox on 2026-12-12T22:42Z: 403, cf-mitigated challenge,
# `<title>Just a moment...</title>`, on both www and apex, with and without a browser user agent.
CHALLENGE = {'seen': False, 'status': None, 'url': None}


def get(url, timeout=25):
    """(status, text). A refusal is a status, not an exception: the file records it."""
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        if str(e.headers.get('cf-mitigated') or '').lower() == 'challenge':
            CHALLENGE['seen'] = True
            CHALLENGE['status'] = e.code
            CHALLENGE['url'] = url
        return e.code, ''
    except Exception:
        return None, ''


def plain(html):
    """The page as text: tags out, entities out, one space between words, one line per block."""
    t = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', html or '')
    t = re.sub(r'(?i)</(p|div|li|h[1-6]|tr)>', '\n', t)
    t = re.sub(r'(?i)<br\s*/?>', '\n', t)
    t = re.sub(r'<[^>]+>', ' ', t)
    for a, b in (('&nbsp;', ' '), ('&amp;', '&'), ('&quot;', '"'), ('&#39;', "'"), ('&lt;', '<'),
                 ('&gt;', '>')):
        t = t.replace(a, b)
    t = re.sub(r'[ \t\u00a0]+', ' ', t)
    return '\n'.join(ln.strip() for ln in t.split('\n') if ln.strip())


def published_at(text):
    """The article's own stamp. The page prints 'الجمعة 11-12-2026' and '12:50 ص' on separate lines."""
    day = re.search(r'(\d{1,2})-(\d{1,2})-(\d{4})', text or '')
    if not day:
        return None
    d, m, y = int(day.group(1)), int(day.group(2)), int(day.group(3))
    clock = re.search(r'(\d{1,2}):(\d{2})\s*(ص|م|AM|PM)', text or '')
    hour, minute = 0, 0
    if clock:
        hour, minute = int(clock.group(1)) % 12, int(clock.group(2))
        if clock.group(3) in ('م', 'PM'):
            hour += 12
    try:
        return datetime.datetime(y, m, d, hour, minute, tzinfo=CAIRO)
    except ValueError:
        return None


def parse_crew(line):
    """{'referee': ..., 'assistants': [...], 'fourth': ..., 'assessor': ..., 'observer': ...} from one line.

    The line is written as '<referee> ( حكما للساحة ) و<assistant> و<assistant> ( مساعدين ) و<fourth> ( حكما رابعا )
    و<assessor> ( مقيما للحكام ) و<observer> ( مراقبا للمباراة)'. The names sit BEFORE the label that describes
    them: the words between the previous label and this one are this label's names, which is why the referee is
    the text in front of the first label and the observer the text in front of the last.
    """
    out = {}
    marks = [(m.start(), m.end(), m.group(1)) for m in re.finditer(r'\(\s*([^()]{2,24})\s*\)', line or '')]
    prev_end = 0
    for start, end, label in marks:
        role = None
        for ar_label, key in ROLE_LABELS:
            if ar_label in label:
                role = key
                break
        names = line[prev_end:start]
        prev_end = end
        if not role:
            continue
        names = re.sub(r'^[\s\u0648\u060c,]+', '', names)
        names = re.sub(r'[\s\u0648\u060c,]+$', '', names)
        parts = [p.strip() for p in re.split(r'\s+و\s*|[\u060c,]', names) if p.strip()]
        if not parts:
            continue
        if role == 'assistants':
            out.setdefault('assistants', []).extend(parts)
        else:
            out[role] = parts[0]
    return {k: v for k, v in out.items() if v}


def parse_appointments(text):
    """Every match line in one appointment article: home, away, stadium, crew.

    A line is a match when it carries '×' between two names and one of the role labels. Everything else on the
    page (the headline, the intro sentence, the footer) is not a match and is not read as one.
    """
    matches = []
    for line in plain(text).split('\n'):
        if '×' not in line and ' x ' not in line:
            continue
        if not any(label in line for label, _ in ROLE_LABELS):
            continue
        head, _, crew_text = line.partition(':')
        if not crew_text:
            continue
        head = re.sub(r'^[\s\-\u2013\u2022]+', '', head)
        m = re.match(r'(.+?)\s*[×x]\s*(.+?)\s*(?:\(([^)]*)\))?\s*$', head)
        if not m:
            continue
        home, away, stadium = m.group(1).strip(), m.group(2).strip(), (m.group(3) or '').strip()
        crew = parse_crew(crew_text)
        if not crew.get('referee'):
            continue
        matches.append(dict({'home_ar': home, 'away_ar': away, 'stadium_ar': stadium or None}, **crew))
    return matches


def article_links(html, base='https://www.efa.com.eg'):
    """(url, title) for every appointment article linked from an index page."""
    out = []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html or '', re.S):
        href, inner = m.group(1), plain(m.group(2))
        if not inner or APPOINTMENT_TITLE not in inner:
            continue
        if href.startswith('/'):
            href = base + href
        if not href.startswith('http'):
            continue
        if (href, inner) not in out:
            out.append((href, inner))
    return out


def egyptian_rows():
    """The centre's Egyptian fixtures: the rows an appointment may be placed on."""
    path = os.path.join(ROOT, 'match_center.json')
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except Exception:
        return []
    rows = []
    for m in doc.get('matches') or []:
        comp = str(m.get('competition_ar') or '')
        if 'مصر' not in comp and 'المصري' not in comp:
            continue
        rows.append({'match_key': m.get('match_key'), 'kickoff_utc': m.get('kickoff_utc'),
                     'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar'), 'competition_ar': comp})
    return rows


def cairo_date(iso_utc):
    try:
        return (datetime.datetime.strptime(str(iso_utc)[:19], '%Y-%m-%dT%H:%M:%S')
                .replace(tzinfo=datetime.timezone.utc).astimezone(CAIRO).date())
    except (ValueError, TypeError):
        return None


def place(matches, rows, day):
    """Put one article's matches on fixtures. Both club names, on the article's day, or nothing."""
    placed, unplaced, ambiguous = {}, [], []
    for ap in matches:
        home, away = match_fold(ap.get('home_ar')), match_fold(ap.get('away_ar'))
        if not home or not away:
            unplaced.append(ap)
            continue
        hits = [r for r in rows
                if cairo_date(r.get('kickoff_utc')) == day
                and {match_fold(r.get('home_ar')), match_fold(r.get('away_ar'))} == {home, away}]
        if len(hits) == 1:
            placed[hits[0]['match_key']] = ap
        elif len(hits) > 1:
            ambiguous.append({'appointment': ap, 'match_keys': [h['match_key'] for h in hits]})
        else:
            unplaced.append(ap)
    return placed, unplaced, ambiguous


def main(argv):
    write = '--write' in argv
    probe = '--probe' in argv
    now = datetime.datetime.now(datetime.timezone.utc)
    read_at = now.strftime('%Y-%m-%dT%H:%M:%SZ')

    index_status, index_url, links = None, None, []
    for url in INDEX_URLS:
        status, html = get(url)
        if index_status is None:
            index_status, index_url = status, url
        if status == 200 and html:
            index_status, index_url = status, url
            links = article_links(html)
            if links:
                break
    if probe:
        print(json.dumps({'index_url': index_url, 'http_status': index_status,
                          'appointment_links': len(links),
                          'cloudflare_challenge': CHALLENGE['seen'],
                          'skipped': 'cloudflare_challenge' if CHALLENGE['seen'] else None},
                         ensure_ascii=False))
        return 0

    rows = egyptian_rows()
    by_key, articles, refused = {}, [], []
    counts = {'articles_seen': len(links), 'articles_read': 0, 'articles_refused': 0,
              'matches_parsed': 0, 'placed': 0, 'unplaced': 0, 'ambiguous': 0}
    for url, title in links:
        status, html = get(url)
        if status != 200 or not html:
            refused.append({'url': url, 'title_ar': title, 'http_status': status})
            counts['articles_refused'] += 1
            continue
        counts['articles_read'] += 1
        text = plain(html)
        pub = published_at(text)
        matches = parse_appointments(text)
        counts['matches_parsed'] += len(matches)
        art = {'url': url, 'title_ar': title,
               'published_at_utc': (pub.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                                     if pub else None),
               'matches': matches}
        if not matches or not pub:
            articles.append(art)
            continue
        # the article is about the day it was published, or the day after when it is written the night before
        best, best_day = {}, None
        for day in (pub.date(), pub.date() + datetime.timedelta(days=1)):
            placed, unplaced, ambiguous = place(matches, rows, day)
            if len(placed) > len(best):
                best, best_day = placed, day
        art['fixture_day'] = best_day.isoformat() if best_day else None
        art['placed'] = len(best)
        articles.append(art)
        for mk, ap in best.items():
            by_key[mk] = {'referee': ap.get('referee'), 'assistants': ap.get('assistants') or [],
                          'fourth': ap.get('fourth'), 'var': ap.get('var'),
                          'assessor': ap.get('assessor'), 'observer': ap.get('observer'),
                          'home_ar': ap.get('home_ar'), 'away_ar': ap.get('away_ar'),
                          'stadium_ar': ap.get('stadium_ar'),
                          'article_title_ar': title, 'source_url': url,
                          'published_at_utc': art['published_at_utc'], 'read_at_utc': read_at}
        counts['placed'] += len(best)
        counts['unplaced'] += len(matches) - len(best)
        counts['ambiguous'] += len(ambiguous)

    doc = {
        'schema': 'efa-referee-appointments/1',
        'note': ('The Egyptian FA referees committee states the crew for each match of a day in one article. '
                 'A refusal keeps its http status here and is never read as "the EFA names no referee".'),
        'read_at_utc': read_at,
        'index_url': index_url,
        'index_http_status': index_status,
        'counts': counts,
        # a challenge is not a refusal: the source never answered. Saying so once is the whole point of the field,
        # and it keeps `refused` meaning "the EFA said no" rather than "a wall stood in front of us".
        'skipped': ('cloudflare_challenge' if CHALLENGE['seen'] else None),
        'skipped_detail': ({'status': CHALLENGE['status'], 'url': CHALLENGE['url'],
                            'why': 'cf-mitigated: challenge - a browser challenge this lane does not attempt'}
                           if CHALLENGE['seen'] else None),
        'refused': refused,
        'articles': articles,
        'by_match_key': by_key,
    }
    if write:
        out_path = os.path.join(ROOT, OUT)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print(json.dumps(dict({'wrote': OUT}, **counts, index_http_status=index_status), ensure_ascii=False))
    else:
        print(json.dumps(dict(counts, index_http_status=index_status, by_match_key=len(by_key)),
                         ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

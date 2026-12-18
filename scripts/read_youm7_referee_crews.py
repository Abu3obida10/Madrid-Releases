#!/usr/bin/env python3
"""Read the referee crews a public Arabic newspaper prints for a matchday, and record them for the centre.

Owner 2026-12-14 (parent), after efa.eg turned out to be behind a Cloudflare challenge: the FA's page is the
official announcement but a script cannot read it without passing a bot check, and passing one is off the table.
youm7.com answers 200 to a plain client and prints the same appointment in Arabic, so it is the source this lane
reads. The FA's own record stays in `data/efa_referee_crews.json` as a one-off reference; nothing fetches it.

How a crew is found, and nothing else is:
  * the sports section (`/Section/أخبار-الرياضة/298/<page>`) lists the day's stories with their titles;
  * a story is a crew announcement when its body says `الحكم <NAME> حكمًا للساحة`, and the fixture it belongs to is
    the nearest `مباراة <A> و<B>` before that phrase - one story can carry two crews, which is how the roundup
    "طارق مجدى حكما لمباراة بيراميدز والبنك الأهلى وبسيونى لزد والسويس بتروجت" is written;
  * the date is the date in the story's own url (`/story/2026/12/13/...`), not the day the page was read.

What it will not do: guess a name, transliterate one, take a name from a headline alone when the body names no
one, or write a crew whose fixture it cannot place. A story that mentions referees without appointing one
("لجنة الحكام تحسم 10 حالات") records nothing.

    python3 scripts/read_youm7_referee_crews.py               # read the last few pages and record
    python3 scripts/read_youm7_referee_crews.py --pages 10    # a deeper pass
"""
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'youm7_referee_crews.json')
SCHEMA = 'referee-crews/1'
SECTION = 'https://www.youm7.com/Section/%s/298/%d'
SPORT = urllib.parse.quote('أخبار-الرياضة')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')

# «إلى الحكم إبراهيم محمد حكمًا للساحة» / «للحكم محمود بسيونى حكما للساحة»
CHARGE = re.compile(r'(?:إلى\s+)?(?:ال)?حكم\s+([\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+){0,3}?)\s+حكم(?:ا|ًا|اً)\s+للساحة')
# 2026-12-18 (parent): the page prints the same appointment without «الحكم» in front of the name -
# «إسناد مباراة وي مع ميجاسبورت لطاقم تحكيم يضم عمر شلبي حكمًا للساحة» and «لطاقم تحكيم بقيادة ...». Measured on the
# story of 17 December: six sentences carry «حكمًا للساحة» and the old shape matched two of them, so four crews were
# read as no crew at all.
CHARGE_CREW = re.compile(r'(?:لطاقم\s+تحكيم\s+(?:يضم|بقيادة)|بقيادة)\s+'
                         r'([\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+){0,3}?)\s+حكم(?:ا|ًا|اً)\s+للساحة')
# and one crew is printed with no «حكمًا للساحة» at all: «يتولى الحكم عمرو عابدين العطار قيادة اللقاء تحكيميًا».
# It is the same appointment said the other way round, and it is the only sentence that names that crew.
CHARGE_LEADS = re.compile(r'يتولى\s+(?:ال)?حكم\s+'
                          r'([\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+){0,3}?)\s+قيادة\s+اللقاء\s+تحكيمي(?:ا|ًا|اً)')
CHARGES = (CHARGE, CHARGE_CREW, CHARGE_LEADS)
# «إدارة مباراة الأهلي وبترول أسيوط» - the pair the charge belongs to
# 2026-12-15 (parent 21:19): the away name ran past the end of its sentence - «مباراة إنبي وطلائع الجيش يشهد ستاد
# السلام في» gave the pair ('إنبي', 'طلائع الجيش يشهد ستاد السلام'), because the paragraph break the page uses to end
# that clause was collapsed to a space before this regex ever saw it. The break is now kept (see _text) and the name
# stops on it, and a name longer than three words is refused rather than published - a team name in this corpus is at
# most three words, so a fourth is the next sentence arriving, not a longer name.
MAX_NAME_WORDS = 3
STOP = '،,.:؛»\n'
# the cap is deliberately wider than a name: a name that overruns must still MATCH, so the guard below can refuse it
# with its reason. A cap narrow enough to fail the match turns a refused row into a silent one.
# 2026-12-18 (parent): the pair is now printed as «مباراة الترسانة مع الإسماعيلي» as often as with a waw, and the
# noun varies in the same story - «مباراة ... مع ...» six times, «لقاء ... مع ...» four, «مواجهة ... و...» four.
# Measured on the same story: six «مع» pairs against two waw pairs, while the story of 15 December carried four waw
# pairs and no «مع» at all. A reader that only knows the waw reads every crew as unplaceable. The noun is read after
# «مباراة» or «لقاء» or «مواجهة» and nothing else is widened.
FIXTURE = re.compile(r'(?:مباراة|لقاء|مواجهة)\s+([\u0600-\u06ff][\u0600-\u06ff\s]{1,40}?)\s+(?:و\s*|مع\s+)'
                     r'([\u0600-\u06ff][\u0600-\u06ff\s]{0,40}?)\s*([' + STOP + r']|$)')
REFUSED = []

# 2026-12-18 (parent): «إحكام» contains «حكام», so a story about a lorry loaded without securing its load
# («دون إحكام ربطها») was read as a refereeing story and cost a page read. A title is about referees when one of its
# words IS that word, after the article and the conjunction a headline puts in front of it.
CREW_WORDS = ('حكم', 'حكام', 'تحكيم')
_WORD_PREFIXES = ('وال', 'بال', 'كال', 'فال', 'لل', 'ال', 'و', 'ف', 'ب', 'ك', 'ل')


def is_a_crew_title(title):
    """Whether a headline is about the referees, by the word it uses and not by a substring of a longer word."""
    for token in re.split(r'[^\u0600-\u06ff]+', title or ''):
        if not token:
            continue
        word = token
        for pre in _WORD_PREFIXES:
            if word.startswith(pre) and len(word) > len(pre):
                word = word[len(pre):]
                break
        if word in CREW_WORDS:
            return True
    return False


def _get(url, timeout=25):
    req = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%#'),
                                 headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'ignore')


def _text(page):
    page = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', page, flags=re.S)
    # a paragraph break is where one sentence ends and the next begins, and the fixture parser needs it: collapsing
    # it to a space is what let one team name swallow the opening of the following sentence.
    page = re.sub(r'</p\s*>|<br\s*/?>|</div\s*>', '\n', page, flags=re.I)
    page = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    page = re.sub(r'[ \t\r\f\v]+', ' ', page)
    return re.sub(r' *\n *', '\n', page)


def stories(pages=6, pause=0.6):
    """(url, title) for every story the sports section lists, newest first, one entry per story id."""
    seen, out = set(), []
    for page in range(1, pages + 1):
        try:
            body = _get(SECTION % (SPORT, page))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as e:
            print('section page %d failed: %s' % (page, str(e)[:80]))
            continue
        for href, title in re.findall(r'href="(/story/[^"]+)"[^>]*>(.*?)</a>', body, flags=re.S):
            title = html.unescape(re.sub(r'<[^>]+>', '', title)).strip()
            sid = href.rstrip('/').rsplit('/', 1)[-1]
            if not title or sid in seen:
                continue
            seen.add(sid)
            out.append((href, title))
        if pause:
            time.sleep(pause)
    return out


def crews_in(text):
    """(name, home, away) for every charge in one story, the fixture taken from the text before the charge.

    The pair is read from the nearest `مباراة A وB` before the charge, which is how one story carries two crews.
    A charge with no pair before it is dropped: a name with no fixture is not a record.
    """
    out = []
    for m in sorted([m for pat in CHARGES for m in pat.finditer(text)], key=lambda x: x.start()):
        name = m.group(1).strip()
        if not name or len(name.split()) > 3:
            continue
        head = text[:m.start()]
        pairs = list(FIXTURE.finditer(head))
        if not pairs:
            continue
        p = pairs[-1]
        a, b = p.group(1).strip(), p.group(2).strip()
        a = re.sub(r'^(?:إدارة|ادارة)\s+', '', a).strip()
        # the guard: a name that is longer than a name is the next sentence arriving. The row is refused with its
        # reason instead of published short or long, and it is refused here, before anything is written.
        if len(a.split()) > MAX_NAME_WORDS or len(b.split()) > MAX_NAME_WORDS:
            REFUSED.append({'referee_ar': name, 'home_ar': a, 'away_ar': b,
                            'reason': 'name_longer_than_%d_words' % MAX_NAME_WORDS})
            continue
        # «مباراة زد والسويس بتروجت للحكم ...» - the lam of «للحكم» rides along with the second name
        b = re.sub(r'\s*لل$', '', b).strip()
        a = re.sub(r'\s*لل$', '', a).strip()
        if not a or not b or a == b:
            continue
        out.append((name, a, b))
    return out


def story_date(href):
    m = re.match(r'/story/(\d{4})/(\d{1,2})/(\d{1,2})/', href)
    if not m:
        return None
    return '%s-%02d-%02d' % (m.group(1), int(m.group(2)), int(m.group(3)))


def carry_forward(previous, found, days_read):
    """A crew this pass did not re-find stays, unless a successful read covered its day and named none.

    Owner 2026-12-18 (parent 07:10 EET). A pass that found nothing wrote `crew: []` over the two crews already
    published for 2026-12-15 - محمد عباس قابيل (المقاولون العرب × مودرن سبورت) and عبد الرحمن صالح (إنبي × طلائع
    الجيش) - and the counters moved from `stories_listed 278 · read 9 · found 2 · written 2` to
    `262 · 4 · 0 · 0`. The page listed fewer stories that morning; that is a fact about the page, not about the
    appointments it printed yesterday.

    The rule is the one the whole night is built on: a read that found nothing is not evidence that nothing is
    there. A row leaves only when a read that SUCCEEDED covered its own article day and named no crew for that
    fixture. A row whose day this pass never read is carried unchanged, with its own `read_at_utc`, and says so
    with `not_retried_this_cycle: true` - the mark `scripts/read_row_pages.py` uses for the same fact.

    `days_read` holds the article dates of the stories this pass fetched and parsed. A story that failed to
    fetch contributes no day, so a failed read can never be what removes a crew.
    """
    found_keys = {(r.get('article_date_cairo'), frozenset((r.get('home_ar'), r.get('away_ar')))) for r in found}
    carried = []
    for r in previous or []:
        if not isinstance(r, dict):
            continue
        key = (r.get('article_date_cairo'), frozenset((r.get('home_ar'), r.get('away_ar'))))
        if key in found_keys:
            continue                       # this cycle read the day and printed it again; the fresh row wins
        if r.get('article_date_cairo') in days_read:
            continue                       # the source was read for that day and named no crew for this fixture
        row = dict(r)
        row['not_retried_this_cycle'] = True
        carried.append(row)
    return carried + list(found)


def previous_rows():
    """The crews the published file carries now, or nothing when it is absent or unreadable."""
    try:
        with open(OUT, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = doc.get('crew') if isinstance(doc, dict) else None
    return [r for r in (rows or []) if isinstance(r, dict)]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--pages', type=int, default=6)
    ap.add_argument('--pause', type=float, default=0.6)
    a = ap.parse_args(argv)

    listed = stories(pages=a.pages, pause=a.pause)
    print('stories listed: %d' % len(listed))
    del REFUSED[:]
    read = kept = 0
    rows = []
    days_read = set()
    for href, title in listed:
        if not is_a_crew_title(title):
            continue
        try:
            body = _text(_get('https://www.youm7.com' + href))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as e:
            print('story %s failed: %s' % (href[-12:], str(e)[:60]))
            continue
        read += 1
        date = story_date(href)
        if date:
            days_read.add(date)
        for name, home, away in crews_in(body):
            kept += 1
            # the story's date is the day it was printed, which is the night before the match it names; the
            # fixture's own date is settled by the applier against the centre, never asserted here
            rows.append({'article_date_cairo': date, 'home_ar': home, 'away_ar': away, 'referee_ar': name,
                         'source': 'youm7.com', 'source_url': 'https://www.youm7.com' + href,
                         'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
        if a.pause:
            time.sleep(a.pause)

    # one row per (date, pair, name): the same appointment is often printed in two stories
    uniq, seen = [], set()
    for r in rows:
        k = (r['article_date_cairo'], r['referee_ar'], frozenset((r['home_ar'], r['away_ar'])))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)

    before = previous_rows()
    crew = carry_forward(before, uniq, days_read)
    carried = sum(1 for r in crew if r.get('not_retried_this_cycle'))

    doc = {
        'schema': SCHEMA,
        'note': ('The referee crews a public Arabic newspaper printed for a matchday, one row per fixture, in the '
                 'words the story used. Read from youm7.com - a plain public page, no login and no bot check passed. '
                 'A row carries the story it came from and the date in that story\'s url. Applied to '
                 'match_center.json by scripts/apply_efa_referee_crews.py, which matches on the Cairo date, an '
                 'Egyptian competition and both team names. No name here is a transliteration.'),
        'source': 'https://www.youm7.com/Section/أخبار-الرياضة/298/1',
        'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'counts': {'stories_listed': len(listed), 'stories_read': read, 'charges_found': kept,
                   'rows_written': len(crew), 'rows_carried': carried, 'rows_before': len(before),
                   'days_read': sorted(days_read)},
        'crew': crew,
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('stories read: %d · charges found: %d · rows written: %d · carried: %d of %d published'
          % (read, kept, len(crew), carried, len(before)))
    print('wrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

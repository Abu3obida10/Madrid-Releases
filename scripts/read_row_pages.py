#!/usr/bin/env python3
"""Read the page a fixture's own row points at, and record what it states about the referee and the stadium.

Why this exists (parent 2026-12-14 23:00): the centre said "no source" on ten of the twelve fixtures in the next
24 hours, and every one of those ten rows carries a `candidate_url` - its own ysscores match page - where the crew
is printed in full: «حكم الساحة» and his assistants, the fourth official and the VAR. Measured at 21:00Z: 10 of 12
pages named the referee, 2 did not (both Saudi, whose pages carry no referee field at all).

The cause is not a missing source and not a parser: `channel_ys_layer.json` holds 33 pages, and none of the twelve
fixtures is among them, so the lane that fills the referee never fetched the page the row itself points at. This
lane fetches exactly that page and nothing else.

What it writes, one row per fixture, in `data/row_page_reads.json`:

    present   the referee (and the stadium) the page states, with the page and the read time behind them;
    carried   the page was read and states no referee for this fixture - the honest absence, recorded so the row
              can stop saying "no source" about a page somebody read;
    failed    the read did not return a page, with the error, so "nobody could reach it" is not written as
              "it had nothing".

A name is written only as the page printed it. Nothing is transliterated, and a page that states a Latin name is
recorded as `named_in_latin_only` rather than turned into Arabic.

    python3 scripts/read_row_pages.py                 # every upcoming row with a candidate_url and no referee
    python3 scripts/read_row_pages.py --limit 20      # a smaller pass
    python3 scripts/read_row_pages.py --hours 48      # a wider window than the default 24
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
OUT = os.path.join(ROOT, 'data', 'row_page_reads.json')
SCHEMA = 'row-page-reads/1'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
ARABIC = re.compile(r'[\u0600-\u06ff]')

# «الحكم محمد الغازي المزيد حكم الساحة محمد الغازي» - the block the page prints for the crew
REFEREE = re.compile(r'الحكم\s+([\u0600-\u06ff][\u0600-\u06ff\s]{1,30}?)\s*(?:المزيد|حكم|$)')
STADIUM = re.compile(r'ملعب المباراة\s+([\u0600-\u06ff][\u0600-\u06ff\s]{1,40}?)\s*(?:الحكم|المزيد|القناة|$)')
LATIN_REF = re.compile(r'Referee[:\s]+([A-Z][A-Za-z\.\- ]{3,40})')


def _get(url, timeout=25):
    req = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%#'),
                                 headers={'User-Agent': UA, 'Accept-Language': 'ar'})
    return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', 'ignore')


def _text(page):
    page = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', page, flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', page)))


def read_page(text):
    """(referee_ar, stadium_ar, referee_latin) as the page states them; each is None when the page is silent.

    The page prints the crew in one block: «ملعب المباراة <stadium> الحكم <name> المزيد حكم الساحة <name> ...». The
    first «الحكم» is the main referee; a «الحكم الرابع» (the fourth official) is never taken as the referee, which is
    the mistake that turns a crew into the wrong name.
    """
    referee = stadium = latin = None
    for m in REFEREE.finditer(text):
        name = m.group(1).strip()
        if name.startswith('الرابع'):
            continue
        referee = name
        break
    m = STADIUM.search(text)
    if m:
        stadium = m.group(1).strip()
    m = LATIN_REF.search(text)
    if m:
        latin = m.group(1).strip()
    return referee, stadium, latin


def targets(centre, hours):
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for rec in centre.get('matches') or []:
        kickoff = str(rec.get('kickoff_utc') or '')
        try:
            when = dt.datetime.fromisoformat(kickoff.replace('Z', '+00:00'))
        except ValueError:
            continue
        if not (now < when <= now + dt.timedelta(hours=hours)):
            continue
        url = rec.get('candidate_url') or rec.get('commentator_page_url')
        if not url:
            continue
        if str(rec.get('referee_ar') or '').strip() and str(rec.get('stadium_ar') or '').strip():
            continue
        out.append((rec, url))
    out.sort(key=lambda t: str(t[0].get('kickoff_utc') or ''))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--hours', type=int, default=24)
    ap.add_argument('--pause', type=float, default=0.4)
    a = ap.parse_args(argv)

    with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
        centre = json.load(fh)
    todo = targets(centre, a.hours)
    if a.limit:
        todo = todo[:a.limit]
    print('rows with a page of their own and a gap: %d (next %dh)' % (len(todo), a.hours))

    reads, failed = {}, []
    for rec, url in todo:
        key = str(rec.get('match_key') or '')
        at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        try:
            text = _text(_get(url))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as e:
            failed.append({'match_key': key, 'source_url': url, 'error': str(e)[:120], 'read_at_utc': at})
            continue
        referee, stadium, latin = read_page(text)
        row = {'match_key': key, 'source_url': url, 'read_at_utc': at}
        if referee and ARABIC.search(referee):
            row['referee_ar'] = referee
        elif latin:
            row['referee_latin'] = latin
        if stadium and ARABIC.search(stadium):
            row['stadium_ar'] = stadium
        if 'referee_ar' not in row and 'referee_latin' not in row:
            row['referee_carried_nothing'] = True
        if 'stadium_ar' not in row:
            row['stadium_carried_nothing'] = True
        reads[key] = row
        if a.pause:
            time.sleep(a.pause)

    doc = {
        'schema': SCHEMA,
        'note': ('The referee and the stadium each fixture\'s own page states, read from the `candidate_url` on the '
                 'row itself. A row with `referee_ar` is a name the page printed; `referee_carried_nothing` is a page '
                 'that was read and states no referee; a fixture under `failed` is a page nobody could reach. '
                 'Nothing here is transliterated.'),
        'source': 'the candidate_url each row carries',
        'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'counts': {'looked_at': len(todo), 'read': len(reads), 'failed': len(failed),
                   'referee_named': sum(1 for r in reads.values() if r.get('referee_ar')),
                   'referee_latin_only': sum(1 for r in reads.values() if r.get('referee_latin')),
                   'referee_carried_nothing': sum(1 for r in reads.values() if r.get('referee_carried_nothing')),
                   'stadium_named': sum(1 for r in reads.values() if r.get('stadium_ar'))},
        'reads': reads,
        'failed': failed,
    }
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('read %d of %d · referee named %d · latin only %d · carried nothing %d · failed %d'
          % (len(reads), len(todo), doc['counts']['referee_named'], doc['counts']['referee_latin_only'],
             doc['counts']['referee_carried_nothing'], len(failed)))
    print('wrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

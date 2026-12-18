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
        # a row with a name but no source behind it is still a row this lane has work for: the name is right and
        # the attribution is missing, and only a page read can put one there.
        # a name is settled only when the page it is attributed to IS the page this lane would read. A name
        # attributed to some other page - or to none - is still work: the value may be right and the attribution
        # wrong, and only reading the row's own page can say which.
        prov = rec.get('referee_ar_provenance') or {}
        host = re.sub(r'^https?://([^/]+).*$', r'\1', str(url))
        attributed_here = (str(prov.get('source_url') or '').strip() == str(url).strip()
                           and str(prov.get('source') or '').strip() in host)
        if str(rec.get('referee_ar') or '').strip() and attributed_here:
            continue
        out.append((rec, url))
    out.sort(key=lambda t: str(t[0].get('kickoff_utc') or ''))
    return out


def _kickoff(match_key):
    """The kickoff a match key names, as a naive UTC-ish datetime, or None when the key does not carry one."""
    import datetime as _dt
    try:
        d, t = str(match_key).split('|')[:2]
        return _dt.datetime.strptime(d + ' ' + t, '%Y-%m-%d %H:%M')
    except (ValueError, AttributeError):
        return None


def carry_failed_forward(previous, attempted_keys, this_cycle, read_keys=(), now=None):
    """A row whose page was not tried this cycle stays failed, and says it was not tried.

    Owner 2026-12-18 (parent 06:31 EET): run 50220890995 rebuilt this file while ysscores answered 500 site-wide, so
    nine rows that main carried under `failed` - every one of them a fixture of the day - simply were not attempted.
    The rebuild wrote `failed: []`, and the content guard refused the push with "9 removal(s) that no `removed:` line
    declares". The nine had not been fixed; they had stopped being mentioned, which is the same shape as every other
    counter we fixed tonight.

    Owner 2026-12-18 (parent 08:26 EET): the same nine then left the file the other way - the next run read all nine
    successfully (`read 9 of 9 · failed 0`) and the guard refused that too, because nothing declared them. A row that
    was fixed is not a row that vanished, so it now STAYS: a page that answered this cycle turns its row into
    `state: read_ok` with `read_ok_at_utc`, and the row leaves only when its own kickoff is more than a day behind -
    the rule `data/quarantine.json` already uses, and the reason the guard's window list carries that file.
    """
    import datetime as _dt
    now = now or _dt.datetime.utcnow()
    seen = {str(r.get('match_key') or '') for r in this_cycle}
    kept = list(this_cycle)
    for row in previous or []:
        key = str(row.get('match_key') or '')
        if not key or key in seen:
            continue
        if key in read_keys:
            done = dict(row)
            done.pop('not_retried_this_cycle', None)
            done['state'] = 'read_ok'
            done['read_ok_at_utc'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
            kept.append(done)
            seen.add(key)
            continue
        if row.get('state') == 'read_ok':
            k = _kickoff(key)
            if k is not None and (now - k) > _dt.timedelta(hours=24):
                continue          # read long ago and its fixture is over: the record has served its purpose
            kept.append(dict(row))
            seen.add(key)
            continue
        if key in attempted_keys:
            continue              # it was tried again this cycle and failed; this_cycle carries the fresh row
        carried = dict(row)
        carried['last_attempt_at'] = row.get('read_at_utc') or row.get('last_attempt_at')
        carried['not_retried_this_cycle'] = True
        carried['state'] = row.get('state') or 'failed'
        kept.append(carried)
        seen.add(key)
    return kept


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--hours', type=int, default=24)
    ap.add_argument('--pause', type=float, default=1.2)
    ap.add_argument('--max-pages', type=int, default=40,
                    help='the page cap for one cycle: the source answers 429 when it is pushed')
    a = ap.parse_args(argv)

    with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as fh:
        centre = json.load(fh)
    todo = targets(centre, a.hours)
    if a.limit:
        todo = todo[:a.limit]
    capped = todo[a.max_pages:]
    todo = todo[:a.max_pages]
    print('rows with a page of their own and a gap: %d (next %dh)' % (len(todo), a.hours))

    previous_failed = []
    try:
        with open(OUT, encoding='utf-8') as fh:
            previous_failed = (json.load(fh) or {}).get('failed') or []
    except (OSError, ValueError):
        previous_failed = []
    reads, failed, attempted = {}, [], set()
    # 2026-12-14 24:00: the source answered 429 after ~25 pages in one pass. A lane that keeps knocking after a
    # refusal is a lane that gets the whole site closed to it, so three refusals in a row stop the pass and the
    # rest are recorded as not read this cycle rather than as "the page had nothing".
    consecutive_429 = 0
    for rec, url in todo:
        key = str(rec.get('match_key') or '')
        attempted.add(key)
        at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        try:
            text = _text(_get(url))
            consecutive_429 = 0
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as e:
            failed.append({'match_key': key, 'source_url': url, 'error': str(e)[:120], 'read_at_utc': at,
                           'state': 'failed'})
            if '429' in str(e):
                consecutive_429 += 1
                if consecutive_429 >= 3:
                    for rec2, url2 in todo[todo.index((rec, url)) + 1:]:
                        failed.append({'match_key': str(rec2.get('match_key') or ''), 'source_url': url2,
                                       'error': 'not read this cycle: the source refused three reads in a row',
                                       'read_at_utc': at, 'state': 'failed'})
                    break
                time.sleep(20)
            continue
        referee, stadium, latin = read_page(text)
        row = {'match_key': key, 'source': 'ysscores', 'source_url': url, 'read_at_utc': at}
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

    failed = carry_failed_forward(previous_failed, attempted, failed, read_keys=set(reads))
    doc = {
        'schema': SCHEMA,
        'note': ('The referee and the stadium each fixture\'s own page states, read from the `candidate_url` on the '
                 'row itself. A row with `referee_ar` is a name the page printed; `referee_carried_nothing` is a page '
                 'that was read and states no referee; a fixture under `failed` is a page nobody could reach. '
                 'Nothing here is transliterated.'),
        'source': 'the candidate_url each row carries',
        'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'counts': {'looked_at': len(todo) + len(capped), 'read': len(reads), 'failed': len(failed),
                   'capped_out': len(capped), 'max_pages': a.max_pages,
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

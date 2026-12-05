#!/usr/bin/env python3
"""Refresh ONLY commentator_ar (match_live.json rows, match_center.json matches). channel_ar is owned by the channels worker:
it is read and reported as a discrepancy in commentator_run.json, never written.

Source: the ysscores match page (static HTML, 'القناة' and 'المعلق' info items), same etiquette as live_job.py:
honest UA, ONE GET per page, 62 s apart, stop at once on 403/429. Nothing is guessed: a field the page does not
print is left exactly as it was (never nulled). Scores/status are owned by the scores worker and are not touched.
Usage: commentator_job.py [--max-pages N] [--pause SECONDS] [--now ISO] [--back-hours 3] [--ahead-hours 30]
"""
import argparse, datetime as dt, json, os, re, sys, time, html, urllib.parse, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
T = lambda s: html.unescape(re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', s))).strip()


class Stop(Exception):
    pass


def get(u):
    u = urllib.parse.quote(u, safe=":/?#[]@!$&'()*+,;=%")
    try:
        return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=20).read().decode('utf8')
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Stop('%s %s' % (e.code, u))
        return None
    except (urllib.error.URLError, OSError):
        return None


def parse(h):
    """-> (channel, commentator) as printed, None when absent."""
    def item(title):
        m = re.search(r'<div class="title">%s</div>\s*<div class="content">((?:(?!<div class="title">).)*?)</div>' % title, h, re.S)
        return (T(m.group(1)) or None) if m else None
    ch = item('القناة')
    co = item('المعلق')
    if co:
        co = re.sub(r'\s*,\s*', ' / ', co)
    return ch, co


def load(p):
    with open(os.path.join(ROOT, p), encoding='utf8') as f:
        return json.load(f)


def dump(p, o):
    with open(os.path.join(ROOT, p), 'w', encoding='utf8') as f:
        json.dump(o, f, ensure_ascii=False, indent=1)


def pt(s):
    return dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)


def main(argv=None, fetch=get, sleep=time.sleep):
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=40)
    ap.add_argument('--pause', type=float, default=62)
    ap.add_argument('--now')
    ap.add_argument('--back-hours', type=float, default=3)
    ap.add_argument('--ahead-hours', type=float, default=30)
    a = ap.parse_args(argv)
    now = pt(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    live = load('match_live.json')
    center = load('match_center.json')
    cmap = {m['match_key']: m for m in center.get('matches', [])}
    todo = []
    for r in live['rows']:
        if not r.get('source_url') or r.get('status') in ('postponed', 'cancelled'):
            continue
        k = pt(r['kickoff_utc'])
        if now - dt.timedelta(hours=a.back_hours) <= k <= now + dt.timedelta(hours=a.ahead_hours):
            todo.append((abs((k - now).total_seconds()), r))
    todo.sort(key=lambda x: x[0])
    log, seen, changed, pages = [], [], 0, 0
    stopped = None
    for _, r in todo[:a.max_pages]:
        if pages:
            sleep(a.pause)
        try:
            h = fetch(r['source_url'])
        except Stop as e:
            stopped = str(e)
            break
        pages += 1
        if not h:
            continue
        ch, co = parse(h)
        if ch and r.get('channel_ar') and r.get('channel_ar') != ch:
            seen.append({'match_key': r['match_key'], 'file_channel': r.get('channel_ar'), 'page_channel': ch})
        for tgt in (r, cmap.get(r['match_key'])):
            if tgt is None:
                continue
            for key, val in (('commentator_ar', co),):
                if val and tgt.get(key) != val:
                    log.append({'match_key': r['match_key'], 'field': key, 'old': tgt.get(key), 'new': val})
                    tgt[key] = val
                    changed += 1
    stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    if changed:
        live['commentators_checked_at'] = stamp
        center['commentators_checked_at'] = stamp
        dump('match_live.json', live)
        dump('match_center.json', center)
    json.dump({'run_at': stamp, 'pages_fetched': pages, 'candidates': len(todo),
                                  'fields_changed': changed, 'stopped': stopped, 'changes': log, 'channel_discrepancies_not_written': seen}, open(os.environ.get('COMMENTATOR_REPORT', '/tmp/commentator_run.json'), 'w'), ensure_ascii=False, indent=1)
    print('pages=%d candidates=%d changed=%d stopped=%s' % (pages, len(todo), changed, stopped))
    return 0


if __name__ == '__main__':
    sys.exit(main())

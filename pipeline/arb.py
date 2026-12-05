import re, json, os, urllib.request, html, datetime as dt, sys
HERE = os.path.dirname(os.path.abspath(__file__))

UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
AMP = chr(38)


# A challenge page or a page with no fixture rows must raise, not return n=0: cycle_all treats a zero
# exit as success, so an empty ak_days.json would replace the last good one and the second source would
# go dark without a word. arbkoora served exactly that (Cloudflare "Just a moment", 5301 bytes) at
# 01:20 Cairo while a GitHub runner was getting the real 1.8 MB page.
CHALLENGE = ('Just a moment', 'challenges.cloudflare.com', 'cf-browser-verification', '<title>Access denied')


def is_challenge(h):
    return any(c in h for c in CHALLENGE)


def page(date):
    u = 'https://www.arbkoora.com/default.aspx?region=-1' + AMP + 'area=0' + AMP + 'd=' + date
    h = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=25).read().decode('utf8', 'ignore')
    if is_challenge(h):
        raise RuntimeError('arbkoora %s: challenge page (%d bytes)' % (date, len(h)))
    now = dt.datetime.utcnow().isoformat() + 'Z'
    out = []
    comp = None
    for m in re.finditer(r'<a class="mleague"[^>]*>(.*?)</a>|<a class="mlive" href="([^"]*m=(\d+))">(.*?)</a>', h, re.S):
        if m.group(1) is not None:
            comp = html.unescape(re.sub('<[^>]+>', '', m.group(1))).strip()
        else:
            body = m.group(4)
            teams = [html.unescape(re.sub('<[^>]+>', '', t)).strip() for t in re.findall(r'<span class="mteam">(.*?)</span>', body, re.S)]
            ko = re.search(r'class="mkick"[^>]*>([^<]*)<', body)
            st = re.search(r'<small[^>]*>([^<]*)<', body)
            if len(teams) >= 2:
                out.append(dict(comp=comp, home=teams[0], away=teams[1],
                                utc_time=ko.group(1).strip() if ko else None,
                                status=html.unescape(st.group(1)).strip() if st else None,
                                match_id=m.group(3), url='https://www.arbkoora.com' + m.group(2)))
    if not out:
        raise RuntimeError('arbkoora %s: page parsed to 0 fixture rows (%d bytes)' % (date, len(h)))
    return dict(date=date, read_at_utc=now, url=u, n=len(out), matches=out)


if __name__ == '__main__':
    dates = sys.argv[1:] or [dt.datetime.utcnow().strftime('%Y-%m-%d')]
    try:
        res = [page(d) for d in dates]
    except Exception as e:
        # write nothing: cycle_all keeps the previous ak_days.json and prints SOURCE FAILED
        print('ARBKOORA FAILED', repr(e))
        raise SystemExit(1)
    json.dump(res, open(os.path.join(HERE, 'ak_days.json'), 'w'), ensure_ascii=False, indent=1)
    for r in res:
        print(r['date'], r['read_at_utc'], 'rows', r['n'])

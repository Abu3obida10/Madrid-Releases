"""Fixtures the centre does not carry: resolve their ysscores page from the team page and read it.

Owner 2026-12-13: `match_channels.json` carries 10 future Egyptian fixtures that `match_center.json` does not carry
at all (second/third-division clubs: الداخلية، الكهرباء، كفر الزيات، فاركو، تيم، بلدية المحلة، المنصورة، مسار،
الترسانة، وي). The channels lane keys off the centre, so it never saw them and their page was never read. This
script takes the fixtures by key, finds the page from the team ids the key already carries, and reads the page for
channels and commentator. Nothing is guessed: the anchor has to name both team ids.
"""
import json, os, re, subprocess, hashlib, html, datetime, sys

UA = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124'
OUT = '/downloads/pipeline/feed/outside_centre_reads.json'
KEYS = [
    '2026-12-17|12:30|ys:289696|ys:1229450',
    '2026-12-17|12:30|ys:316480|ys:316465',
    '2026-12-17|12:30|ys:316492|ys:178270',
    '2026-12-17|12:30|ys:581345|ys:316494',
    '2026-12-17|12:30|ys:1702513|ys:101767',
    '2026-12-18|12:30|ys:101764|ys:316469',
    '2026-12-18|12:30|ys:178269|ys:1413128',
    '2026-12-18|12:30|ys:1786755|ys:316468',
    '2026-12-18|12:30|ys:101751|ys:101746',
    '2026-12-18|12:30|ys:101765|ys:2097026',
]


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def get(url):
    f = '/tmp/ysread/' + hashlib.md5(url.encode()).hexdigest()[:10] + '.html'
    os.makedirs('/tmp/ysread', exist_ok=True)
    r = subprocess.run(['curl', '-sL', '-o', f, '-w', '%{http_code}', '--max-time', '30', '-A', UA, url],
                       capture_output=True, text=True)
    if r.stdout.strip() != '200':
        return None, r.stdout.strip()
    return open(f, encoding='utf-8', errors='replace').read(), '200'


def anchors(h):
    out = []
    for m in re.finditer(r'<a\s+href="(https://www\.ysscores\.com/ar/match/(\d+)[^"]*)"([^>]*)>', h):
        attrs = m.group(3)
        hl = re.search(r'home_link="([^"]*)"', attrs)
        al = re.search(r'away_link="([^"]*)"', attrs)
        hid = re.search(r'/team/(\d+)', hl.group(1)) if hl else None
        aid = re.search(r'/team/(\d+)', al.group(1)) if al else None
        hn = re.search(r'home_name="([^"]*)"', attrs)
        an = re.search(r'away_name="([^"]*)"', attrs)
        out.append({'url': m.group(1), 'id': m.group(2),
                    'home_id': hid.group(1) if hid else None, 'away_id': aid.group(1) if aid else None,
                    'home': html.unescape(hn.group(1)) if hn else None,
                    'away': html.unescape(an.group(1)) if an else None})
    return out


def read_page(path):
    h = open(path, encoding='utf-8', errors='replace').read()
    chans = [html.unescape(re.sub(r'<[^>]+>', '', x.group(2))).strip()
             for x in re.finditer(r'class="channel_info"[^>]*channel_id="(\d+)"[^>]*>(.*?)</a>', h, flags=re.S)]
    m = re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>', h, flags=re.S)
    com = html.unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip() if m else None
    return [c for c in chans if c], com


def main():
    out = {}
    for key in KEYS:
        ids = [p.split(':')[1] for p in key.split('|')[2:] if p.startswith('ys:')]
        want = set(ids)
        rec = {'match_key': key, 'read_at_utc': now(), 'team_pages': {}, 'match_id': None, 'url': None,
               'channels': [], 'commentator': None, 'state': None}
        for tid in ids:
            h, code = get('https://www.ysscores.com/ar/team/%s' % tid)
            rec['team_pages'][tid] = code
            if not h:
                continue
            for a in anchors(h):
                if a['home_id'] and a['away_id'] and {a['home_id'], a['away_id']} == want:
                    rec['match_id'] = a['id']
                    rec['url'] = 'https://www.ysscores.com/ar/match/%s' % a['id']
                    break
            if rec['match_id']:
                break
        if not rec['match_id']:
            rec['state'] = 'no_page_on_source'
            out[key] = rec
            continue
        h, code = get(rec['url'])
        if not h:
            rec['state'] = 'read_failed'
            rec['http'] = code
            out[key] = rec
            continue
        chans, com = read_page('/tmp/ysread/' + hashlib.md5(rec['url'].encode()).hexdigest()[:10] + '.html')
        rec['channels'] = chans
        rec['commentator'] = com
        rec['state'] = 'channel_on_page' if chans else 'no_channel_on_page'
        out[key] = rec
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, indent=1)
    import collections
    print(json.dumps({'fixtures': len(out), 'states': dict(collections.Counter(v['state'] for v in out.values())),
                      'with_channel': sum(1 for v in out.values() if v['channels'])}, ensure_ascii=False))
    for k, v in out.items():
        print(' ', k, v['state'], v['channels'][:3], v['commentator'], v['url'])


if __name__ == '__main__':
    main()

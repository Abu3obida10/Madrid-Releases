"""Fixtures that are in match_channels.json but not in match_center.json: resolve their page and read it.

Owner 2026-12-13 02:32: «الصفوف اللي في match_channels ومش في المركز لازم تتقرا برضه — ده يبقى مسار دائم».

The channels lane keys off the centre, so a fixture the centre does not carry was invisible to it: measured on
2026-12-13, 10 future Egyptian fixtures (second/third-division clubs) sat in match_channels with no page and no read.
This is the permanent path for that gap: every cycle it takes the fixtures match_channels carries and the centre
does not, finds each page from the team ids the key already holds (identity, never a name), reads it, and writes the
read into `channel_reads.json` in the same shape read_channels.py writes - so the builder needs no second code path.

Re-read policy, same clock as the rest of the lane: 4 h inside 48 h, 24 h outside it. A page that is not found is
recorded as `no_page_on_source` and not retried before the clock says so.
"""
import json, os, re, subprocess, hashlib, html, datetime

UA = 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124'
MC = '/tmp/feed/match_center.json'
MCH = '/tmp/feed/match_channels.json'
STATE = '/downloads/pipeline/feed/channel_reads.json'
LOG = '/downloads/pipeline/feed/outside_centre_log.json'
MAX_PER_RUN = 12


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def pk(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except Exception:
        return None


def get(url):
    f = '/tmp/ysread/' + hashlib.md5(url.encode()).hexdigest()[:10] + '.html'
    os.makedirs('/tmp/ysread', exist_ok=True)
    r = subprocess.run(['curl', '-sL', '-o', f, '-w', '%{http_code}', '--max-time', '30', '-A', UA, url],
                       capture_output=True, text=True)
    if r.stdout.strip() != '200':
        return None, r.stdout.strip()
    return f, '200'


def anchors(path):
    h = open(path, encoding='utf-8', errors='replace').read()
    out = []
    for m in re.finditer(r'<a\s+href="(https://www\.ysscores\.com/ar/match/(\d+)[^"]*)"([^>]*)>', h):
        attrs = m.group(3)
        hl = re.search(r'home_link="([^"]*)"', attrs)
        al = re.search(r'away_link="([^"]*)"', attrs)
        hid = re.search(r'/team/(\d+)', hl.group(1)) if hl else None
        aid = re.search(r'/team/(\d+)', al.group(1)) if al else None
        out.append({'id': m.group(2), 'home_id': hid.group(1) if hid else None,
                    'away_id': aid.group(1) if aid else None})
    return out


def read_page(path):
    h = open(path, encoding='utf-8', errors='replace').read()
    chans = [html.unescape(re.sub(r'<[^>]+>', '', x.group(2))).strip()
             for x in re.finditer(r'class="channel_info"[^>]*channel_id="(\d+)"[^>]*>(.*?)</a>', h, flags=re.S)]
    m = re.search(r'<div class="title">المعلق</div>\s*<div class="content">(.*?)</div>', h, flags=re.S)
    com = html.unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip() if m else None
    return [c for c in chans if c], com


def due(state, key, hours_to):
    last = (state.get(key) or {}).get('read_at_utc')
    if not last:
        return True
    age = (now() - pk(last)).total_seconds() / 3600
    return age >= (4 if hours_to <= 48 else 24)


def main():
    centre = {m['match_key'] for m in json.load(open(MC, encoding='utf-8'))['matches']}
    rows = json.load(open(MCH, encoding='utf-8')).get('matches') or []
    state = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    t = now()
    todo = []
    for r in rows:
        k = r.get('match_key')
        ko = pk(r.get('kickoff_utc'))
        if not k or not ko or ko <= t or k in centre:
            continue
        hours = (ko - t).total_seconds() / 3600
        if due(state, k, hours):
            todo.append((k, hours, r))
    todo.sort(key=lambda x: x[1])
    read = found = withch = 0
    for k, hours, r in todo[:MAX_PER_RUN]:
        ids = [p.split(':')[1] for p in k.split('|')[2:] if p.startswith('ys:')]
        want = set(ids)
        url = None
        for tid in ids:
            f, code = get('https://www.ysscores.com/ar/team/%s' % tid)
            if not f:
                continue
            for a in anchors(f):
                if a['home_id'] and a['away_id'] and {a['home_id'], a['away_id']} == want:
                    url = 'https://www.ysscores.com/ar/match/%s' % a['id']
                    break
            if url:
                break
        if not url:
            state[k] = {'url': None, 'read_at_utc': now().strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'http': None, 'result': 'no_page_on_source', 'channels': [], 'commentator': None,
                        'why': 'no ysscores anchor names both team ids'}
            found += 1
            continue
        f, code = get(url)
        if not f:
            state[k] = {'url': url, 'read_at_utc': now().strftime('%Y-%m-%dT%H:%M:%SZ'), 'http': code,
                        'result': 'read_failed', 'channels': [], 'commentator': None}
            continue
        chans, com = read_page(f)
        state[k] = {'url': url, 'read_at_utc': now().strftime('%Y-%m-%dT%H:%M:%SZ'), 'http': code,
                    'channels': chans, 'commentator': com,
                    'result': 'channel_on_page' if chans else 'no_channel_on_page',
                    'outside_centre': True}
        read += 1
        if chans:
            withch += 1
    json.dump(state, open(STATE, 'w'), ensure_ascii=False, indent=1)
    log = {'read_at_utc': now().strftime('%Y-%m-%dT%H:%M:%SZ'),
           'rule': 'fixtures in match_channels.json and not in match_center.json, read from the ysscores page found '
                   'by team id; 4 h inside 48 h, 24 h outside',
           'rows_in_match_channels': len(rows), 'rows_not_in_centre_upcoming': len(todo),
           'due_this_run': min(len(todo), MAX_PER_RUN), 'pages_read': read, 'no_page_on_source': found,
           'with_channel': withch}
    json.dump(log, open(LOG, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(log, ensure_ascii=False))


if __name__ == '__main__':
    main()

"""Read the Egyptian in-scope fixtures that still have no carrier, right now, instead of waiting for the rotation.

2026-12-13 (parent 04:35Z): «أول لفة بعد ما الـ٣٨ يتقروا، قوللي كام واحد لقى قناة.» The rotation walks fixtures by
kickoff, so the 22 Dec rows would wait behind today's. This reads exactly those rows with the same fetch, the same
parser and the same politeness as read_channels.py - no new source, no new rule.
"""
import importlib.util, json, hashlib, os, subprocess, time

spec = importlib.util.spec_from_file_location('rc', '/downloads/pipeline/read_channels.py')
rc = importlib.util.module_from_spec(spec); spec.loader.exec_module(rc)

mch = [m for m in json.load(open('/tmp/feed/match_channels.json'))['matches']
       if 'المصري' in str(m.get('competition') or '')]
centre = {m['match_key'] for m in json.load(open('/tmp/feed/match_center.json'))['matches']}
state = json.load(open(rc.STATE))
feed = {r['match_key']: r for r in json.load(open('/downloads/channels_freq_feed.json'))['matches']}
keys = [m['match_key'] for m in mch if m['match_key'] in centre
        and (feed.get(m['match_key']) or {}).get('channel_absent', {}).get('reason') == 'not_announced_yet']
by = {m['match_key']: m for m in json.load(open('/tmp/feed/match_center.json'))['matches']}
os.makedirs('/tmp/ysread', exist_ok=True)
got = 0; done = 0; fails = 0
import datetime
cutoff = (rc.now() - datetime.timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M:%SZ')
for k in keys:
    if (state.get(k) or {}).get('read_at_utc', '') >= cutoff:
        continue
    m = by[k]; u = rc.urls_for(m) or (state.get(k) or {}).get('url')
    if not u:
        continue
    f = '/tmp/ysread/' + hashlib.md5(u.encode()).hexdigest()[:10] + '.html'
    code = ''
    for _ in range(2):
        r = subprocess.run(['curl', '-sL', '-o', f, '-w', '%{http_code}', '--max-time', '40',
                            '-A', 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124', u], capture_output=True, text=True)
        code = r.stdout.strip()
        if code == '200':
            break
        time.sleep(4)
    if code != '200':
        state[k] = {'url': u, 'read_at_utc': rc.now().strftime('%Y-%m-%dT%H:%M:%SZ'), 'http': code, 'result': 'read_failed'}
        fails += 1
    else:
        chans, com = rc.parse(f)
        state[k] = {'url': u, 'read_at_utc': rc.now().strftime('%Y-%m-%dT%H:%M:%SZ'), 'http': code,
                    'channels': chans, 'commentator': com,
                    'result': 'channel_on_page' if chans else 'no_channel_on_page'}
        if chans:
            got += 1
    done += 1
    if done % 5 == 0:
        json.dump(state, open(rc.STATE, 'w'), ensure_ascii=False, indent=1)
    time.sleep(1.2)
json.dump(state, open(rc.STATE, 'w'), ensure_ascii=False, indent=1)
print(json.dumps({'targets': len(keys), 'read': done, 'with_channel': got, 'failed': fails}, ensure_ascii=False))

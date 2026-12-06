import json, collections

mc = json.load(open('match_center.json', encoding='utf-8'))['matches']
dates = collections.Counter(m['match_key'][:10] for m in mc)
print('match_center dates (last 8):', sorted(dates.items())[-8:])
print('rows on 12-08/12-09:', {d: dates.get(d, 0) for d in ('2026-12-08', '2026-12-09', '2026-12-07')})

live = {m['match_key']: m for m in json.load(open('/tmp/live_center.json', encoding='utf-8'))['matches']}

chs = json.load(open('match_channels.json', encoding='utf-8'))['matches']
print('channels rows', len(chs))
disp = [r for r in chs if r.get('channel_disputed') or r.get('commentator_variants')]
print('rows with variants/disputed:', len(disp))
for r in disp[:8]:
    k = r['match_key']
    l = live.get(k) or {}
    print(' ', k, '| ours:', json.dumps(r.get('pairs'), ensure_ascii=False)[:200], '| live:', l.get('channel_ar'), '/', l.get('commentator_ar'))

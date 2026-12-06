import json

km = json.load(open('kickoff_map.json', encoding='utf-8'))
print('km keys', list(km)[:12])
rows = km.get('rows') or km.get('matches') or []
print('km rows', len(rows))
def s(o):
    return json.dumps(o, ensure_ascii=False)

# fixtures on 2026-12-08 and 12-09 in kickoff map
for r in rows:
    if str(r.get('date')) in ('2026-12-08', '2026-12-09'):
        print('KM', s(r)[:260])

print('--- single_source_rows 12-08/12-09')
for r in km.get('single_source_rows') or []:
    if str(r.get('date')) in ('2026-12-08', '2026-12-09'):
        print('SS', s(r)[:200])

mc = json.load(open('match_center.json', encoding='utf-8'))['matches']
print('--- match_center rows 12-08/12-09:', sum(1 for m in mc if m['match_key'].startswith(('2026-12-08', '2026-12-09'))))
for m in mc:
    if m['match_key'].startswith(('2026-12-08', '2026-12-09')):
        print('MC', m['match_key'], '|', m.get('home_ar'), 'x', m.get('away_ar'), '|', m.get('channel_ar'), '|', m.get('commentator_ar'), '|ref', m.get('referee_ar'))

print('--- channel_merge_log disputed rows')
log = json.load(open('channel_merge_log.json', encoding='utf-8'))
print('log keys', list(log))
for k in log:
    if isinstance(log[k], list):
        print(k, len(log[k]))

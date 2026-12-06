import json

def s(o):
    return json.dumps(o, ensure_ascii=False)

def get_matches(path, *cands):
    d = json.load(open(path, encoding='utf-8'))
    if isinstance(d, list):
        return d
    for c in cands + ('matches', 'rows', 'fixtures', 'cards', 'map'):
        v = d.get(c)
        if isinstance(v, list):
            return v
        if isinstance(v, dict):
            return list(v.values())
    return []

for path in ('match_channels.json', 'match_live.json', 'match_center.json'):
    rows = get_matches(path)
    print('==', path, 'rows', len(rows))
    for r in rows:
        b = s(r)
        if ('بايرن' in b and 'سلافيا' in b) or ('برشلونة' in b and 'مانشستر سيتي' in b):
            print('  ', s(r)[:600])

print('== channel_merge_log')
log = json.load(open('channel_merge_log.json', encoding='utf-8'))
for k, v in log.items():
    print(' ', k, type(v).__name__, (len(v) if isinstance(v, (list, dict)) else v))

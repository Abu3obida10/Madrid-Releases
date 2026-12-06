import json

def walk(o, path=''):
    if isinstance(o, dict):
        yield path, o
        for k, v in o.items():
            yield from walk(v, path + '/' + str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, path + '[%d]' % i)

files = ['ys_cards.json', 'match_live.json', 'match_satellite_verified.json',
         'ds_history.json', 'kickoff_map.json', 'match_channels.json', 'match_center.json']
for f in files:
    try:
        d = json.load(open(f, encoding='utf-8'))
    except Exception as e:
        print(f, 'ERR', e)
        continue
    hits = []
    for p, o in walk(d):
        s = json.dumps(o, ensure_ascii=False)
        if ('سلافيا' in s and 'بايرن' in s) or ('برشلونة' in s and 'مانشستر سيتي' in s):
            hits.append((p, o))
    print('==', f, 'hits', len(hits))
    for p, o in hits[:2]:
        print('  ', p, json.dumps(o, ensure_ascii=False)[:500])

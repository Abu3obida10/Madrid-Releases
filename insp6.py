import json, urllib.request

def walk(o, path=''):
    if isinstance(o, dict):
        yield path, o
        for k, v in o.items():
            yield from walk(v, path + '/' + str(k))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, path + '[%d]' % i)

def hits(doc, needles):
    out = []
    for p, o in walk(doc):
        s = json.dumps(o, ensure_ascii=False)
        if any(n in s for n in needles) and ('channel' in s or 'قناة' in s or 'commentator' in s):
            out.append((p, s))
    return out

for f in ('ys_cards.json', 'match_live.json', 'match_center.json'):
    d = json.load(open(f, encoding='utf-8'))
    for n in ('الخوذيري', 'حفيظ دراجي', 'كيكاتشيشفيلي'):
        h = hits(d, (n,))
        print('==', f, n, len(h))
        for p, s in h[:2]:
            print('   ', p, s[:500])

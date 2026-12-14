import re, html, json, sys

def clean(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s)).strip()

def parse_livefeed(path):
    h = open(path, encoding='utf-8', errors='replace').read()
    # competition sections: split on data-league-title
    out = []
    # find each match block: data-full-channels attr is on the modal button inside the match card
    # iterate over cards by splitting on '<article'
    cards = re.split(r'<article', h)[1:]
    for c in cards:
        comp = None
        teams = re.findall(r'data-i18n-en="([^"]*)" data-i18n-ar="([^"]*)"', c)
        t = re.search(r'<div class="sch-time">([^<]*)</div>', c)
        # competition: nearest preceding league title is outside the article; handled by caller order
        chans = []
        m = re.search(r'data-full-channels="([^"]*)"', c)
        if m:
            inner = html.unescape(m.group(1)).replace('\\"', '"')
            # group label (Local / etc) sections
            for grp in re.split(r'<section class="sch-sat-block', inner):
                lab = re.search(r'sch-sat-group-label">(.*?)<', grp)
                group = clean(lab.group(1)) if lab else None
                for row in grp.split('<div class="sch-ch-row">')[1:]:
                    nm = re.search(r'<div class="sch-ch-name"><strong>(.*?)</strong>', row)
                    if not nm:
                        continue
                    cm = re.search(r'<div class="sch-ch-commentator">(.*?)</div>', row)
                    sat = re.search(r'<div class="sch-ch-sat-name">(.*?)</div>', row)
                    tp = re.search(r'<span class="sch-ch-tp">(.*?)</span>', row)
                    onl = 'sch-ch-online' in row
                    chans.append({
                        'channel': clean(nm.group(1)),
                        'commentator': clean(cm.group(1)) if cm else None,
                        'satellite_label': clean(sat.group(1)) if sat else None,
                        'tp': clean(tp.group(1)) if tp else None,
                        'online': onl,
                        'group': group,
                    })
        out.append({
            'teams': [{'en': a, 'ar': b} for a, b in teams[:2]],
            'time': t.group(1) if t else None,
            'channels': chans,
        })
    # competition titles in document order with their positions, to attach to cards
    titles = [(m.start(), m.group(1)) for m in re.finditer(r'data-league-title="([^"]*)"', h)]
    pos = [m.start() for m in re.finditer(r'<article', h)]
    for card, p in zip(out, pos):
        comp = None
        for tp_, name in titles:
            if tp_ < p:
                comp = name
        card['competition'] = comp
    return out

if __name__ == '__main__':
    data = parse_livefeed(sys.argv[1])
    print(json.dumps(data, ensure_ascii=False, indent=1))

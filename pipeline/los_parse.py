"""Turn the liveonsat 2day page's innerText into segments.

The page is a flat text dump: a competition line, then a `Home v Away` line, then `ST: HH:MM`, then one
channel per line indented with a non-breaking space. Nothing is invented: a segment exists only when a
`Home v Away` line was seen, and a channel is attached only to the segment above it.
"""
import json, re, sys, datetime

def parse(text):
    segs = []
    cur = None
    section = None
    started = False
    for raw in text.split('\n'):
        line = raw.replace('\u00a0', ' ').strip()
        if not line:
            continue
        if not started:
            if line == 'Football':
                started = True
            continue
        m = re.match(r'^(.+?)\s+v\s+(.+)$', line)
        if m and len(line) < 120:
            cur = {'home': m.group(1).strip(), 'away': m.group(2).strip(), 'st': None,
                   'section': section, 'channels': []}
            segs.append(cur)
            continue
        if line.upper().startswith('ST:'):
            if cur is not None:
                cur['st'] = line[3:].strip()
            continue
        if raw.startswith('\u00a0') or raw.startswith(' \u00a0') or raw.startswith('\t'):
            if cur is not None:
                ch = line.strip('\t ').strip()
                if ch:
                    cur['channels'].append(ch)
            continue
        # a competition line: no ` v `, not a channel, not a date row
        section = line

    out = [s for s in segs if s['home'] and s['away']]
    return out

if __name__ == '__main__':
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else '/tmp/feed/liveonsat_segments.json'
    text = json.load(open(src))['content'] if src.endswith('.json') else open(src, encoding='utf-8', errors='replace').read()
    segs = parse(text)
    doc = {'read_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'url': 'https://liveonsat.com/2day.php', 'segments': segs}
    json.dump(doc, open(dst, 'w'), ensure_ascii=False, indent=1)
    print('segments', len(segs), 'with channels', sum(1 for s in segs if s['channels']))

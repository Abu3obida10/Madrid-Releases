import json, re, html, sys, unicodedata, datetime, subprocess, os

UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
LF_URL = 'https://live-feed.net/tv-guide'
YS_READ_AT = None

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

SURR = re.compile('[\ud800-\udfff]')
UESC = re.compile(r'\\u([0-9a-fA-F]{4})')

def clean(s):
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).strip()
    s = UESC.sub(lambda m: chr(int(m.group(1), 16)), s)
    s = s.replace('\U0001f3a4', '').strip()
    return SURR.sub('', re.sub(r'\s+', ' ', s)).strip()

LIT_U = re.compile(r'\\u([0-9a-fA-F]{4})')

def unesc(s):
    # only expand literal backslash-u escapes; never re-decode real UTF-8 text
    if not s:
        return s
    if '\\u' in s:
        s = LIT_U.sub(lambda m: chr(int(m.group(1), 16)), s)
    return SURR.sub('', s)

def norm_lat(s):
    if not s: return ''
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^a-z0-9]+', '', s)
    m = re.match(r'^(.*?)(\d+)$', s)
    if m:
        base, num = m.group(1), m.group(2)
    else:
        base, num = s, ''
    base = base.replace('sports', 'sport').replace('sport', 'sport')
    return base + '|' + num

def norm_ar(s):
    if not s: return ''
    s = unicodedata.normalize('NFKC', s)
    s = re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]', '', s)
    s = s.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
    s = re.sub(r'[^\w\u0621-\u064a]+', '', s)
    return s.lower()

def parse_livefeed(h):
    out = []
    cards = re.split(r'<article', h)[1:]
    pos = [m.start() for m in re.finditer(r'<article', h)]
    titles = [(m.start(), m.group(1)) for m in re.finditer(r'data-league-title="([^"]*)"', h)]
    for c, p in zip(cards, pos):
        comp = None
        for tp_, name in titles:
            if tp_ < p: comp = name
        teams = re.findall(r'data-i18n-en="([^"]*)" data-i18n-ar="([^"]*)"', c)
        t = re.search(r'<div class="sch-time">([^<]*)</div>', c)
        chans = []
        m = re.search(r'data-full-channels="([^"]*)"', c)
        if m:
            inner = html.unescape(m.group(1)).replace('\\"', '"')
            for grp in re.split(r'<section class="sch-sat-block', inner):
                lab = re.search(r'sch-sat-group-label">(.*?)<', grp)
                group = clean(lab.group(1)) if lab else None
                for row in grp.split('<div class="sch-ch-row">')[1:]:
                    nm = re.search(r'<div class="sch-ch-name"><strong>(.*?)</strong>', row)
                    if not nm: continue
                    cm = re.search(r'<div class="sch-ch-commentator">(.*?)</div>', row)
                    sat = re.search(r'<div class="sch-ch-sat-name">(.*?)</div>', row)
                    tp = re.search(r'<span class="sch-ch-tp">(.*?)</span>', row)
                    satname = clean(sat.group(1)) if sat else None
                    if not satname and group and re.search(r'\d+\.\d+[EW]', group or ''):
                        satname = group
                    ctry = re.search(r'sch-row-icon-country"><img[^>]*title="([^"]*)"', row)
                    chans.append({'channel': clean(nm.group(1)),
                                  'country': ctry.group(1) if ctry else None,
                                  'commentator': (unesc(clean(cm.group(1))) or None) if cm else None,
                                  'satellite': satname,
                                  'tp': clean(tp.group(1)) if tp else None,
                                  'online': 'sch-ch-online' in row, 'group': group})
        out.append({'competition': comp,
                    'home_en': teams[0][0] if teams else None,
                    'home_ar': teams[0][1] if len(teams) > 0 else None,
                    'away_en': teams[1][0] if len(teams) > 1 else None,
                    'away_ar': teams[1][1] if len(teams) > 1 else None,
                    'time': t.group(1) if t else None, 'channels': chans})
    return out

def parse_tp(tp):
    if not tp: return None
    m = re.match(r'\s*([\d\.]+)\s*([HV])\s*(\d+)', tp)
    if not m: return None
    f = float(m.group(1))
    return {'frequency_mhz': int(f) if f == int(f) else f, 'polarity': m.group(2), 'symbol_rate': int(m.group(3))}

def parse_sat_label(lbl):
    if not lbl: return (None, None)
    m = re.search(r'(\d+\.\d+)\s*([EW])', lbl)
    pos = f'{m.group(1)}{m.group(2)}' if m else None
    name = re.sub(r'\s*\d+\.\d+\s*[EW]\s*$', '', lbl).strip()
    return (name or None, pos)

def fetch(url, path):
    subprocess.run(['curl', '-sS', '-L', '--max-time', '60', '-o', path, url], check=True)
    return open(path, encoding='utf-8', errors='replace').read()

BEIN_URL = 'https://www.bein.com/en/frequencies/'

def parse_bein_freqs(html_text):
    t = re.sub(r'<script.*?</script>', '', html_text, flags=re.S)
    t = re.sub(r'<style.*?</style>', '', t, flags=re.S)
    txt = re.sub(r'<[^>]+>', '\n', t)
    lines = [l.strip() for l in txt.split('\n') if l.strip()]
    out = []
    cur_sat, cur_pos = None, None
    i = 0
    while i < len(lines):
        l = lines[i]
        m = re.match(r"^(.+?)\s@\s(\d+\.\d+)°([EW])$", l)
        if m:
            cur_sat, cur_pos = m.group(1).strip(), f"{m.group(2)}{m.group(3)}"
            i += 1
            continue
        if l == 'Frequency MHz' and i + 11 < len(lines):
            try:
                freq = int(float(lines[i+1]))
                pol = 'H' if lines[i+3].lower().startswith('h') else 'V'
                sr = int(float(lines[i+5]))
                fec = lines[i+7]
                system = f"{lines[i+9]} {lines[i+11]}"
                out.append({'satellite': cur_sat, 'position': cur_pos, 'frequency_mhz': freq,
                            'polarity': pol, 'symbol_rate': sr, 'fec': fec, 'system': system})
                i += 12
                continue
            except Exception:
                pass
        i += 1
    return out

def main():
    read_at_lf = os.environ.get('LF_READ_AT') or now_utc()
    if os.path.exists('/tmp/feed/livefeed.json'):
        raw = json.load(open('/tmp/feed/livefeed.json'))
        st = raw.get('structured') or raw
        read_at_lf = st.get('read_at') or read_at_lf
        lf = []
        for c in st['matches']:
            chans = []
            for ch in c['channels']:
                nm = ch.get('channel') or ''
                satname = ch.get('satellite')
                grp = ch.get('group')
                if not satname and grp and re.search(r'\d+\.\d+[EW]', grp or ''):
                    satname = grp
                chans.append({'channel': clean(nm), 'country': None,
                              'commentator': unesc(clean(ch.get('commentator') or '')) or None,
                              'satellite': satname, 'tp': ch.get('tp'),
                              'online': bool(ch.get('online')), 'group': grp})
            lf.append({'competition': c.get('league_ar'),
                       'home_en': c['teams'][0]['en'], 'home_ar': c['teams'][0]['ar'],
                       'away_en': c['teams'][1]['en'], 'away_ar': c['teams'][1]['ar'],
                       'server_date': c.get('server_date'), 'server_time': c.get('server_time'),
                       'time': None, 'channels': chans})
    else:
        lf_html = open('/tmp/feed/livefeed_snapshot.html', encoding='utf-8', errors='replace').read()
        lf = parse_livefeed(lf_html)
    mc = json.load(open('/tmp/feed/match_center.json'))
    reg = json.load(open('/tmp/feed/channels_frequencies.json'))
    mch = json.load(open('/tmp/feed/match_channels.json'))
    ys = json.load(open('/tmp/feed/ys_channels.json')) if os.path.exists('/tmp/feed/ys_channels.json') else {}

    now = datetime.datetime.now(datetime.timezone.utc)
    end = now + datetime.timedelta(hours=48)
    def pk(s): return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
    started_cutoff = now - datetime.timedelta(hours=3)
    win = [m for m in mc['matches'] if m.get('kickoff_utc') and started_cutoff <= pk(m['kickoff_utc']) <= end]

    # registry index by normalised arabic name / id
    reg_idx = {}
    reg_lat = {}
    for c in reg['channels']:
        names = [c.get('channel_ar')] + (c.get('aliases_ar') or []) + [c.get('channel_id'), c.get('ledger_name')]
        for nm in names:
            if nm:
                reg_idx.setdefault(norm_ar(nm), c)
                reg_lat.setdefault(norm_lat(nm), c)
        reg_lat.setdefault(norm_lat(c['channel_id']), c)

    # live-feed channel -> satellite lines (witness for transponders)
    lf_lines = {}
    for card in lf:
        for ch in card['channels']:
            if ch['online'] or not ch['satellite']: continue
            sat, pos = parse_sat_label(ch['satellite'])
            tp = parse_tp(ch['tp'])
            if not tp: continue
            key = norm_ar(ch['channel'])
            lf_lines.setdefault(key, {'channel': ch['channel'], 'lines': []})
            line = {'satellite': sat, 'position': pos, **tp,
                    'witness': {'source': 'live-feed.net/tv-guide', 'url': LF_URL, 'read_at_utc': read_at_lf}}
            if line not in lf_lines[key]['lines']:
                lf_lines[key]['lines'].append(line)

    # match live-feed cards to fixtures: kickoff time (page is Saudi UTC+3) + team-name similarity
    import difflib

    def sim(x, y):
        if not x or not y: return 0.0
        if x == y: return 1.0
        if x.startswith(y) or y.startswith(x): return 0.9
        return difflib.SequenceMatcher(None, x, y).ratio()

    def card_utc(card):
        if card.get('server_date') and card.get('server_time'):
            try:
                dt = datetime.datetime.strptime(card['server_date'] + ' ' + card['server_time'], '%Y-%m-%d %H:%M')
                dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=3)))
                return dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')
            except Exception:
                pass
        t = card.get('time')
        if not t: return None
        m = re.match(r'(\d+):(\d+)\s*(AM|PM)', t)
        if not m: return None
        hh, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3)
        if ap == 'PM' and hh != 12: hh += 12
        if ap == 'AM' and hh == 12: hh = 0
        d = now.astimezone(datetime.timezone.utc)
        dt = datetime.datetime(d.year, d.month, d.day, hh, mm, tzinfo=datetime.timezone(datetime.timedelta(hours=3)))
        return dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M')

    def find_fixture(card):
        h, a = norm_ar(card['home_ar']), norm_ar(card['away_ar'])
        cu = card_utc(card)
        cands = [m for m in win if cu and m['kickoff_utc'][:16] == cu]
        if not cands:
            cands = win
        best, bs = None, 0.0
        for m in cands:
            sc = sim(h, norm_ar(m.get('home_ar'))) + sim(a, norm_ar(m.get('away_ar')))
            sc += 0.35 if (cu and m['kickoff_utc'][:16] == cu) else 0
            if sc > bs: best, bs = m, sc
        return best if bs >= 1.2 else None

    lf_by_match = {}
    for card in lf:
        m = find_fixture(card)
        if m: lf_by_match[m['match_key']] = card

    bein_ref = []
    try:
        bein_html = fetch(BEIN_URL, '/tmp/feed/bein_freq.html')
        bein_read_at = now_utc()
        bein_ref = parse_bein_freqs(bein_html)
    except Exception as e:
        bein_html, bein_read_at = '', None
        print('bein fetch failed:', e)

    kof_ref = []
    kof_read_at = None
    try:
        kof_url = 'https://en.kingofsat.net/freqs.php?pos=7W&standard=All&ordre=freq&filtre=no'
        if os.path.exists('/tmp/feed/kof_transponders.json'):
            kof_ref = json.load(open('/tmp/feed/kof_transponders.json'))
            kof_read_at = os.environ.get('KOF_READ_AT') or now_utc()
    except Exception as e:
        print('kof load failed:', e)

    sources_read = [
        {'url': LF_URL, 'read_at_utc': read_at_lf, 'what': 'TV guide: every match of the day with its channels, commentator, satellite, frequency, polarity, symbol rate'},
        {'url': 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/channels_frequencies.json', 'read_at_utc': reg.get('updated_at'), 'what': 'channel frequency registry (kingofsat ledger), second witness for tuning lines'},
        {'url': 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_center.json', 'read_at_utc': mc.get('updated_at'), 'what': 'fixture list for the 48h window'},
        {'url': 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_channels.json', 'read_at_utc': mch.get('updated_at'), 'what': 'stored channel rows per match'},
    ]
    if ys:
        sources_read.append({'url': 'https://www.ysscores.com/ar/match/<id>', 'read_at_utc': ys.get('_read_at'), 'what': 'match page channel field per fixture'})
    if kof_ref:
        sources_read.append({'url': 'https://en.kingofsat.net/freqs.php?pos=7W (and pos=8W, pos=26E, pos=42E, same read)',
                             'read_at_utc': kof_read_at,
                             'what': 'KingOfSat transponder listings: orbital position, satellite, frequency, polarity, symbol rate, FEC and system per transponder. Used as a transponder witness, not as a channel-to-transponder mapping.',
                             'transponders': len(kof_ref)})
    if bein_ref:
        sources_read.append({'url': BEIN_URL, 'read_at_utc': bein_read_at,
                             'what': "beIN's own frequencies page: transponder list per satellite (frequency, polarity, symbol rate, FEC, system) used as an extra transponder witness, not as a channel-to-transponder mapping",
                             'transponders': len(bein_ref)})

    matches = []
    for m in sorted(win, key=lambda x: x['kickoff_utc']):
        mk = m['match_key']
        card = lf_by_match.get(mk)
        entry = {'match_key': mk, 'kickoff_utc': m['kickoff_utc'], 'competition': m.get('competition_ar'),
                 'home': m.get('home_ar'), 'away': m.get('away_ar'), 'channels': [], 'channels_state': None,
                 'sources_read': []}
        seen = {}
        if card:
            entry['sources_read'].append({'source': 'live-feed.net/tv-guide', 'url': LF_URL, 'read_at_utc': read_at_lf})
            for ch in card['channels']:
                name = ch['channel']
                k = norm_ar(name)
                if k in seen: continue
                regc = reg_idx.get(k) or reg_lat.get(norm_lat(name))
                if not regc:
                    for rk, rc in reg_idx.items():
                        if rk and (rk in k or k in rk) and len(rk) >= 4:
                            regc = rc
                            break
                satellites = []
                if ch['satellite']:
                    sat, pos = parse_sat_label(ch['satellite'])
                    tp = parse_tp(ch['tp'])
                    if tp:
                        w1 = {'source': 'live-feed.net/tv-guide', 'url': LF_URL, 'read_at_utc': read_at_lf}
                        satellites.append({'satellite': sat, 'position': pos, **tp, 'witnesses': [w1]})
                elif ch['online']:
                    satellites = []
                # registry as second witness
                if regc:
                    for s in regc.get('satellites', []):
                        w2 = {'source': 'channels_frequencies.json (kingofsat ledger)', 'read_at_utc': reg.get('updated_at'),
                              'url': 'https://github.com/Abu3obida10/Madrid-Releases/blob/main/channels_frequencies.json',
                              'line_sources': s.get('sources')}
                        pos_n = (s.get('position') or '').replace(' ', '')
                        match_line = None
                        for line in satellites:
                            if line['position'] and pos_n and line['position'].replace(' ','')[:3] == pos_n[:3] \
                               and abs(float(line['frequency_mhz']) - float(s.get('frequency') or 0)) <= 1.0 \
                               and line['polarity'] == s.get('polarity'):
                                match_line = line
                        if match_line:
                            match_line['witnesses'].append(w2)
                            if not match_line.get('satellite'):
                                match_line['satellite'] = s.get('satellite')
                        else:
                            satellites.append({'satellite': s.get('satellite'), 'position': s.get('position'),
                                               'frequency_mhz': s.get('frequency'), 'polarity': s.get('polarity'),
                                               'symbol_rate': s.get('symbol_rate'), 'fec': s.get('fec'),
                                               'witnesses': [w2]})
                for line in satellites:
                    for kof in kof_ref:
                        if line.get('position') and kof.get('position') and \
                           line['position'].replace('.0', '', 1).replace(' ', '') == kof['position'].replace('.0', '', 1).replace(' ', '') and \
                           abs(float(line['frequency_mhz']) - float(kof['frequency_mhz'])) <= 1.0 and \
                           line.get('polarity') == kof['polarity'] and int(line.get('symbol_rate') or 0) == int(kof.get('symbol_rate') or 0):
                            line['witnesses'].append({'source': 'kingofsat.net transponder list (transponder witness)',
                                                      'url': 'https://en.kingofsat.net/freqs.php?pos=' + kof['position'].replace('.0',''),
                                                      'read_at_utc': kof_read_at,
                                                      'satellite': kof.get('satellite'), 'fec': kof.get('fec'), 'system': kof.get('system'),
                                                      'note': 'the transponder exists at this position with these numbers; this does not map the channel to it'})
                            break
                    for b in bein_ref:
                        if line.get('position') and b.get('position') and \
                           line['position'].replace(' ', '') == b['position'] and \
                           abs(float(line['frequency_mhz']) - float(b['frequency_mhz'])) <= 1.0 and \
                           line.get('polarity') == b['polarity'] and int(line.get('symbol_rate') or 0) == int(b['symbol_rate']):
                            line['witnesses'].append({'source': 'bein.com/en/frequencies (transponder witness)',
                                                      'url': BEIN_URL, 'read_at_utc': bein_read_at,
                                                      'note': 'the broadcaster page lists this transponder at this position; it does not map channels to transponders'})
                            break
                    line['state'] = 'confirmed' if len(line['witnesses']) >= 2 else 'single_witness'
                # same frequency+polarity recorded at two positions = a real disagreement, both kept
                for i, l1 in enumerate(satellites):
                    for l2 in satellites[i+1:]:
                        if l1.get('frequency_mhz') and l2.get('frequency_mhz') and \
                           abs(float(l1['frequency_mhz']) - float(l2['frequency_mhz'])) <= 1.0 and \
                           l1.get('polarity') == l2.get('polarity') and l1.get('position') != l2.get('position'):
                            l1['note_ar'] = l2['note_ar'] = 'نفس التردد والبولاريتي متسجلين على قمرين مختلفين؛ الاتنين مكتوبين بمصدرهم'
                seen[k] = True
                app_only = bool(regc and regc.get('app_only')) or bool(ch['online'])
                if satellites:
                    cstate = 'confirmed' if all(l['state'] == 'confirmed' for l in satellites) else 'single_witness'
                    access = 'satellite'
                elif app_only:
                    cstate, access = 'app_only', 'app'
                else:
                    cstate, access = 'no_tuning_line', 'unknown'
                entry['channels'].append({
                    'channel': name, 'channel_id': regc['channel_id'] if regc else None,
                    'channel_ar': regc.get('channel_ar') if regc else None,
                    'channel_country': ch.get('country'),
                    'commentator': ch['commentator'],
                    'commentary_language': 'not_found',
                    'scope': 'arabic' if regc else ('local' if (ch.get('group') or '') == 'Local' else 'world'),
                    'access': access, 'group': ch['group'], 'satellites': satellites, 'state': cstate,
                })
        else:
            # fall back to ysscores read + registry
            y = ys.get(mk)
            if y:
                entry['sources_read'].append({'source': 'ysscores.com', 'url': y.get('url'), 'read_at_utc': y.get('read_at_utc')})
                for name in dict.fromkeys(y.get('channels') or []):
                    k = norm_ar(name)
                    regc = reg_idx.get(k) or reg_lat.get(norm_lat(name))
                    satellites = []
                    if regc:
                        for s in regc.get('satellites', []):
                            satellites.append({'satellite': s.get('satellite'), 'position': s.get('position'),
                                               'frequency_mhz': s.get('frequency'), 'polarity': s.get('polarity'),
                                               'symbol_rate': s.get('symbol_rate'), 'fec': s.get('fec'),
                                               'witnesses': [{'source': 'channels_frequencies.json (kingofsat ledger)',
                                                              'read_at_utc': reg.get('updated_at'),
                                                              'url': 'https://github.com/Abu3obida10/Madrid-Releases/blob/main/channels_frequencies.json',
                                                              'line_sources': s.get('sources')}],
                                               'state': 'single_witness'})
                    app_only = bool(regc and regc.get('app_only'))
                    entry['channels'].append({'channel': name, 'channel_id': regc['channel_id'] if regc else None,
                                              'channel_ar': regc.get('channel_ar') if regc else None,
                                              'channel_country': None,
                                              'commentator': y.get('commentator'),
                                              'commentary_language': 'not_found',
                                              'scope': 'arabic' if regc else 'world',
                                              'access': 'satellite' if satellites else ('app' if app_only else 'unknown'),
                                              'satellites': satellites,
                                              'state': 'single_witness' if satellites else ('app_only' if app_only else 'no_tuning_line')})
            elif m.get('channel_ar'):
                entry['sources_read'].append({'source': 'match_channels.json (stored row)', 'read_at_utc': m.get('channel_read_at_utc')})
                name = m['channel_ar']
                regc = reg_idx.get(norm_ar(name)) or reg_lat.get(norm_lat(name))
                satellites = []
                if regc:
                    for s in regc.get('satellites', []):
                        satellites.append({'satellite': s.get('satellite'), 'position': s.get('position'),
                                           'frequency_mhz': s.get('frequency'), 'polarity': s.get('polarity'),
                                           'symbol_rate': s.get('symbol_rate'), 'fec': s.get('fec'),
                                           'witnesses': [{'source': 'channels_frequencies.json (kingofsat ledger)',
                                                          'read_at_utc': reg.get('updated_at'),
                                                          'url': 'https://github.com/Abu3obida10/Madrid-Releases/blob/main/channels_frequencies.json',
                                                          'line_sources': s.get('sources')}],
                                           'state': 'single_witness'})
                app_only = bool(regc and regc.get('app_only'))
                entry['channels'].append({'channel': name, 'channel_id': regc['channel_id'] if regc else None,
                                          'channel_ar': regc.get('channel_ar') if regc else None,
                                          'channel_country': None,
                                          'commentator': m.get('commentator_ar'),
                                          'commentary_language': 'not_found',
                                          'scope': 'arabic' if regc else 'world',
                                          'access': 'satellite' if satellites else ('app' if app_only else 'unknown'),
                                          'satellites': satellites,
                                          'state': 'single_witness' if satellites else ('app_only' if app_only else 'no_tuning_line')})
        if not entry['channels']:
            entry['channels_state'] = 'not_found'
            entry['not_found'] = [{'field': 'channels', 'sources_read': [s['url'] for s in sources_read],
                                   'note_ar': 'مفيش قناة ناقلة اتقرت من أي مصدر في اللفة دي'}]
        else:
            states = [c['state'] for c in entry['channels']]
            if any(c['satellites'] for c in entry['channels']) and all(st in ('confirmed', 'app_only') for st in states):
                entry['channels_state'] = 'complete'
            elif any(c['satellites'] for c in entry['channels']):
                entry['channels_state'] = 'partial'
            else:
                entry['channels_state'] = 'channels_without_tuning'
        matches.append(entry)

    full = [e for e in matches if any(c['satellites'] for c in e['channels'])]
    empty = [e for e in matches if not e['channels']]
    feed = {
        'schema': 'channels-freq-feed/1',
        'generated_at_utc': now_utc(),
        'window': {'from_utc': (now - datetime.timedelta(hours=3)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'to_utc': end.strftime('%Y-%m-%dT%H:%M:%SZ'),
                   'rule': 'fixtures that kicked off in the last 3 hours are kept so a live match keeps its channels; nothing older'}, 
        'rules': {
            'frequency_rule': 'a frequency is written only with the page it was read from and the time of that read; nothing is carried from an older table',
            'witness_rule': 'confirmed = two independent readers agree on satellite position, polarity and frequency within 1 MHz; single_witness = one reader only, never presented as confirmed',
            'conflict_rule': 'two sources that disagree are both kept, each with its source; never one picked',
            'not_found_rule': 'a field with nothing found says not_found and lists the sources that were read',
        },
        'publisher_merge': {
            'key': 'match_key',
            'replace': 'channels[] for every match_key in this file replaces the channels/satellites this match carried before',
            'keep': 'match keys not present here are untouched',
            'display': 'a channel with state=confirmed can be shown as confirmed; single_witness must carry its marker and must never be presented as confirmed; app_only has no frequency because the platform has none',
            'order': 'scope=arabic first, then local, then world',
            'not_found': 'a match with channels_state=not_found keeps its not_found block (sources read) instead of an empty field',
        },
        'sources_read': sources_read,
        'counts': {'matches_in_window': len(matches),
                   'matches_with_channel_and_satellite': len(full),
                   'matches_without_any_channel': len(empty),
                   'matches_with_channel_no_tuning': len([e for e in matches if e['channels'] and not any(c['satellites'] for c in e['channels'])]),
                   'matches_app_only_no_frequency': len([e for e in matches if e['channels'] and not any(c['satellites'] for c in e['channels']) and all(c['state'] == 'app_only' for c in e['channels'])]),
                   'channels_total': sum(len(e['channels']) for e in matches),
                   'satellite_lines_total': sum(len(c['satellites']) for e in matches for c in e['channels'])},
        'matches': matches,
    }
    blob = json.dumps(feed, ensure_ascii=False)
    bad = [m for m in ('\u00d8\u00ac', '\u00d8\u00a7', '\u00c3\u00a3', '\u00c3\u00a9', '\u00e2\u0080') if m in blob]
    if bad:
        raise SystemExit('mojibake in output: ' + repr(bad[:3]))
    os.makedirs('/downloads', exist_ok=True)
    out = '/downloads/channels_freq_feed.json'
    open(out, 'w', encoding='utf-8').write(json.dumps(feed, ensure_ascii=False, indent=1))
    print(json.dumps(feed['counts'], ensure_ascii=False, indent=1))
    print('wrote', out, os.path.getsize(out))
    # quick per-match summary
    for e in matches:
        print(f"{e['kickoff_utc'][:16]} {e['home']} x {e['away']}: {len(e['channels'])} ch, "
              f"{sum(len(c['satellites']) for c in e['channels'])} lines, {e['channels_state']}")

if __name__ == '__main__':
    main()

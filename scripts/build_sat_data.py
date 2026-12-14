#!/usr/bin/env python3
"""Builds the satellite broadcast layer: satellites.json, sat_frequencies.json, channel_sat_map.json.

Evidence: sat_raw/<position>.json — one capture per orbital position, taken from KingOfSat
(https://en.kingofsat.net/pos-<position>). A capture holds the satellites at that position and every transponder that
carries at least one sports channel, with its channels (name, country, category, packages, encryption, SID) and the
transponder header (position, satellite, frequency, polarity, beam, standard, modulation, symbol rate, FEC, update date).

Rules:
- A frequency is written only from a capture. Nothing is guessed: a field the capture does not state is null, and the
  capture's URL plus the capture date travel with every row.
- A transponder belongs to the satellite the capture names, not to the position label: at 7W that separates Nilesat 201
  and 301 from Eutelsat 7 West A, and at 26E it separates Badr 8 from Es'hail 2.
- A channel seen on several satellites keeps one id and several transponder links.
- mobile_channels.json is curated by hand (each platform's URL checked); this builder validates it and uses its `match`
  patterns to attach platform ids to channels.

Usage: build_sat_data.py [--check]   (--check exits 1 if a written file would change)
"""
import datetime as dt
import glob
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
RAW_DIR = os.path.join(ROOT, 'sat_raw')

STD_RE = re.compile(r'(DVB-S2X|DVB-S2|DVB-S|ISDB-S)')
MOD_RE = re.compile(r'(16APSK|32APSK|8PSK|QPSK)')
FREQ_MIN, FREQ_MAX = 3400.0, 13000.0


def load(p):
    return json.load(open(p, encoding='utf8'))


def pos_label(p):
    """One position spelling everywhere: '8.0W', never '8.0°W'. The degree sign broke group-by in the app."""
    return (p or '').replace('°', '')


def slug(s):
    s = (s or '').lower().replace('&', ' and ')
    s = re.sub(r"[^a-z0-9]+", '-', s).strip('-')
    return s or 'x'


def family(name):
    """Service name without its quality marker, wherever it sits: 'Al Kass HD Two' -> 'Al Kass Two'."""
    s = re.sub(r'\b(HD|SD|UHD|4K)\b', ' ', (name or '').strip(), flags=re.I)
    return re.sub(r'\s+', ' ', s).strip()


def name_key(name):
    """Loose key for matching spellings across sources: 'Bein Sport 1 HD' == 'beIN Sports 1 HD'."""
    s = family(name).lower()
    s = re.sub(r'\bbein\s*sports?\b', 'bein sports', s)
    s = re.sub(r'[^a-z0-9\u0600-\u06FF]+', '', s)
    return s


def parse_header(hdr, sat_names):
    """'26.0°E Es'hail 2 11390V - Eshail2 DVB-S2 8PSK 27500 2/3 2026-12-05' -> fields.

    Handles both header shapes KingOfSat prints: with a channel count between the satellite and the frequency, and
    without one (frequency glued to the polarity), including the C-band rows where every token is glued together.
    """
    m = re.match(r'^(\d+(?:\.\d+)?°[EW])\s+(.*)$', hdr.strip())
    if not m:
        return None
    position, rest = m.groups()
    sat = None
    for n in sorted(sat_names, key=len, reverse=True):
        if rest.startswith(n):
            sat = n
            break
    if sat is None:
        return None
    rest = rest[len(sat):].strip()
    m2 = re.match(r'^(\d+)\s+([\d.]+)\s*([HVLR])\s*(.*)$', rest)
    if m2:
        count, freq, pol, tail = m2.groups()
    else:
        m2 = re.match(r'^([\d.]+)\s*([HVLR])\s*(.*)$', rest)
        if not m2:
            return None
        freq, pol, tail = m2.groups()
        count = None
    glued = tail.replace(' ', '')
    std = STD_RE.search(glued)
    mod = MOD_RE.search(glued)
    sr = fec = date = beam = None
    if std:
        beam = glued[:std.start()] or None
        after = glued[std.end():]
        m3 = re.match(r'^(?:(\d))?(?:16APSK|32APSK|8PSK|QPSK)(\d{4,5})(\d/\d)', after)
        if m3:
            sr = int(m3.group(2))
            fec = m3.group(3)
    if not sr:
        m4 = re.search(r'(\d{4,5})(\d/\d)', glued)
        if m4:
            sr, fec = int(m4.group(1)), m4.group(2)
    if not fec:
        m5 = re.search(r'(\d/\d)', glued)
        fec = m5.group(1) if m5 else None
    d = re.search(r'(\d{4}-\d{2}-\d{2})', glued)
    if d:
        date = d.group(1)
    return {
        'position': position,
        'satellite': sat,
        'service_count': int(count) if count else None,
        'frequency_mhz': float(freq),
        'polarity': pol,
        'beam': beam,
        'standard': std.group(1) if std else None,
        'modulation': mod.group(1) if mod else None,
        'symbol_rate_ksps': sr,
        'fec': fec,
        'updated': date,
    }


def build(raw_files, now):
    """raw_files: {position: capture dict} -> (satellites, frequencies, channel_map, coverage)."""
    sats, tps, channels = {}, {}, {}
    for pos, cap in sorted(raw_files.items()):
        url = cap['source_url']
        verified = (cap.get('fetched_at') or now)[:10]
        names = [s['name'] for s in cap.get('satellites', [])]
        for s in cap.get('satellites', []):
            sid = slug(s['name'])
            sats[sid] = {
                'id': sid,
                'name': s['name'],
                'position': pos_label(s['position']),
                'position_deg': float(re.match(r'([\d.]+)°([EW])', s['position']).group(1)) * (-1 if s['position'].endswith('W') else 1),
                'norad': s.get('norad') or None,
                'longitude': s.get('longitude') or None,
                'channels_listed': int(s['channels']) if str(s.get('channels', '')).isdigit() else None,
                'frequencies_listed': int(s['frequencies']) if str(s.get('frequencies', '')).isdigit() else None,
                'listed_updated': s.get('updated') or None,
                'source': {'url': url, 'verified_at': verified},
            }
        for t in cap.get('transponders', []):
            f = parse_header(t['hdr'], names)
            if not f:
                raise SystemExit('unparsed transponder header: %r' % t['hdr'])
            if not (FREQ_MIN <= f['frequency_mhz'] <= FREQ_MAX):
                raise SystemExit('frequency out of band: %r' % t['hdr'])
            tid = '%s-%s%s' % (slug(f['satellite']), str(f['frequency_mhz']).replace('.', ''), f['polarity'].lower())
            row = {
                'id': tid,
                'satellite_id': slug(f['satellite']),
                'satellite': f['satellite'],
                'position': pos_label(f['position']),
                'frequency_mhz': f['frequency_mhz'],
                'polarity': f['polarity'],
                'symbol_rate_ksps': f['symbol_rate_ksps'],
                'fec': f['fec'],
                'standard': f['standard'],
                'modulation': f['modulation'],
                'beam': f['beam'],
                'encryption': sorted({c['enc'] for c in t['ch'] if c.get('enc')}),
                'fta': all((c.get('enc') or '').lower() == 'clear' for c in t['ch']),
                'service_count': f['service_count'],
                'updated': f['updated'],
                'channels': [{'name': c['n'], 'country': c.get('c') or None, 'category': c.get('cat') or None,
                              'packages': c.get('pkg') or None, 'encryption': c.get('enc') or None, 'sid': c.get('sid') or None}
                             for c in t['ch']],
                'source': {'url': url, 'verified_at': verified},
            }
            tps[tid] = row
            for c in t['ch']:
                cid = name_key(c['n'])
                ch = channels.setdefault(cid, {
                    'id': cid,
                    'name': family(c['n']),
                    'name_ar': None,
                    'country': c.get('c') or None,
                    'category': c.get('cat') or None,
                    'satellites': [],
                    'mobile': [],
                    'status': 'verified',
                    'sources': [],
                })
                if tid not in [x['transponder_id'] for x in ch['satellites']]:
                    ch['satellites'].append({
                        'satellite_id': slug(f['satellite']),
                        'satellite': f['satellite'],
                        'position': pos_label(f['position']),
                        'transponder_id': tid,
                        'frequency_mhz': f['frequency_mhz'],
                        'polarity': f['polarity'],
                        'beam': f.get('beam'),
                        'encryption': c.get('enc') or None,
                        'country': c.get('c') if (c.get('c') or '').lower() != 'undefined' else None,
                        'service_name': c['n'],
                    })
                src = {'url': url, 'verified_at': verified}
                if src not in ch['sources']:
                    ch['sources'].append(src)

    overrides = {}
    op = os.path.join(ROOT, 'pipeline', 'sat_primary_overrides.json')
    if os.path.exists(op):
        overrides = load(op)['channels']
    for ch in channels.values():
        # One default transponder per channel: a beam that reaches MENA wins, so the app never shows an NW-Africa
        # spot beam to an Egyptian viewer. The other transponders stay stored, just not presented.
        rows = ch['satellites']
        if rows:
            mena = [x for x in rows if 'mena' in (x.get('beam') or '').lower()]
            dflt = (mena or rows)[0]
            ov = overrides.get(ch['id'])
            if ov:
                # The broadcaster's own frequencies page outranks the capture for what the app shows first; the
                # captured transponder stays as an alternate.
                pr = ov['primary']
                hit = [x for x in rows if round(x['frequency_mhz']) == round(pr['frequency_mhz'])
                       and x['polarity'] == pr['polarity']]
                if hit:
                    dflt = hit[0]
                else:
                    dflt = dict(pr, satellite_id=slug(pr['satellite']), position=pos_label(pr['position']),
                                transponder_id='%s-%s%s' % (slug(pr['satellite']),
                                                            str(pr['frequency_mhz']).replace('.', ''), pr['polarity'].lower()),
                                beam='MENA', encryption=None, country=None, service_name=ch['name'],
                                source='https://www.bein.com/en/frequencies')
                    rows.append(dflt)
                ch['alternate_transponders'] = ov.get('alternate_transponders', [])
                ch['primary_source'] = 'https://www.bein.com/en/frequencies'
            for x in rows:
                x['is_default'] = x is dflt
            ch['default_transponder_id'] = dflt['transponder_id']
        ch['countries'] = sorted({x['country'] for x in ch['satellites'] if x.get('country')})
        ch['country'] = ch['countries'][0] if len(ch['countries']) == 1 else None

    mob = load(os.path.join(ROOT, 'mobile_channels.json'))
    for ch in channels.values():
        for p in mob['platforms']:
            if any(re.search(rx, ch['name'], re.I) for rx in p.get('match', [])):
                ch['mobile'].append(p['id'])

    # 2026-12-11 (parent): every row in this layer says what supports it. The registry (channels_frequencies.json)
    # is the file we verify against; this layer is what the card reads. So a channel the registry carries with a
    # frequency is `recorded` from it, and a channel only this layer knows is `unverified` and says so - a
    # published row is not allowed to look verified because it happens to be published.
    reg = {}
    rp = os.path.join(ROOT, 'channels_frequencies.json')
    if os.path.exists(rp):
        for c in load(rp).get('channels') or []:
            lines = [x for x in (c.get('satellites') or []) if x.get('frequency')]
            if lines:
                reg[c['channel_id']] = {'channel_ar': c.get('channel_ar'), 'lines': len(lines),
                                        'statuses': sorted({x.get('status') for x in lines if x.get('status')}),
                                        'detail': [{'frequency': x.get('frequency'), 'position': pos_label(x.get('position')),
                                                    'polarity': x.get('polarity')} for x in lines]}
    for ch in channels.values():
        r = reg.get(ch['id'])
        if r:
            ch['status'] = 'recorded'
            ch['evidence'] = 'channels_frequencies.json'
            ch['evidence_lines'] = r['lines']
            ch['evidence_line_statuses'] = r['statuses']
            if r['channel_ar'] and not ch.get('name_ar'):
                ch['name_ar'] = r['channel_ar']
        else:
            ch['status'] = 'unverified'
            ch['evidence'] = ('channel_sat_map.json only: channels_frequencies.json carries no row with a '
                              'frequency for this channel, so the capture is all this row has')
    # 2026-12-14 (parent 23:08): one transponder per (channel, satellite). A second line on a DIFFERENT satellite is
    # a real fact and stays; a second one on the SAME satellite drew one channel twice in the channel window - `onsport`
    # carried 11977 and 12015 at 7.0W and the phone showed both, because `channel_merge.py` copies every transponder
    # this file holds. The registry is the source of truth for a channel it carries: its own line wins, then the
    # capture's default, then the first. What is dropped is kept on the row in `dropped_transponders`, never lost.
    for ch in channels.values():
        rows = [x for x in ch['satellites'] if x.get('frequency_mhz')]
        if len(rows) < 2:
            continue
        wanted = {d['position']: d for d in (reg.get(ch['id'], {}).get('detail') or []) if d.get('position')}
        by_pos, dropped = {}, []
        for x in rows:
            pos = x.get('position')
            if pos not in by_pos:
                by_pos[pos] = x
                continue
            keep = by_pos[pos]
            want = wanted.get(pos)
            def score(y):
                s = 1 if y.get('is_default') else 0
                if want and abs(float(y.get('frequency_mhz')) - float(want['frequency'] or 0)) <= 2:
                    s += 2
                    if str(y.get('polarity') or '').upper() == str(want.get('polarity') or '').upper():
                        s += 1
                return s
            if score(x) > score(keep):
                dropped.append(keep)
                by_pos[pos] = x
            else:
                dropped.append(x)
        if dropped:
            ch['satellites'] = [x for x in ch['satellites'] if x not in dropped]
            ch['dropped_transponders'] = [{'frequency_mhz': x.get('frequency_mhz'), 'position': x.get('position'),
                                            'polarity': x.get('polarity'), 'why': 'a second transponder on the same satellite'}
                                           for x in dropped]
            if ch.get('default_transponder_id') not in [x.get('transponder_id') for x in ch['satellites']]:
                d = [x for x in ch['satellites'] if x.get('frequency_mhz')] or ch['satellites']
                if d:
                    ch['default_transponder_id'] = d[0].get('transponder_id')
                    for x in ch['satellites']:
                        x['is_default'] = x is d[0]

    coverage = {
        'satellites': len(sats),
        'transponders': len(tps),
        'channels': len(channels),
        'channels_with_satellite': sum(1 for c in channels.values() if c['satellites']),
        'channels_with_mobile': sum(1 for c in channels.values() if c['mobile']),
        'transponders_fta': sum(1 for t in tps.values() if t['fta']),
        'by_position': {},
    }
    for t in tps.values():
        coverage['by_position'][t['position']] = coverage['by_position'].get(t['position'], 0) + 1

    # transponders verified outside the KingOfSat captures, merged so the layer covers the slots those captures miss
    ep = os.path.join(ROOT, 'pipeline', 'sat_verified_extra.json')
    if os.path.exists(ep):
        for x in load(ep)['transponders']:
            sid = slug(x['satellite'])
            if sid not in sats:
                sats[sid] = {'id': sid, 'name': x['satellite'], 'position': pos_label(x['position']),
                             'position_deg': float(x['position'].rstrip('EW')) * (-1 if x['position'].endswith('W') else 1)}
            tid = '%s-%s%s' % (sid, str(x['frequency_mhz']).replace('.', ''), x['polarity'].lower())
            if tid not in tps:
                tps[tid] = {'id': tid, 'satellite_id': sid, 'satellite': x['satellite'],
                            'position': pos_label(x['position']), 'frequency_mhz': x['frequency_mhz'],
                            'polarity': x['polarity'], 'symbol_rate_ksps': x.get('symbol_rate_ksps'),
                            'fec': x.get('fec'), 'standard': x.get('standard'), 'modulation': x.get('modulation'),
                            'beam': x.get('beam'), 'encryption': [], 'fta': None, 'service_count': None,
                            'updated': x.get('verified_at'), 'channels': [],
                            'source': {'url': x['source_url'], 'verified_at': x.get('verified_at'),
                                       'name': x.get('source')}}

    satellites = {'schema': 'satellites/1', 'generated_at': now, 'satellites': sorted(sats.values(), key=lambda s: (s['position_deg'], s['name']))}
    frequencies = {'schema': 'sat-frequencies/1', 'generated_at': now,
                   'note': 'Every row comes from the capture named in its source. FEC/standard/modulation are the capture\'s own values; null means the capture did not state it.',
                   'transponders': sorted(tps.values(), key=lambda t: (t['position'], -t['frequency_mhz']))}
    channel_map = {'schema': 'channel-sat-map/1', 'generated_at': now,
                   'note': ('Every row carries status and evidence. recorded means channels_frequencies.json carries the '
                            'channel with a frequency and this row comes from it; unverified means this layer is the only thing '
                            'that carries the channel. name_ar is null until an official Arabic name is verified; it is never '
                            'guessed, and it is filled here only from the registry own recorded name.'),
                   'channels': sorted(channels.values(), key=lambda c: c['name'].lower())}
    return satellites, frequencies, channel_map, coverage


def coverage_vs_sat_feeds(channel_map):
    """How many channels of the published sat_feeds.json this layer can place on a verified transponder."""
    p = os.path.join(ROOT, 'sat_feeds.json')
    if not os.path.exists(p):
        return None
    feeds = load(p)
    names = {}
    for m in feeds.get('matches', []):
        for c in m.get('channels', []):
            names[c['channel']] = name_key(c['channel'])
    keys = {name_key(c['name']) for c in channel_map['channels']}
    hit = [n for n, k in names.items() if k in keys]
    return {'sat_feeds_channels': len(names), 'matched': len(hit),
            'share': round(len(hit) / len(names), 3) if names else None,
            'unmatched_sample': sorted(set(names) - set(hit))[:10]}


def validate(satellites, frequencies, channel_map, mob):
    ids = [s['id'] for s in satellites['satellites']]
    assert len(ids) == len(set(ids)), 'duplicate satellite id'
    seen = set()
    for t in frequencies['transponders']:
        assert t['satellite_id'] in ids, 'transponder on unknown satellite: %s' % t['id']
        assert t['polarity'] in ('H', 'V', 'L', 'R'), t['id']
        assert FREQ_MIN <= t['frequency_mhz'] <= FREQ_MAX, t['id']
        assert isinstance(t['symbol_rate_ksps'], int), 'missing symbol rate: %s' % t['id']
        assert t['source']['url'].startswith('http'), t['id']
        assert t['source']['verified_at'], t['id']
        k = (t['satellite_id'], t['frequency_mhz'], t['polarity'])
        assert k not in seen, 'duplicate transponder: %s' % (k,)
        seen.add(k)
    tp_ids = {t['id'] for t in frequencies['transponders']}
    pids = [p['id'] for p in mob['platforms']]
    assert len(pids) == len(set(pids)), 'duplicate platform id'
    for p in mob['platforms']:
        assert p['url'].startswith('http'), p['id']
        assert p['verified_at'], p['id']
    for c in channel_map['channels']:
        assert c['satellites'], 'channel without a transponder: %s' % c['id']
        for s in c['satellites']:
            assert s['transponder_id'] in tp_ids, s['transponder_id']
        for m in c['mobile']:
            assert m in pids, 'unknown mobile platform %s on %s' % (m, c['id'])


def main():
    check = '--check' in sys.argv
    now = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    raw = {}
    for p in sorted(glob.glob(os.path.join(RAW_DIR, '*.json'))):
        cap = load(p)
        raw[cap['position']] = cap
    mob = load(os.path.join(ROOT, 'mobile_channels.json'))
    satellites, frequencies, channel_map, coverage = build(raw, now)
    validate(satellites, frequencies, channel_map, mob)
    cov = coverage_vs_sat_feeds(channel_map)
    changed = []
    for name, obj in (('satellites.json', satellites), ('sat_frequencies.json', frequencies), ('channel_sat_map.json', channel_map)):
        path = os.path.join(ROOT, name)
        text = json.dumps(obj, ensure_ascii=False, indent=1) + '\n'
        old = open(path, encoding='utf8').read() if os.path.exists(path) else None
        if old != text:
            changed.append(name)
            if not check:
                open(path, 'w', encoding='utf8').write(text)
    print(json.dumps({'coverage': coverage, 'vs_sat_feeds': cov, 'changed': changed}, ensure_ascii=False, indent=1))
    if check and changed:
        sys.exit(1)


if __name__ == '__main__':
    main()

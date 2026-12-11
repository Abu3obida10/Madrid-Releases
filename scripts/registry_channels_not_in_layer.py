#!/usr/bin/env python3
"""Channels the registry carries and the published satellite layer does not, with the reason for each.

Owner 2026-12-11: "الـ٢٩ يتسجّلوا بالاسم في ملف: قنوات في السجل، مش في الطبقة، ومفيش كابشر بيدعمها. مع السبب لكل
واحدة." The layer's guard refuses a channel row with no captured transponder, and sat_frequencies.json only takes a
frequency a capture states, so these channels stay out of the layer until a capture places them. This file is the
list of who is out and why - not a queue of rows waiting for an exception.

    python3 scripts/registry_channels_not_in_layer.py [--write]
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'registry_channels_not_in_layer.json')
TOL_MHZ = 3.0


def load(p):
    return json.load(open(os.path.join(ROOT, p), encoding='utf8'))


def norm(s):
    s = ''.join(ch for ch in (s or '').lower() if ch.isalnum() or ch == ' ')
    for w in (' hd', ' arabic', ' uhd', ' 4k'):
        s = s.replace(w, '')
    return ' '.join(s.split())


def main():
    reg = load('channels_frequencies.json')
    layer = load('channel_sat_map.json')
    freqs = load('sat_frequencies.json')
    in_layer = {c['id'] for c in layer['channels']}
    by_name = {}
    for c in layer['channels']:
        by_name.setdefault(norm(c['name']), c)
        if c.get('name_ar'):
            by_name.setdefault(norm(c['name_ar']), c)
    tps = freqs['transponders']
    rows = []
    for c in reg['channels']:
        lines = [s for s in (c.get('satellites') or []) if s.get('frequency')]
        if c['channel_id'] in in_layer:
            continue
        if not lines:
            rows.append({'channel_id': c['channel_id'], 'channel_ar': c.get('channel_ar'),
                         'ledger_name': c.get('ledger_name') or c['channel_id'], 'kind': c.get('kind'),
                         'in_layer_under_another_id': None, 'in_layer_transponders': [],
                         'registry_lines': [],
                         'why': ['the registry row is %r with no frequency, so the satellite layer can never carry '
                                 'it; it belongs to the app/platform list, not this layer' % c.get('kind')]})
            continue
        detail, reasons = [], []
        for s in lines:
            pos, f, pol = s.get('position'), float(s['frequency']), s.get('polarity')
            near = [t for t in tps if t['position'] == pos and t['polarity'] == pol
                    and abs(t['frequency_mhz'] - f) <= TOL_MHZ]
            detail.append({'satellite': s.get('satellite'), 'position': pos, 'frequency_mhz': f,
                           'polarity': pol, 'line_status': s.get('status'),
                           'captured_transponder_at_that_frequency': near[0]['id'] if near else None})
            if near:
                reasons.append('a capture has a transponder at %s %s %s but the page does not carry this channel '
                               'on it, so the frequency would be a claim the capture does not make' % (pos, f, pol))
            else:
                reasons.append('no capture has a transponder at %s %s %s' % (pos, f, pol))
            if s.get('status') not in ('confirmed', 'broadcaster_confirmed', 'recorded'):
                reasons.append('the registry line itself is %r' % s.get('status'))
        twin = by_name.get(norm(c.get('ledger_name') or c['channel_id']))
        rows.append({'channel_id': c['channel_id'], 'channel_ar': c.get('channel_ar'),
                     'ledger_name': c.get('ledger_name') or c['channel_id'],
                     'kind': c.get('kind'),
                     'in_layer_under_another_id': (twin['id'] if twin else None),
                     'in_layer_transponders': ([s['transponder_id'] for s in twin['satellites']] if twin else []),
                     'registry_lines': detail, 'why': sorted(set(reasons))})
    doc = {'schema': 'registry-channels-not-in-layer/1',
           'generated_at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
           'rule': ('A channel is in the layer only when a capture places it on a transponder. The layer guard '
                    'refuses a row with no captured transponder and sat_frequencies.json takes a frequency only from '
                    'a capture, so these stay out until a capture covers them. No exception is allowed for one of '
                    'them: the exception is the door the false "verified" field came through.'),
           'count': len(rows), 'channels': sorted(rows, key=lambda r: r['channel_id'])}
    if '--write' in sys.argv:
        json.dump(doc, open(OUT, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps({'count': doc['count'], 'ids': [r['channel_id'] for r in doc['channels']]}, ensure_ascii=False))


if __name__ == '__main__':
    main()

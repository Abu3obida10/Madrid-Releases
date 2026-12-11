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
    # `BeIN Sport Max 4` and `beIN Sports Max 4` are one channel spelled two ways; without folding the plural the
    # layer row looked absent and the channel was reported as a capture gap while a capture carried it.
    s = ''.join(ch for ch in (s or '').lower() if ch.isalnum() or ch == ' ').replace('sports', 'sport')
    for w in (' hd', ' arabic', ' uhd', ' 4k'):
        s = s.replace(w, '')
    return ' '.join(s.split())


def main():
    reg = load('channels_frequencies.json')
    layer = load('channel_sat_map.json')
    freqs = load('sat_frequencies.json')
    in_layer = {c['id'] for c in layer['channels']}
    by_name, by_name_all = {}, {}
    for c in layer['channels']:
        by_name_all.setdefault(norm(c['name']), []).append(c['id'])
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
                         'merge_into': None, 'merge_evidence': [], 'capture_gap': None,
                     'why': ['the registry row is %r with no frequency, so the satellite layer can never carry '
                                 'it: this is a classification, not a gap - the row belongs to the platform list, '
                                 'and nothing about it needs changing' % c.get('kind')]})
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
        # Owner 2026-12-11: merge only what has all three legs - name, frequency, country. A twin whose names differ
        # only by the 4K token is a different feed, not the same channel under two ids, so it stays separate.
        merge, merge_evidence = None, []
        ambiguous = [i for i in by_name_all.get(norm(c.get('ledger_name') or c['channel_id']), []) if i != c['channel_id']]
        if twin and len(ambiguous) > 1:
            # two layer ids fold to one name (`beinsportsmax5` and `beinsportsmax5arabic`): the registry row does not
            # say which feed it is, so picking one by dict order would be a guess dressed as a merge.
            rows.append({'channel_id': c['channel_id'], 'channel_ar': c.get('channel_ar'),
                         'ledger_name': c.get('ledger_name') or c['channel_id'], 'kind': c.get('kind'),
                         'in_layer_under_another_id': None, 'in_layer_transponders': [],
                         'merge_into': None, 'ambiguous_with': sorted(ambiguous), 'capture_gap': None,
                         'merge_evidence': ['two layer ids fold to this name: %s - the registry row does not say '
                                            'which feed it is' % ', '.join(sorted(ambiguous))],
                         'registry_lines': detail, 'why': sorted(set(reasons))})
            continue
        if twin:
            four_k = (('4k' in (c.get('ledger_name') or '').lower().replace(' ', '')) !=
                      ('4k' in (twin['name'] or '').lower().replace(' ', '')))
            freq_hits = [d for d in detail if d['captured_transponder_at_that_frequency']]
            if four_k:
                merge_evidence.append('the names differ only by 4K, which is a different feed, so this stays separate')
            elif not freq_hits:
                merge_evidence.append('no captured transponder of the layer row matches a registry frequency')
            elif not twin.get('countries'):
                merge_evidence.append('the layer row states no country')
            else:
                merge = twin['id']
                merge_evidence.append('name matches %r; frequency %s %s matches a captured transponder of the layer '
                                      'row; country %r' % (twin['name'], freq_hits[0]['position'],
                                                           freq_hits[0]['frequency_mhz'], twin['countries']))
        gap_note = None
        if not twin and lines:
            gap_note = 'the registry has a frequency and no capture has a transponder there carrying this channel'
            if c['channel_id'] in ('thmanyah2', 'thmanyah3'):
                gap_note = ('not on 26.0E at all: the directory page read on 2026-12-11 carries 124 transponder '
                            'headers and no 11919 H, and does not list this channel')
        rows.append({'channel_id': c['channel_id'], 'channel_ar': c.get('channel_ar'),
                     'ledger_name': c.get('ledger_name') or c['channel_id'],
                     'kind': c.get('kind'),
                     'in_layer_under_another_id': (twin['id'] if twin else None),
                     'in_layer_transponders': ([s['transponder_id'] for s in twin['satellites']] if twin else []),
                     'merge_into': merge, 'merge_evidence': merge_evidence,
                     'capture_gap': gap_note,
                     'registry_lines': detail, 'why': sorted(set(reasons))})
    doc = {'schema': 'registry-channels-not-in-layer/1',
           'generated_at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'),
           'rule': ('A channel is in the layer only when a capture places it on a transponder. The layer guard '
                    'refuses a row with no captured transponder and sat_frequencies.json takes a frequency only from '
                    'a capture, so these stay out until a capture covers them. No exception is allowed for one of '
                    'them: the exception is the door the false "verified" field came through.'),
           'count': len(rows),
           'groups': {'merge_into_a_layer_id': sum(1 for r in rows if r['merge_into']),
                      'keep_separate_after_checking': sum(1 for r in rows if r['in_layer_under_another_id'] and not r['merge_into']),
                      'capture_gap': sum(1 for r in rows if r['capture_gap']),
                      'platform_row_not_a_gap': sum(1 for r in rows if not r['registry_lines']),
                      'ambiguous_needs_the_registry_to_say': sum(1 for r in rows if r.get('ambiguous_with'))},
           'channels': sorted(rows, key=lambda r: r['channel_id'])}
    if '--write' in sys.argv:
        json.dump(doc, open(OUT, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps({'count': doc['count'], 'ids': [r['channel_id'] for r in doc['channels']]}, ensure_ascii=False))


if __name__ == '__main__':
    main()

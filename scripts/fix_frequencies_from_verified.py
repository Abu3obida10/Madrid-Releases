#!/usr/bin/env python3
"""Corrects frequencies.json (the app's flat frequency list) against the verified transponder layer.

frequencies.json came from Sat Air snapshots, so it carries rows the verified layer (sat_frequencies.json, built from
the KingOfSat captures in sat_raw/) does not support. Rules, applied in this order:

1. The layer carries this transponder at this position: the row is left alone.
2. The row is on 7W/8W and the layer carries the same transponder on the other of the two (the Nilesat/Eutelsat 8 West B
   mix-up): the row takes the layer's satellite name and position.
3. The layer does not carry the transponder at this position and the channel is verified: the row takes the channel's
   verified transponder at that position. A row whose channel is verified but has nothing at that position is dropped
   (a frequency that does not exist sends the viewer to a channel that is not there). A channel the layer does not know
   at all keeps its stated row, because dropping is not the same as correcting.

Usage: fix_frequencies_from_verified.py [--check]
"""
import json
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
MENAW = {'7.0W', '8.0W'}
POS_RE = re.compile(r'([\d.]+)\s*([EW])\s*$')


def fold(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower()).replace('beinsports', 'beinsport')


def main():
    freqs = json.load(open(os.path.join(ROOT, 'sat_frequencies.json'), encoding='utf8'))
    idx = {}
    for t in freqs['transponders']:
        idx.setdefault((round(t['frequency_mhz']), t['polarity']), []).append(
            (t['satellite'], t['position'].replace('°', '')))
    cmap = json.load(open(os.path.join(ROOT, 'channel_sat_map.json'), encoding='utf8'))
    by_name = {fold(c['name']): c for c in cmap['channels']}

    d = json.load(open(os.path.join(ROOT, 'frequencies.json'), encoding='utf8'))
    changed, dropped, out = [], [], []
    for r in d['rows']:
        m = POS_RE.search(r.get('sat', ''))
        lab = '%.1f%s' % (float(m.group(1)), m.group(2)) if m else None
        try:
            fr = round(float(r['freq']))
        except (KeyError, ValueError):
            out.append(r)
            continue
        cands = idx.get((fr, r['pol']), [])
        name = re.sub(r'[\d.]+[EW]$', '', r.get('sat', '')).strip()
        if [c for c in cands if c[1] == lab]:
            out.append(r)
            continue
        if lab in MENAW and cands and {c[1] for c in cands} <= MENAW:
            ps = sorted({c[1] for c in cands})[0]
            sat = [c[0] for c in cands if c[1] == ps][0]
            r2 = dict(r, sat='%s %s' % (sat, ps))
            changed.append((r['name'], '%s %s%s' % (r['sat'], r['freq'], r['pol']),
                            '%s %s%s' % (r2['sat'], r['freq'], r['pol']), 'position'))
            out.append(r2)
            continue
        ch = by_name.get(fold(r['name']))
        if ch is not None:
            here = [s for s in ch['satellites'] if s['position'].replace('°', '') == lab]
            # one verified row at this position or nothing: a tie is a guess, and a guess here is a dead frequency
            pick = here[0] if len(here) == 1 else None
            if pick:
                r2 = dict(r, freq='%g' % pick['frequency_mhz'], pol=pick['polarity'],
                          sat='%s %s' % (name, pick['position'].replace('°', '')))
                changed.append((r['name'], '%s %s%s' % (r['sat'], r['freq'], r['pol']),
                                '%s %s%s' % (r2['sat'], r2['freq'], r2['pol']), 'transponder'))
                out.append(r2)
                continue
            if not cands:
                dropped.append((r['name'], '%s %s%s' % (r['sat'], r['freq'], r['pol'])))
                continue
        out.append(r)

    if '--check' in sys.argv[1:]:
        print('would change %d, drop %d, rows %d' % (len(changed), len(dropped), len(out)))
        return 0 if not changed and not dropped else 1
    d['rows'] = out
    d['corrections'] = {
        'rule': ('a row keeps its stated transponder when the verified layer (sat_frequencies.json) carries it at that '
                 'position; the 7W/8W mix-up is corrected from the layer; a transponder the layer does not carry at '
                 'that position is replaced from channel_sat_map.json when the channel is verified there, else dropped'),
        'at': '2026-12-06', 'changed': len(changed), 'dropped': len(dropped)}
    json.dump(d, open(os.path.join(ROOT, 'frequencies.json'), 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print('changed %d, dropped %d, rows %d' % (len(changed), len(dropped), len(out)))
    for c in changed:
        print('  C', c)
    for c in dropped:
        print('  D', c)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""NOT THE WRITER OF THE LIVE channels_frequencies.json - READ THIS FIRST.

Owner 2026-12-07: this script emits the 23 channels in MAP below, while the live registry carries 70. The live file is
maintained in place and enriched by build_kingofsat_channels.py, which reads the file it then writes. Running this script
with --write over the live file therefore THINS the registry from 70 channels to 23 and drops the frequencies of every
channel MAP does not list - which is a loaded gun pointed at the app, not a rebuild. tests/test_registry_ids.py pins the
registry count for exactly that reason.

Its real uses are the two it was written for: producing the hand-verified seed rows (MAP) and reading them as data.

channels_frequencies.json: the satellite and frequency of every channel we can name.

Owner 2026-12-06: the mapping below is verified, every row from two or more independent sources, so it
is written here as data and not scraped. The file is keyed to the channel (not to a match) because the
card shows the frequency under "المزيد" linked to the channel, and one channel plays in many matches.

Rules:
  1. the satellite name rides next to every frequency: 11919 H exists on more than one satellite.
  2. an app-only platform carries no satellite and no frequency, and says so (`app_only: true`).
  3. a channel we do not carry in match_channels still gets its row, with `in_our_data: false`, so the
     table is the whole verified map and not a slice of today's fixtures.
  4. nothing is filled in: a value the owner did not give stays null (symbol rate / FEC on the 11054 H
     and 12604 H rows).
"""
import json
import os
import sys

from write_attempt import nonnull, record_refusal, write_attempt  # the one attempt record every guard writes
import latin_digits  # every number this file publishes is Latin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'channels_frequencies.json')

E8W = {'satellite': 'Eutelsat 8 West B', 'position': '8.0W'}
E7W = {'satellite': 'Eutelsat 7 West A', 'position': '7.0W'}
ESH = {'satellite': "Es'hail 2", 'position': '26.0E'}
BADR8 = {'satellite': 'Badr 8', 'position': '26.0E'}


def sat(base, freq, pol, sr=None, fec=None, encryption=None, standard=None):
    """Only what is known: a value the owner did not give is absent, never null in the file."""
    d = dict(base)
    d.update({'frequency_mhz': freq, 'polarity': pol, 'encryption': encryption})
    if sr is not None:
        d['symbol_rate_ksps'] = sr
    if fec is not None:
        d['fec'] = fec
    if standard is not None:
        d['standard'] = standard
    return d


# label -> (kind, [satellite rows]) ; label is the Arabic name the card shows
MAP = [
    ('بي إن سبورت 1', 'tv', [sat(E8W, 11013, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 2', 'tv', [sat(E8W, 11013, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 3', 'tv', [sat(E8W, 11013, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 4', 'tv', [sat(E8W, 11054, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 6', 'tv', [sat(E8W, 11054, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 8', 'tv', [sat(E8W, 11054, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 5', 'tv', [sat(E7W, 12245, 'V', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 7', 'tv', [sat(E7W, 12245, 'V', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('بي إن سبورت 9', 'tv', [sat(E7W, 12245, 'V', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('beIN MAX 1', 'tv', [sat(E8W, 12604, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('beIN MAX 4', 'tv', [sat(E8W, 12604, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('beIN MAX 2', 'tv', [sat(E8W, 11013, 'H', None, None, 'subscription')]),
    ('beIN MAX 3', 'tv', [sat(E8W, 11013, 'H', None, None, 'subscription')]),
    ('beIN MAX 5', 'tv', [sat(E8W, 11054, 'H', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('beIN MAX 6', 'tv', [sat(E7W, 12245, 'V', 27500, '2/3', 'subscription', 'DVB-S2 8PSK')]),
    ('الكأس 5', 'tv', [sat(ESH, 10770, 'H', 27500, '3/4', 'subscription')]),
    ('الكأس 6', 'tv', [sat(ESH, 10770, 'H', 27500, '3/4', 'subscription')]),
    ('الكأس 7', 'tv', [sat(ESH, 10770, 'H', 27500, '3/4', 'subscription')]),
    ('ثمانية 1', 'tv', [sat(BADR8, 11919, 'H', 27500, '3/4', 'open')]),
    ('ثمانية 2', 'tv', [sat(BADR8, 11919, 'H', 27500, '3/4', 'open')]),
    ('ثمانية 3', 'tv', [sat(BADR8, 11919, 'H', 27500, '3/4', 'open')]),
    ('stc tv', 'app', []),
    ('TOD', 'app', []),
]


def slug(s):
    return ''.join(ch if ch.isalnum() else '-' for ch in s.lower()).strip('-').replace('--', '-')


def main():
    write = '--write' in sys.argv
    aliases = json.load(open(os.path.join(ROOT, 'channel_alias_ar.json'), encoding='utf-8'))['aliases']
    by_label = {}
    for a in aliases:
        lab = a.get('app_name')
        if lab:
            by_label.setdefault(lab, a)
    rows, seen = [], set()
    for label, kind, sats in MAP:
        a = by_label.get(label) or {}
        cid = a.get('channel_id') or a.get('platform_id') or slug(label)
        if cid in seen:
            continue
        seen.add(cid)
        if not label or '-' in label or label == cid:
            # a card must never render an internal slug as a channel name
            raise SystemExit('refusing to emit %r as a channel name' % label)
        rows.append({
            'channel_id': cid,
            'channel_ar': label,
            'kind': kind,
            'in_our_data': bool(a),
            'app_only': kind == 'app' and not sats,
            'satellites': sats,
        })
    doc = {
        'schema': 'channels-frequencies/1',
        'updated_at': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()),
        'rule': ('one row per channel, keyed by channel_id; every frequency carries its satellite name '
                 'because one frequency number exists on more than one satellite; an app-only platform '
                 'carries no frequency and says app_only true; a channel we do not carry keeps its row '
                 'with in_our_data false'),
        'source': 'owner-verified mapping 2026-12-06 (two or more independent sources per row)',
        'counts': {'channels': len(rows), 'with_frequency': sum(1 for r in rows if r['satellites']),
                   'app_only': sum(1 for r in rows if r['app_only']),
                   'in_our_data': sum(1 for r in rows if r['in_our_data'])},
        'channels': rows,
    }
    if write:
        # Owner 2026-12-07 (parent): a guard so the next person cannot fire this by accident. This script emits the
        # MAP seed rows, not the live registry, so a write over a bigger file is a deletion with a build's name on
        # it. It refuses, names both counts and the flag, and exits non-zero so a workflow step stops instead of
        # publishing a thinner registry.
        try:
            _live_doc = json.load(open(OUT, encoding='utf-8'))
        except (OSError, ValueError):
            _live_doc = {}
        live = _live_doc.get('channels') or []
        if len(rows) < len(live) and '--replace-registry' not in sys.argv:
            print('refusing to write: this script emits %d channels and %s holds %d, so writing would drop %d '
                  'channels and every frequency of theirs. It is not the writer of the live registry - '
                  'build_kingofsat_channels.py maintains that file in place. Pass --replace-registry only if '
                  'replacing the registry really is the intent.'
                  % (len(rows), os.path.basename(OUT), len(live), len(live) - len(rows)))
            # 2026-12-11 (parent): the refusal goes on the registry it protects, so a frozen
            # channels_frequencies.json says it is frozen instead of looking like a file nobody rebuilt.
            record_refusal(OUT, doc, nonnull(_live_doc), nonnull(doc),
                           why='this script emits %d channels and the file holds %d' % (len(rows), len(live)))
            return 2
        # Owner 2026-12-15 (parent 16:23): Latin digits everywhere, counted so a new source that sends
        # Arabic-Indic digits shows up as a figure that moved rather than as a silent rewrite.
        _ld_strings, _ld_chars = latin_digits.latin_digits_everywhere(doc)
        _ld_left = latin_digits.arabic_indic_left(doc)
        print('latin_digits: %d text(s) converted, %d char(s), %d left' % (_ld_strings, _ld_chars, len(_ld_left)))
        if _ld_left:
            print('::error:: %d place(s) still carry an Arabic-Indic digit or separator: %s'
                  % (len(_ld_left), ', '.join(p for p, _c in _ld_left[:5])))
            print('refusing to write %s: %d place(s) still carry an Arabic-Indic digit'
                  % (os.path.basename(OUT), len(_ld_left)))
            return 2
        write_attempt(doc, nonnull(doc), False, path=OUT)
        # 2026-12-13 (owner): one writer for the stamp. A direct json.dump here would let this script - the one that
        # runs with --replace-registry - publish the registry with a stamp its own body did not move.
        from feed_stamp import save_feed
        save_feed(OUT, doc)
        print('written', OUT)
    print(' '.join('%s=%s' % (k, v) for k, v in doc['counts'].items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())

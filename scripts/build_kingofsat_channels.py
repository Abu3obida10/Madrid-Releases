#!/usr/bin/env python3
"""kingofsat's channel directory, read as the second source for the frequencies ledger.

Owner 2026-12-07: kingofsat is the channel directory - which channel sits on which transponder, with the
symbol rate, FEC and encryption - for the satellites our audience receives Arabic sport on (26.0E, 7.0W, 8.0W).
satelliweb is the live-feed registry only (event -> transponder) and carries no channel names, so it is never
used as a directory here.

Two outputs:
  pipeline/kingofsat_channels.json   the directory as read, plus what it confirms and what it does not. A sidecar:
                                     it names a source, so it never goes into a file the worker hands out.
  channels_frequencies.json          only a source_count is added - per satellite entry and per channel. It is a
                                     number, not an attribution.

Rules that are decisions, not guesses (owner 2026-12-07):
  * a frequency within 1 MHz is the same frequency (11012.8 vs 11013, 12245.2 vs 12245), never a disagreement;
  * 7.3W and 7.0W are one physical position for the same transponder, so the two spellings are one position;
  * a channel is confirmed only when every one of its satellite entries is found at the same position, the same
    polarity and within tolerance. One unconfirmed entry leaves the channel at source_count 1.

Usage: build_kingofsat_channels.py [--write]   (default: report only)
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from freq_sources import measured_sources
from net_url import quote_url  # noqa: E402
from feed_stamp import now_z  # noqa: E402 - the one clock a writer may read

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'pipeline', 'kingofsat_channels.json')
FREQ = os.path.join(ROOT, 'channels_frequencies.json')
OPERATOR = os.path.join(ROOT, 'data', 'operator_confirmations.json')

# 2026-12-16 (parent): four positions out of the thirteen this registry tracks left 209 discovered channels with
# no line at all, and the four we did read only ever confirmed two of them. The other nine positions were never
# asked, so "the directory does not carry it" was a statement about our reading, not about the source. All twelve
# positions that have a page are read now; 7.3W is not in the list because KingOfSat publishes no page for it and
# the same physical position is already read as 7.0W (POS_ALIAS below says so). A position that fails is printed
# and skipped - it never removes the rows the other positions returned.
POSITIONS = ('26E', '7W', '8W', '42E', '19.2E', '13.0E', '0.8W', '30.0W', '39.0E', '16.0E', '25.5E',
             '52.5E', '4W')
# 4W is in the list on purpose although it answers with no channel rows: the page exists and carries Dror 1 only
# (asked 2026-12-16T07:55:12Z, 0 rows), so the three Amos channels stay `unknown` with that read behind them.
# Asking and finding nothing is a fact; not asking is a gap.
URL = 'https://en.kingofsat.net/pos-%s'
UA = ('Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/120.0 Safari/537.36')
TOL_MHZ = 1.0

# one physical position written two ways: 7.3W and 7.0W are the same transponder row
POS_ALIAS = {'7W': '7.0W', '7.0W': '7.0W', '7.3W': '7.0W', '8W': '8.0W', '8.0W': '8.0W',
             '26E': '26.0E', '26.0E': '26.0E', '25.5E': '25.5E'}

NUM_WORDS = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7',
             'eight': '8', 'nine': '9', 'ten': '10'}

# the same channel spelled differently by the two sources; nothing else is rewritten
NAME_FIX = {'thmanayh': 'thmanyah'}

DROP_WORDS = {'hd', 'sd', 'uhd', 'arabic', 'mena', 'sports', 'sport', 'test', 'en', 'channel'}


def pos_key(p):
    p = (p or '').replace('&deg;', '').replace('°', '').strip().upper()
    return POS_ALIAS.get(p, p)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            return None
    return None


def freq_mhz(entry):
    """The frequency in MHz from either key shape the registry uses.

    `frequency_mhz` is what this builder writes; older and hand-entered rows carry `frequency` and leave
    `frequency_mhz` explicitly null. Reading only one shape crashed the hourly lane on 2026-12-07 the moment
    the C6 operator sources gave beIN an operator row to compare against, so every comparison goes through here.
    """
    entry = entry or {}
    for k in ('frequency_mhz', 'frequency'):
        v = _num(entry.get(k))
        if v is not None:
            return v
    return None


def within_tolerance(a, b):
    """Both frequencies known and no further apart than TOL_MHZ. An unknown frequency never counts as a match."""
    fa, fb = freq_mhz(a), freq_mhz(b)
    return fa is not None and fb is not None and abs(fa - fb) <= TOL_MHZ


ALIASES = os.path.join(ROOT, 'data', 'kingofsat_name_aliases.json')
_ALIAS_CACHE = None


def alias_keys(channel_id):
    """The directory's own names for a channel whose row carries no Latin name of its own.

    2026-12-14 (parent 06:39 EET): `norm_name` keeps only a-z0-9, so an Arabic-only name keyed as '' or as a bare
    digit and the channel could never be confirmed however right its frequency was - mbc and algeria-six sat at
    source_count 0 with 19 directory rows unreachable. The names live in data/kingofsat_name_aliases.json, each one
    a spelling the directory itself prints, so this widens the match without inventing an identity.
    """
    global _ALIAS_CACHE
    if _ALIAS_CACHE is None:
        try:
            _ALIAS_CACHE = (json.load(open(ALIASES, encoding='utf-8')) or {}).get('aliases') or {}
        except Exception:  # noqa: BLE001 - no alias file means no aliases, never a crash
            _ALIAS_CACHE = {}
    rec = _ALIAS_CACHE.get(channel_id) or {}
    return {norm_name(n) for n in (rec.get('names') or []) if n}


def norm_name(n):
    """One key for one channel name: drop the display words, spell numbers one way, fix the known spellings."""
    n = (n or '').lower().replace('&amp;', '&')
    n = re.sub(r'[^a-z0-9&]+', ' ', n)
    words = [NAME_FIX.get(w, w) for w in n.split() if w and w not in DROP_WORDS]
    words = [NUM_WORDS.get(w, w) for w in words]
    return ' '.join(words).strip()


def strip_tags(cell):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', cell)).strip()


def parse(html):
    """The directory table: a transponder row, then the channels it carries until the next transponder row."""
    rows = [[strip_tags(c) for c in re.findall(r'<t[dh].*?</t[dh]>', r, flags=re.S)]
            for r in re.findall(r'<tr.*?</tr>', html, flags=re.S)]
    out, cur = [], None
    for cells in rows:
        if len(cells) < 9:
            continue
        if re.match(r'^\d+(\.\d+)?&deg;[EW]$', cells[0]) and cells[2]:
            freq_pol = cells[2].split()
            if len(freq_pol) != 2:
                cur = None
                continue
            try:
                freq = float(freq_pol[0])
            except ValueError:
                cur = None
                continue
            cur = {'position': pos_key(cells[0]), 'position_as_published': cells[0].replace('&deg;', ''),
                   'satellite': cells[1], 'frequency_mhz': freq, 'polarity': freq_pol[1],
                   'standard': cells[5], 'modulation': cells[6], 'symbol_rate_ksps': int(cells[7] or 0),
                   'fec': cells[8]}
        elif cur and cells[0] == '' and cells[1] and cells[1] != 'Name':
            out.append(dict(cur, channel=cells[1], country=cells[2], category=cells[3],
                            packages=cells[4], encryption=cells[5]))
    return out


def fetch(pos):
    """Read one position's directory and say when it was asked and when the answer came back.

    2026-12-12 (parent): the read clock is the instant the source answered, not the instant the writer got round to
    stamping the file. This lane fetches four positions and only then writes, so a stamp taken at the end names a read
    that is minutes newer than the first one, and a slow network turns that into a clock that lies by a quarter of an
    hour while still looking reasonable. Both instants are kept: the answer is the read, the ask is the evidence that
    the read happened in this run.
    """
    req = urllib.request.Request(quote_url(URL % pos), headers={'User-Agent': UA})
    asked = now_z()
    with urllib.request.urlopen(req, timeout=45) as r:
        body = r.read().decode('utf-8', 'replace')
    return body, asked, now_z()


def load_operator(path=OPERATOR):
    """A broadcaster's own published transponder, per channel_id.

    Curated in a data file, never fetched at build time: the page names a source, so it stays in a file the
    worker does not serve. A missing file means no operator confirmation, never a crash.
    """
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    out = {}
    for src in doc.get('sources') or []:
        meta = {'operator': src.get('operator'), 'url': src.get('url'),
                'published': src.get('published'), 'read_at': src.get('read_at')}
        for cid in src.get('channels') or []:
            for e in src.get('entries') or []:
                out.setdefault(cid, []).append(dict(e, **meta))
    return out


def operator_hit(channel_id, entry, operator):
    """The operator's own row for this satellite entry, under the same position, polarity and tolerance rule."""
    for e in (operator or {}).get(channel_id) or []:
        if (pos_key(e.get('position')) == pos_key(entry.get('position'))
                and (e.get('polarity') or '').upper() == (entry.get('polarity') or '').upper()
                and within_tolerance(e, entry)):
            return e
    return None


def confirmed(channel, directory, operator=None):
    """Which of this channel's satellite entries a second source confirms, and which nothing confirms.

    Two sources count: the directory, and the operator's own published transponder. A directory row at the
    same position and polarity but outside the tolerance is kept as a disagreement, never rounded into
    agreement and never hidden.
    """
    key = norm_name(channel.get('ledger_name') or channel.get('channel_ar'))
    keys = {key} | alias_keys(channel.get('channel_id'))
    cands = [d for d in directory if norm_name(d['channel']) in keys]
    good, bad = [], []
    for s in channel.get('satellites') or []:
        hit = None
        for d in cands:
            if (d['position'] == pos_key(s.get('position'))
                    and (d.get('polarity') or '').upper() == (s.get('polarity') or '').upper()
                    and within_tolerance(d, s)):
                hit = d
                break
        near = None
        if hit is None:
            for d in cands:
                if (d['position'] == pos_key(s.get('position'))
                        and (d.get('polarity') or '').upper() == (s.get('polarity') or '').upper()):
                    delta = abs(float(d['frequency_mhz']) - freq_mhz(s)) if freq_mhz(s) is not None else None
                    if delta is None:
                        continue
                    if near is None or delta < near['delta_mhz']:
                        near = {'position': d['position'], 'polarity': d['polarity'],
                                'frequency_mhz': d['frequency_mhz'], 'delta_mhz': round(delta, 3)}
        op = operator_hit(channel.get('channel_id'), s, operator)
        rec = {'entry': s, 'kingofsat': hit, 'operator': op, 'kingofsat_outside_tolerance': near}
        (good if (hit or op) else bad).append(rec)
    return key, good, bad, len(cands)


def build(directory, ours, operator=None):
    channels, confirmed_n, operator_n, partial = [], 0, 0, []
    for ch in ours.get('channels') or []:
        entries = ch.get('satellites') or []
        if not entries:
            channels.append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'),
                             'source_count': 1, 'note': 'no satellite entry (app-only platform)'})
            continue
        key, good, bad, cands = confirmed(ch, directory, operator)
        count = 2 if entries and not bad else 1
        if count == 2:
            confirmed_n += 1
            if any(g['operator'] and not g['kingofsat'] for g in good):
                operator_n += 1
        elif bad:
            partial.append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'),
                            'unconfirmed': [{'position': b['entry'].get('position'),
                                             'frequency_mhz': freq_mhz(b['entry']),
                                             'polarity': b['entry'].get('polarity')} for b in bad],
                            'kingofsat_candidates': cands,
                            'operator_candidates': len((operator or {}).get(ch.get('channel_id')) or [])})
        channels.append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'),
                         # Owner 2026-12-07 (parent): this is the KingOfSat name the channel row was matched
                         # under, not a match key. It was called match_key and carried values like "sharjah 2" -
                         # a channel name in a field named after fixtures. Nothing reads it as a key; the name is
                         # now honest, and a reader can never join on it by mistake.
                         'channel_match_key': key, 'candidates': cands, 'source_count': count,
                         'entries': [{'position': g['entry'].get('position'),
                                      'frequency_mhz': freq_mhz(g['entry']),
                                      'polarity': g['entry'].get('polarity'),
                                      'confirmed_by': ('kingofsat' if g['kingofsat']
                                                       else ('operator' if g['operator'] else None)),
                                      'kingofsat': ({'position': g['kingofsat']['position'],
                                                     'frequency_mhz': g['kingofsat']['frequency_mhz'],
                                                     'polarity': g['kingofsat']['polarity'],
                                                     'symbol_rate_ksps': g['kingofsat']['symbol_rate_ksps'],
                                                     'fec': g['kingofsat']['fec']}
                                                    if g['kingofsat'] else None),
                                      'kingofsat_outside_tolerance': g['kingofsat_outside_tolerance'],
                                      'operator': ({'operator': g['operator']['operator'],
                                                    'url': g['operator']['url'],
                                                    'published': g['operator']['published'],
                                                    'read_at': g['operator']['read_at'],
                                                    'position': g['operator']['position'],
                                                    'frequency_mhz': g['operator']['frequency_mhz'],
                                                    'polarity': g['operator']['polarity'],
                                                    'symbol_rate_ksps': g['operator'].get('symbol_rate_ksps'),
                                                    'fec': g['operator'].get('fec')}
                                                   if g['operator'] else None)} for g in good + bad]})
    side = {'schema': 1, 'block': 'kingofsat-channels',
            'source': {'site': 'kingofsat', 'urls': [URL % p for p in POSITIONS],
                       'read': 'channel directory per satellite: transponder rows then the channels they carry'},
            'rules': {'frequency_tolerance_mhz': TOL_MHZ,
                      'position_alias': {k: v for k, v in POS_ALIAS.items() if k != v},
                      'confirmation': ('a channel is confirmed only when every satellite entry is found at the '
                                       'same position, the same polarity and within the tolerance'),
                      'operator_confirmation': ('a broadcaster page confirms only the channels it names, at the '
                                                'position and polarity it publishes and within the same '
                                                'tolerance; it is read from data/operator_confirmations.json, '
                                                'never fetched at build time')},
            'counts': {'satellites': len(POSITIONS), 'transponders': len({(d['position'], d['frequency_mhz'],
                                                                          d['polarity']) for d in directory}),
                       'channels': len(directory), 'our_channels': len(channels),
                       'confirmed': confirmed_n, 'confirmed_by_operator': operator_n,
                       'unconfirmed': len(partial)},
            'unconfirmed': partial,
            'directory': [{'position': d['position'], 'satellite': d['satellite'],
                           'frequency_mhz': d['frequency_mhz'], 'polarity': d['polarity'],
                           'symbol_rate_ksps': d['symbol_rate_ksps'], 'fec': d['fec'],
                           'standard': d['standard'], 'channel': d['channel'], 'country': d['country'],
                           'packages': d['packages'], 'encryption': d['encryption']} for d in directory],
            'our_channels': channels}
    return side


# 2026-12-16 (parent 11:13): two rows for one channel. `onsport1` ("On Sport 1") and `onsport` ("أون سبورت") both
# carry Nilesat 201 7.0W V 27500, and the second is confirmed by two witnesses while the first has one. The parent's
# decision: merge the duplicate into the family row, keep its name as an alias, and keep the confirmed line only.
# Declared here rather than hand-edited into the served file: that file is rewritten every cycle, and a merge that
# lives only in it comes back as a new row the first time the directory carries the name again.
# 2026-12-16 (parent 12:29 Cairo): the onsport1 merge is withdrawn. Its reason said the two rows carry
# "the same transponder (Nilesat 201, 7.0W, V, 27500)" - and 27500 is the symbol rate, not the frequency.
# `onsport` carries 11977 V and `onsport1` carries 11862.0 V: two transponders, so two channels. Merging them
# would have taken a channel off the screen and left one frequency behind. No entry is left here, and a new
# one has to name the frequency both rows carry - not the position, the polarity or the symbol rate.
MERGES = {}


def apply_merges(new, merges=None):
    """Merge a duplicate row into the row that owns the channel, using the registry's own fold rule.

    Owner 2026-12-16 12:05 Cairo. The first version left the duplicate row in `channels` and copied its names onto
    the survivor's alias list, so one key was claimed by two rows and `tests.test_channel_names_one_key` refused every
    write - "keys two rows claim: 1", refresh-channels-frequencies n125 step 4, exit 2. One channel is one row: the
    duplicate gets `duplicate_of`, and fold_a_second_spelling_into_its_channel.fold takes it out, folds the spellings
    that do not collide onto the survivor's aliases, and rebuilds `name_index` with the rule's own index. The same
    rule, one implementation.
    """
    table = MERGES if merges is None else merges
    byid = {c.get('channel_id'): c for c in new.get('channels') or []}
    marked = []
    for cid, spec in table.items():
        row, target = byid.get(cid), byid.get(spec['into'])
        if row is None or target is None:
            print('merge skipped: %s -> %s (%s missing)' % (cid, spec['into'], 'row' if row is None else 'target'))
            continue
        row['duplicate_of'] = spec['into']
        row['merged_reason'] = spec['why']
        marked.append(cid)
    if not marked:
        return []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import fold_a_second_spelling_into_its_channel as foldmod  # noqa: PLC0415 - one fold rule
    folded, folds = foldmod.fold(new)
    # fold() mutates the document it is given and returns it, so the write-back is only for a build that changes that
    if folded is not new:
        new.clear()
        new.update(folded)
    if folds:
        counts = new.setdefault('counts', {})
        for f in folds:
            note = ('2026-12-16: %s merged into %s (same transponder, one channel under two spellings). Its row is '
                    'gone and its spellings are aliases on %s, so one key is claimed once; the line it carried was '
                    'the same transponder, so lines and with_frequency each fall by one and the channel stays '
                    'covered on %s.' % (f['folded'], f['into'], f['into'], f['into']))
            counts['merged_note'] = ((counts.get('merged_note') or '') + ' ' + note).strip()
        # the row that left the list, named where a reader can find it a year from now
        new['merged_rows'] = [{'row': f['folded'], 'into': f['into'], 'aliases_added': f['aliases_added'],
                               'why': table.get(f['folded'], {}).get('why')} for f in folds]
        print('merged into a single row: %s' % ', '.join(f['folded'] for f in folds))
    return [f['folded'] for f in folds]


def tuning_of(row):
    """The transponders a row records, as a set of (position, frequency, polarity, symbol rate). Empty means unknown."""
    out = set()
    for line in (row or {}).get('satellites') or []:
        if not isinstance(line, dict):
            continue
        out.add((str(line.get('position') or '').strip(), line.get('frequency'),
                 str(line.get('polarity') or '').strip(), line.get('symbol_rate')))
    return set(x for x in out if x[1] not in (None, ''))


def merge_refused_why(mine, theirs):
    """Why a merge does not stand, in the file's own terms. Tuning decides, and absence is not a match."""
    if not mine:
        return ('the merged row records no transponder, and a line nobody recorded is not evidence that two channels '
                'carry one stream')
    if not theirs:
        return ('the row it was merged into records no transponder, and a line nobody recorded is not evidence that '
                'two channels carry one stream')
    return 'the two rows record different transponders: %s against %s' % (
        sorted(mine), sorted(theirs))


def carry_merged_into(ours, new):
    """A `merged_into` decision survives a rebuild, and a pointer at a channel that is gone is dropped with its why.

    parent instructed, 2026-12-15: `annotate` starts from the served file, so the pointer survives there - but the
    pass that re-adds a channel the directory dropped builds the row again, and `sporttv1tv1` came back with
    `merged_into: None`. The id test then refused every push for a merge that was still correct. Carried by
    channel_id, once, so a second rebuild answers the same question.

    parent instructed, 2026-12-17: a merge says "these two reach the same stream", and the transponder is what proves
    it - the name only says the intention. Measured on the published registry, all three pointers carried a row whose
    tuning was unknown (`sporttv1tv1`, `abudhabisports1`: no line at all) or plainly different (`alkassone2`:
    26.0E 12246.3 V against `alkassone`'s 26.0E 10770 V), and the merged row then published nothing under its own
    name. So a pointer is carried only when both rows record a transponder and the two are the same one; otherwise it
    is dropped with the measured difference in `merged_into_dropped.why`, which leaves the row standing under its own
    name instead of disappearing into another one.
    """
    ids = {str(c.get('channel_id') or '') for c in new.get('channels') or []}
    before = {str(c.get('channel_id') or ''): str(c.get('merged_into') or '').strip()
              for c in ours.get('channels') or [] if str(c.get('merged_into') or '').strip()}
    carried = dangling = refused = 0
    for ch in new.get('channels') or []:
        cid = str(ch.get('channel_id') or '')
        want = before.get(cid) or ''
        if not want:
            continue
        if want == cid or want not in ids:
            ch.pop('merged_into', None)
            ch['merged_into_dropped'] = {'to': want,
                                         'why': 'the registry no longer carries the channel this row was merged into'}
            dangling += 1
            continue
        by_id = {str(c.get('channel_id') or ''): c for c in new.get('channels') or []}
        mine, theirs = tuning_of(by_id.get(cid) or ch), tuning_of(by_id.get(want) or {})
        if not mine or not theirs or mine != theirs:
            ch.pop('merged_into', None)
            ch['merged_into_dropped'] = {'to': want, 'why': merge_refused_why(mine, theirs),
                                         'tuning_here': sorted(mine), 'tuning_there': sorted(theirs)}
            refused += 1
            continue
        if str(ch.get('merged_into') or '').strip() != want:
            ch['merged_into'] = want
            carried += 1
    print('merged_into: %d pointer(s) carried, %d dropped as dangling, %d refused for a transponder that does not '
          'prove the merge' % (carried, dangling, refused))
    return carried, dangling


def annotate(ours, side):
    """source_count on the served file: a number, never a source name.

    Owner 2026-12-07 (parent): source_count on a line is the number of sources that line cites, derived from its own
    `sources` array and never typed. It used to carry 2 when this directory confirmed the transponder and 1 otherwise,
    which is a different fact wearing the same name: 30 lines read 2 while citing exactly one source (the KingOfSat
    citation itself), and 48 read below the array they carry (a beIN line citing three sources said 2). One name, one
    fact. The confirmation is not lost - it is the `confirmed_by` field on each entry of pipeline/kingofsat_channels.json,
    and a line confirmed by this directory cites it in `sources`.

    A line with no `sources` array gets no source_count rather than a number nothing supports.
    """
    by_id = {c['channel_id']: c for c in side['our_channels']}
    out = json.loads(json.dumps(ours))
    from channel_kind import sourced_lines  # noqa: PLC0415 - one rule for what a line is
    for ch in out.get('channels') or []:
        rec = by_id.get(ch.get('channel_id'))
        # 2026-12-13: a discovered row is a listing, not a verification - it carries no line and no count of sources.
        # The directory match below used to hand it a source_count, and the post-write suite refused the file for
        # claiming evidence it does not have: 207 rows, on the first run that got past the pre-write guard. A
        # discovered row that the directory does name a sourced line for is not a discovery any more; it is a channel
        # on a satellite, and saying so keeps the line instead of throwing it away.
        if ch.get('kind') == 'discovered':
            if sourced_lines(ch):
                ch['kind'] = 'tv'
            else:
                ch['satellites'] = []
                ch['source_count'] = 0
                continue
        # a channel this directory holds no record for has no source behind it, and it was
        # handed source_count 1 - a number nothing supports, on a row that carries no line at all. The rule the lines
        # already follow applies to the channel too: no record, no count. The two family rows the book carries without
        # a transponder (بي إن سبورت, إم بي سي) and the five channels added on 2026-12-10 are where it showed.
        if rec and rec.get('source_count') is not None:
            ch['source_count'] = rec['source_count']
        elif ch.get('satellites'):
            # a line exists and this directory did not confirm it: one source, which is what the field already said
            ch['source_count'] = 1
        else:
            ch.pop('source_count', None)
        for s in ch.get('satellites') or []:
            hit = None
            if rec:
                for e in rec.get('entries') or []:
                    if (e['position'] == s.get('position') and e['polarity'] == s.get('polarity')
                            and within_tolerance(e, s)):
                        hit = e
                        break
            if 'sources' in s:
                s['source_count'] = len(measured_sources(s))
            else:
                s.pop('source_count', None)
            # 2026-12-14 (parent): a line the directory has no row for cannot cite a source, and an invented one is
            # worse than the gap. `sources` stays absent when there is none - the shape says "nobody cited this",
            # and the schema's own guards keep their meaning - and the line says why in a field of its own, in
            # measured words: the position, the frequency and the tolerance the search used.
            if 'sources' not in s and not s.get('no_source_reason'):
                _pos = str(s.get('position') or '')
                _at_pos = [e for e in (rec or {}).get('entries') or [] if e.get('position') == _pos]
                _near = [e for e in _at_pos if within_tolerance(e, s)]
                s['no_source_reason'] = (
                    'no row in the KingOfSat directory at %s within %s MHz of %s %s (%d row(s) at that position)'
                    % (_pos or 'an unstated position', TOL_MHZ, s.get('frequency'), s.get('polarity'), len(_at_pos)))
    # Owner 2026-12-13 (parent): the kind is computed from the row, in one place, on the way to the file. A kind
    # typed by hand goes stale the moment a line is added - which is how three terrestrial channels came to carry a
    # transponder while the schema test refused the file and this lane stayed red for six hours.
    from channel_kind import normalise as normalise_kinds  # noqa: PLC0415 - one rule, one module
    moved = normalise_kinds(out)
    for name, was, now in moved:
        print('  kind: %s %s -> %s' % (name, was, now))
    out['counts'] = dict(out.get('counts') or {})
    out['counts']['with_two_sources'] = sum(1 for c in out.get('channels') or [] if c.get('source_count') == 2)
    out['counts']['both'] = sum(1 for c in out.get('channels') or [] if c.get('kind') == 'both')
    return out


SAT_REVIEW = os.path.join(ROOT, 'pipeline', 'sat_freq_corrections.json')
SAT_LINE_FIELDS = ('satellite', 'position', 'frequency', 'polarity', 'symbol_rate', 'fec', 'system', 'encryption')


def load_sat_review():
    """({'channel_id': [corrections]}, [conflicts], reviewed_at, [deferred]) from the review file, or empty."""
    try:
        with open(SAT_REVIEW, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}, [], '', []
    by_channel = {}
    for c in doc.get('corrections') or []:
        if isinstance(c, dict) and c.get('channel_id'):
            by_channel.setdefault(c['channel_id'], []).append(c)
    return by_channel, doc.get('conflicts') or [], str(doc.get('reviewed_at') or ''), doc.get('deferred') or []


def _same_line(line, cur, tolerance=0.3):
    """Whether a published line is the one a correction names: same position, same polarity, same frequency.

    `12245` and `12245.2` are one line; `12245` against `12246.3` are two. The review writes the frequency as the
    source prints it, so a few tenths is the same transponder written twice and anything further apart is a different
    transponder that no correction reaches.
    """
    try:
        if str(line.get('position') or '') != str(cur.get('position') or ''):
            return False
        if str(line.get('polarity') or '') != str(cur.get('polarity') or ''):
            return False
        return abs(float(line.get('frequency') or 0) - float(cur.get('frequency') or 0)) <= tolerance
    except (TypeError, ValueError):
        return False


def _review_source_strings(corr):
    """The review's sources as the file writes sources on a line: one readable string each."""
    out = []
    for s in corr.get('sources') or []:
        if not isinstance(s, dict):
            continue
        out.append('%s %s (read %s): %s' % (s.get('source') or 'source', s.get('url') or '',
                                            s.get('read_at_utc') or '?', (s.get('what') or '').strip()))
    return out


def apply_sat_review(doc, review=None):
    """The frequency review's decisions, applied to the file the builder is about to write.

    Owner 2026-12-13 (parent): the review found 11 corrections and 7 conflicts over 68 channels, and the rules live
    here, in the builder, because `main` is rebuilt every few minutes - a correction applied to the published file is
    undone by the next build. The review file is the evidence (`pipeline/sat_freq_corrections.json`), read on every
    build, exactly like `commentator_review.json`.

    Four actions and nothing else:
      * `replace_line` - the wrong line leaves and the right one takes its place, with the old values kept on the new
        line in `replaced_from` and the reason and sources beside them;
      * `remove_line` - the line leaves the channel and its values, reason and sources are kept in `removed_lines` on
        the same channel, so a removal is readable instead of a line that quietly disappeared;
      * `add_location` - a second transponder the channel is also carried on, with its own sources;
      * `add_alternative` - a conflict: the recorded line stays the primary one and the source-backed alternative is
        published beside it as its own line with `status: open_alternative` and its `conflict_id`. Both values reach
        the screen; the builder does not choose between them.

    A channel the file does not carry, or a line the correction names that is not there, is counted and skipped -
    never created and never guessed. `deferred` in the review file is not applied at all.
    """
    by_channel, conflicts, reviewed_at, deferred = review if review is not None else load_sat_review()
    channels = {c.get('channel_id'): c for c in doc.get('channels') or []}
    counts = {'replace_line': 0, 'remove_line': 0, 'add_location': 0, 'add_alternative': 0,
              'skipped_no_channel': 0, 'skipped_no_line': 0, 'skipped_already_there': 0}
    for cid, corrections in sorted((by_channel or {}).items()):
        ch = channels.get(cid)
        if ch is None:
            counts['skipped_no_channel'] += len(corrections)
            continue
        lines = ch.setdefault('satellites', [])
        for corr in corrections:
            action = corr.get('action')
            cur = corr.get('current') or {}
            fixed = dict(corr.get('corrected') or {})
            if action in ('replace_line', 'remove_line'):
                line = next((l for l in lines if _same_line(l, cur)), None)
                if line is None:
                    counts['skipped_no_line'] += 1
                    continue
                if action == 'replace_line':
                    fixed['replaced_from'] = {k: line.get(k) for k in SAT_LINE_FIELDS if line.get(k) is not None}
                    fixed['replaced_reason'] = corr.get('reason')
                    fixed['replaced_sources'] = corr.get('sources') or []
                    fixed['reviewed_at'] = reviewed_at
                    fixed.setdefault('sources', _review_source_strings(corr))
                    lines[lines.index(line)] = fixed
                    counts['replace_line'] += 1
                else:
                    lines.remove(line)
                    ch.setdefault('removed_lines', []).append({
                        **{k: line.get(k) for k in SAT_LINE_FIELDS if line.get(k) is not None},
                        'reason': corr.get('reason'),
                        'removal_reason_code': corr.get('removal_reason_code'),
                        'sources': corr.get('sources') or [],
                        'reviewed_at': reviewed_at,
                    })
                    counts['remove_line'] += 1
                continue
            if action in ('add_location', 'add_alternative'):
                if any(_same_line(l, fixed) for l in lines):
                    counts['skipped_already_there'] += 1
                    continue
                fixed.setdefault('status', 'recorded' if action == 'add_location' else 'open_alternative')
                if action == 'add_alternative':
                    fixed['primary_line'] = False
                    fixed['conflict_id'] = corr.get('conflict_id')
                    # 2026-12-13 (parent): a source on an open alternative refutes a line, it does not establish
                    # one. `sources` means "this transponder carries it" and stays off an open row; `disputed_by`
                    # means "this source says it does not", which is the only thing an open row may cite.
                    fixed.setdefault('disputed_by', _review_source_strings(corr))
                else:
                    fixed.setdefault('sources', _review_source_strings(corr))
                fixed['review_sources'] = corr.get('sources') or []
                fixed['reviewed_at'] = reviewed_at
                lines.append(fixed)
                counts[action] += 1
    doc['sat_review'] = {'reviewed_at': reviewed_at, 'applied': counts,
                         'deferred': [{'channel_id': d.get('channel_id'), 'why': d.get('why')}
                                      for d in (deferred or []) if isinstance(d, dict)],
                         'conflicts': conflicts}
    print('sat review: %d replaced, %d removed, %d locations added, %d alternatives published, %d deferred | '
          'skipped: %d channel(s) absent, %d line(s) not found, %d already there'
          % (counts['replace_line'], counts['remove_line'], counts['add_location'], counts['add_alternative'],
             len(deferred or []), counts['skipped_no_channel'], counts['skipped_no_line'],
             counts['skipped_already_there']))
    return counts


def recount(doc):
    """Every counter the file publishes is computed from the file itself, at the moment it is written.

    Owner 2026-12-13 (parent): `counts.channels` said 288 while the file carried 340 rows, and `counts.discovered`
    said 207 while 259 rows were `discovered`. The block was written by hand, and nothing recounted it against the
    file it described, so it drifted one edit at a time - the same disease as a counter that measures the write and
    calls itself a measure of the content. A number a reader can check against the rows is the only kind worth
    publishing: this recomputes the whole block from `channels`, and a key it cannot compute from the file is
    dropped rather than left standing as a number nobody maintains. The prose notes stay - they are the history of
    the block, not counters - and `counts_note` records that the numbers below it are derived.
    """
    ch = doc.get('channels') or []
    c = dict(doc.get('counts') or {})
    c['channels'] = len(ch)
    c['lines'] = sum(len(x.get('satellites') or []) for x in ch)
    c['with_frequency'] = sum(1 for x in ch if x.get('satellites'))
    c['app_only'] = sum(1 for x in ch if x.get('app_only'))
    c['in_our_data'] = sum(1 for x in ch if x.get('in_our_data'))
    c['with_two_sources'] = sum(1 for x in ch if x.get('source_count') == 2)
    for kind in ('tv', 'satellite', 'app', 'terrestrial', 'both', 'discovered'):
        c[kind] = sum(1 for x in ch if x.get('kind') == kind)
    c['verified_in_round'] = sum(
        1 for x in ch
        if str(x.get('status') or '') in ('confirmed', 'broadcaster_confirmed')
        and int(x.get('source_count') or 0) >= 2 and not x.get('conflicts'))
    # nothing in the file can produce these, so they stop being published rather than standing as frozen numbers
    for k in ('names', 'name_keys', 'name_groups_with_more_than_one_spelling'):
        c.pop(k, None)
    c['counts_derived'] = ('every number in this block is computed from `channels` when the file is written '
                           '(build_kingofsat_channels.recount); a key that could not be computed was removed')
    doc['counts'] = c
    return c


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true', help='write the sidecar and annotate the served file')
    args = ap.parse_args(argv)

    directory = []
    reads = []
    for p in POSITIONS:
        try:
            got, asked, answered = fetch(p)
            rows = parse(got)
            print('%-4s %d channel rows (asked %s, answered %s)' % (p, len(rows), asked, answered))
            directory.extend(rows)
            reads.append({'position': p, 'url': quote_url(URL % p),
                          'asked_at_utc': asked, 'answered_at_utc': answered})
        except Exception as e:  # noqa: BLE001 - a satellite that does not answer must not fake a confirmation
            print('%-4s FAILED %r' % (p, e))
    if not directory:
        print('nothing read: no directory, no confirmation, nothing written')
        return 1

    ours = json.load(open(FREQ, encoding='utf-8'))
    operator = load_operator()
    side = build(directory, ours, operator)
    # every read this build made, with both instants, so a reader can see that the clock below is an answer and not
    # the moment the file was written
    side['reads'] = reads
    print('operator confirmations: %d channel(s) from %s'
          % (len(operator), os.path.relpath(OPERATOR, ROOT)))
    print('directory: %(channels)d channels on %(transponders)d transponders' % side['counts'])
    print('our channels confirmed by a second source: %(confirmed)d of %(our_channels)d '
          '(of them operator-only %(confirmed_by_operator)d), unconfirmed %(unconfirmed)d'
          % side['counts'])
    for u in side['unconfirmed']:
        print('  unconfirmed: %s %s' % (u['channel_id'], u['unconfirmed']))

    if not args.write:
        print('report only (pass --write to publish)')
        return 0

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from feed_stamp import save_feed, now_z  # noqa: PLC0415 - one writer for every feed's marker

    new = annotate(ours, side)
    apply_merges(new)
    carry_merged_into(ours, new)
    # owner 2026-12-07: both files go through save_feed, so the marker moves exactly when the content does. This
    # builder used to write channels_frequencies.json raw and stamp the sidecar off its own clock, which left the
    # served registry's updated_at frozen at 2026-12-07T10:05:56Z while its content kept changing, and the feed gate
    # read that as a stamp that lies (stamp_frozen).
    # 2026-12-12 (parent): the marker says when the content moved, and it cannot also say when the source was last
    # read. A reader that takes it as a read clock reads a stable registry as a dead one: the satellite witness guard
    # refused 39 rows for a 6.8 h old read while this file's content had not changed for a day, and the lane that
    # refreshes it had been failing on its own test step, so nobody could tell the two apart. `read_at` is the read
    # clock: save_feed writes `last_read_at` on every call and leaves `updated_at` to the content, so a run that found
    # nothing new still says "we looked". One clock read, both files, so the two never name different instants.
    read_at = max(r['answered_at_utc'] for r in reads)
    side_changed, side_stamp = save_feed(OUT, side, read_at=read_at)
    apply_sat_review(new)
    # 2026-12-14 (parent 17:41): a channel the KingOfSat directory does not carry can still have a frequency -
    # the live-feed card prints `tp` and a satellite group for it, and a line written from that card is the only
    # way it reaches the screen (the app resolves a frequency by channel name from this file). The registry wins:
    # a card line is only written for a channel with no line, only for a position this registry tracks, and it
    # says `freq_source: card` with the card's read time as its witness. A card older than an hour is refused
    # outright and the run prints card_stale instead of using it.
    try:
        import merge_card_frequencies as _card  # noqa: PLC0415 - the one place the card merge lives
        print('card lines: %s' % json.dumps(_card.apply(new), ensure_ascii=False))
    except Exception as _card_exc:  # noqa: BLE001 - a card that cannot be read never stops the directory write
        print('card lines skipped: %s' % _card_exc)
    # 2026-12-16 (parent): `confirmed()` checks a line that exists and never creates one, so reading all thirteen
    # positions changed nothing on its own - the build gained 0 lines while the directory grew from 2486 rows to 7913.
    # A channel the directory names at a position we read, and that carries no line at all, gets its first line here,
    # with the page and the read instant on it. A channel whose id names a country the row does not is refused and
    # the refusal is printed; a row with no country is accepted and says `country_unstated`.
    try:
        import merge_directory_lines as _dirline  # noqa: PLC0415 - the one place this rule lives
        _dir = _dirline.apply(new, side)
        print('directory lines: %s' % json.dumps({k: _dir[k] for k in ('channels_gaining_a_line', 'refused_total')},
                                                 ensure_ascii=False))
        for _g in _dir['gained']:
            print('  line from the directory: %s %s' % (_g['channel_id'], _g['lines']))
        for _r in _dir['refused']:
            print('  refused: %s (%s)' % (_r['channel_id'], _r['why']))
    except Exception as _dir_exc:  # noqa: BLE001 - a merge that fails must not stop the directory write
        print('directory lines skipped: %s' % _dir_exc)
    # 2026-12-14 (parent 17:48): one line per (channel, satellite). A second line on a DIFFERENT satellite is a
    # real fact and stays (43 channels carry those); a second line on the SAME satellite drew one channel twice on
    # the phone. The weaker line is not deleted silently - it goes to frequency_lines_dropped_log with its value,
    # its sources and the time they were read.
    try:
        import dedupe_channel_lines as _dedupe  # noqa: PLC0415 - the one place the rule lives
        _dropped = _dedupe.dedupe(new)
        if _dropped:
            print('same-position lines dropped: %s' % json.dumps(_dropped, ensure_ascii=False)[:800])
    except Exception as _dedupe_exc:  # noqa: BLE001 - a dedupe that fails must not stop the directory write
        print('dedupe skipped: %s' % _dedupe_exc)
    # 2026-12-13 (parent): two processes write channels_frequencies.json and only apply_frequencies_patch.py derived
    # `verified_in_round`. This one wrote the lines through, so a line that arrived from a fresh KingOfSat read landed
    # with `verified_in_round: null` - a state field written as a hole, and a test that asks for a bool refused it.
    # The rule lives in one place; this calls it, so the hourly lane and the patch lane cannot disagree about it.
    from apply_frequencies_patch import verified_in_round as _verified_in_round  # noqa: PLC0415
    for _row in new.get('channels') or []:
        for _line in _row.get('satellites') or []:
            _line['verified_in_round'] = _verified_in_round(_line)
    # 2026-12-15 (parent): this lane rebuilds the registry every hour, and a rebuild that silently drops a channel is
    # indistinguishable from a channel nobody added. Every channel the file carried before this run and does not carry
    # after it is put back and marked, so the pass enriches the registry and never thins it. A channel that really
    # should go needs a commit that says so, not a refresh that forgot it.
    _kept = []
    _now_ids = {c.get('channel_id') for c in new.get('channels') or []}
    for _ch in ours.get('channels') or []:
        if _ch.get('channel_id') and _ch['channel_id'] not in _now_ids:
            _ch = json.loads(json.dumps(_ch))
            _ch['source'] = 'kept_from_previous'
            _ch['kept_reason'] = ('this run rebuilt the registry from the KingOfSat directory and did not emit this '
                                  'channel; it is kept as it was rather than deleted by a refresh')
            new.setdefault('channels', []).append(_ch)
            _kept.append(_ch['channel_id'])
    if _kept:
        print('channels kept from the previous file: %d | %s' % (len(_kept), ', '.join(_kept[:10])))
    recount(new)
    freq_changed, freq_stamp = save_feed(FREQ, new, read_at=read_at)
    print('written %s (%s, %s) and annotated %s (%s, %s, with_two_sources=%d)' % (
        os.path.relpath(OUT, ROOT), 'changed' if side_changed else 'unchanged', side_stamp,
        os.path.relpath(FREQ, ROOT), 'changed' if freq_changed else 'unchanged', freq_stamp,
        new['counts']['with_two_sources']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""A first line for a channel that has none, taken from the KingOfSat directory.

2026-12-16 (parent): the directory was read at four positions out of thirteen, so 222 channels carried no line and
"the directory does not carry it" was a statement about our reading. Reading all thirteen positions was the first
half; this is the second. `confirmed()` only ever checks a line that already exists - it never creates one - so a
channel with an empty `satellites` list stayed empty however well its name matched the directory.

The rules, all of them required:

* the channel has NO line at all (a channel with a line is the business of `confirmed()` and `apply_sat_review()`);
* the directory row's name matches the channel name after dropping HD/UHD/SD and every non-alphanumeric character
  (`Match4` = `Match 4`), or matches one of the channel's own aliases;
* the row sits at a position this registry tracks - the positions this build actually read;
* the channel id names a country (`dazn1ger`, `arenasport8hrv`) and the row names a different one -> refused, and the
  refusal is printed. A row whose country is empty is accepted with `country_unstated: true`, never silently;
* the line carries the page it came from and the instant that page answered, so it is a witnessed value.

Nothing is invented: no row, no line. A channel that matches nothing stays as it was and the count says so.
"""
import json
import os
import re

COUNTRY = {
    'ger': ('germany', 'deutschland'), 'hun': ('hungary',), 'hrv': ('croatia',), 'bih': ('bosnia',),
    'srb': ('serbia',), 'slo': ('slovenia',), 'cze': ('czech',), 'svk': ('slovakia',), 'pol': ('poland',),
    'tur': ('turkey',), 'esp': ('spain',), 'ita': ('italy',), 'por': ('portugal',), 'gre': ('greece',),
    'alb': ('albania',), 'kos': ('kosovo',), 'nor': ('norway',), 'swe': ('sweden',), 'den': ('denmark',),
    'fin': ('finland',), 'ned': ('netherlands',), 'bel': ('belgium',), 'rou': ('romania',), 'bul': ('bulgaria',),
}
SUFFIXES = sorted(COUNTRY, key=len, reverse=True)
DROP = ('hd', 'uhd', 'sd')


NAME_TAGS = {'ger', 'hun', 'hrv', 'bih', 'srb', 'slo', 'cze', 'cz', 'svk', 'pol', 'tur', 'esp', 'ita', 'por',
             'gre', 'alb', 'kos', 'nor', 'swe', 'den', 'fin', 'ned', 'bel', 'rou', 'bul'}


def _key_and_tag(name):
    """The name key, plus the country the name itself carries: "Arena Sport 8 HRV" is "arenasport8" in Croatia."""
    words = [w for w in re.split(r'[^a-z0-9\u0600-\u06FF]+', (name or '').lower()) if w]
    tag = None
    if len(words) > 1 and words[-1] in NAME_TAGS:
        tag = words[-1]
        words = words[:-1]
    return _key(' '.join(words)), tag


def _key(name):
    s = (name or '').lower().replace('&', ' ')
    s = re.sub(r'\[[^\]]*\]', ' ', s)
    # a parenthetical alternative is part of the name: "Sport TV 2 ( A TV 2 )" is not "Sport TV 2". Stripping it made
    # the registry's ambiguous row match a different channel, which is the one thing the parent said not to do.
    s = re.sub(r'[^a-z0-9\u0600-\u06FF]+', ' ', s)
    return ''.join(t for t in s.split() if t not in DROP)


def _country_in_id(channel_id, name_key):
    """The country the channel id names, only when the id is literally the name plus that code.

    `dazn1ger` is the name `dazn1` plus `ger`; `trtspor` is not `trt` plus `por` and must not be read as Portugal.
    Requiring the leftover to equal the directory row's own name key keeps the suffix a fact about the id instead of
    a guess about three letters at its end.
    """
    cid = (channel_id or '').lower()
    for suf in SUFFIXES:
        if cid.endswith(suf) and cid[:-len(suf)] == (name_key or ''):
            return suf
    return None


# a channel id may name the platform it is watched on; a row on another satellite is then the wrong channel
PLATFORM_POSITIONS = {'amos': {'4W'}}


# The directory names a spacecraft with its transponder ordinal ("Astra 1P 11", "Thor 6 36"). The card groups by
# spacecraft, so two spellings of one satellite would become two sections: the name is the spacecraft, not the row.
SATELLITE_SPELLING = {'badr 8': 'Arabsat Badr 8', 'turksat 4a': 'Türksat 4A'}


def satellite_name(raw):
    name = re.sub(r'\s+\d+$', '', (raw or '').strip())
    return SATELLITE_SPELLING.get(name.lower(), name)


def system_of(row):
    """What the row says it is transmitted as. A line with no system is a number nobody can tune, so it is skipped."""
    system = (row.get('system') or '').strip()
    if system:
        return system
    parts = [(row.get('standard') or '').strip(), (row.get('modulation') or '').strip()]
    return ' '.join(p for p in parts if p)


def _norm_pos(p):
    p = (p or '').replace('&deg;', '').replace('°', '').strip().upper()
    m = re.match(r'^([0-9.]+)([EW])$', p)
    if not m:
        return p
    d = m.group(1)
    if d.endswith('.0'):
        d = d[:-2]
    return d + m.group(2)


def apply(freq, side):
    """Write a first line for every channel the directory names and the registry does not carry."""
    directory = side.get('directory') or []
    reads = {_norm_pos(r.get('position')): r for r in side.get('reads') or []}
    index = {}
    for row in directory:
        index.setdefault(_key(row.get('channel')), []).append(row)
    gained, refused = [], []
    for ch in freq.get('channels') or []:
        if ch.get('satellites'):
            continue
        name_key, name_tag = _key_and_tag(ch.get('channel_ar'))
        keys = {name_key, _key(ch.get('ledger_name'))}
        keys.discard('')
        rows = []
        for k in keys:
            rows.extend(index.get(k) or [])
        if not rows:
            continue
        tag = name_tag or _country_in_id(ch.get('channel_id'), name_key)
        wanted = COUNTRY.get(tag) if tag else None
        wanted_pos = None
        cid_low = (ch.get('channel_id') or '').lower()
        for hint, positions in PLATFORM_POSITIONS.items():
            if hint in cid_low:
                wanted_pos = positions
        keep, dropped = [], []
        for row in rows:
            pos = _norm_pos(row.get('position'))
            if pos not in reads:
                dropped.append((row, 'position_not_tracked'))
                continue
            if wanted_pos and pos not in wanted_pos:
                dropped.append((row, 'platform_position_%s_not_%s' % (pos, '/'.join(sorted(wanted_pos)))))
                continue
            country = (row.get('country') or '').strip().lower()
            if wanted and country and not any(w in country for w in wanted):
                dropped.append((row, 'country_%s_not_%s' % (country, tag)))
                continue
            keep.append(row)
        if not keep:
            if dropped:
                refused.append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'),
                                'why': dropped[0][1]})
            continue
        lines, seen = [], set()
        for row in keep:
            pos = _norm_pos(row.get('position'))
            sig = (pos, row.get('frequency_mhz'), (row.get('polarity') or '').upper())
            if sig in seen:
                continue
            seen.add(sig)
            read = reads.get(pos) or {}
            system = system_of(row)
            if not system:
                dropped.append((row, 'no_system'))
                continue
            lines.append({
                'satellite': satellite_name(row.get('satellite')), 'position': row.get('position'),
                'frequency': row.get('frequency_mhz'), 'polarity': row.get('polarity'),
                'symbol_rate': row.get('symbol_rate_ksps'), 'fec': row.get('fec'),
                'status': 'recorded', 'primary_line': len(lines) == 0, 'freq_source': 'directory',
                'source_count': 1,
                'sources': ['KingOfSat %s %s %s %s (directory row "%s", read %s)' % (
                    row.get('satellite'), row.get('frequency_mhz'), row.get('polarity'),
                    row.get('channel'), row.get('channel'), read.get('answered_at_utc'))],
                'source_url': read.get('url'), 'read_at_utc': read.get('answered_at_utc'),
                'country': row.get('country') or None,
                'country_unstated': not bool((row.get('country') or '').strip()),
                # 2026-12-16 (parent 10:12 Cairo): "the directory is not a verification in this round, and it is
                # forbidden to say it is". The line carries the whole shape the schema asks for and says plainly
                # where it came from: a listing, read once, not a read that confirmed the channel today.
                'system': system,
                'encryption': row.get('encryption') or 'unknown',
                'verified_in_round': False,
                'verification': 'directory_only',
            })
        ch['satellites'] = lines
        ch['freq_from_directory'] = True
        # 2026-12-16 (parent 10:12 Cairo): "a discovered row means a name from a directory that is not identified -
        # the moment the directory identifies it, it is not discovered any more". A row that now carries a line is a
        # tv row, and a tv row carries no platform: `platform: unknown` was the listing's way of saying it had no
        # identity, and it has one now.
        if ch.get('kind') == 'discovered':
            ch['kind'] = 'tv'
            ch['platform'] = None
        # owner 2026-12-17 (parent): a row that now carries a line must not keep the sentence that said it had none.
        # Measured on the published registry: sporttv1 and sporttv2 carried both - two lines each and a
        # `line_absent.why` saying no source states a transponder for them. A field describing a state the row has
        # left behind is the same defect as a stale stamp: the reader cannot tell which of the two is true.
        ch.pop('line_absent', None)
        ch.pop('line_not_recorded', None)
        gained.append({'channel_id': ch.get('channel_id'), 'channel_ar': ch.get('channel_ar'),
                       'lines': [{'position': l['position'], 'satellite': l['satellite'],
                                  'frequency': l['frequency'], 'polarity': l['polarity']} for l in lines]})
    return {'channels_gaining_a_line': len(gained), 'gained': gained, 'refused': refused[:20],
            'refused_total': len(refused)}

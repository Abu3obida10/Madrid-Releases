#!/usr/bin/env python3
"""Merge the yla-shoot channel fill into match_channels.json, one row at a time, without inventing a channel.

Owner 2026-12-07: 15 fixtures served with no channel were published on yla shoot all along, so the gap is the
reader, not the world. This reads data/channel_fill.json (each row carries its own source, source_url and
checked_at) and fills only the rows that have no channel yet.

Rules, in the order they matter:
  * a network is never a channel: network_ar is recorded as a note and never written into channel_ar, because a
    network's frequency is not the fixture's channel;
  * a row whose channel_state is needs_channel_id names a channel too vague to join (MBC, المغربية الرياضية), so it
    writes the name as a note with no id and no tuning number;
  * where the row already carries a channel, the fill never overwrites it: the same channel adds its source, a
    different one is recorded as a conflict on the row and the existing value stays;
  * every value written keeps its source, source_url and checked_at on the pair it came from;
  * channel_kind comes from the row (`channel_kind`), and defaults to tv only when the row does not say, so an app
    platform going through this path is not recorded as a satellite channel (owner 2026-12-07);
  * alternative_channel_ar / alternative_channel_id / alternative_channel_kind (a backup broadcaster) are read and
    carried on the pair and on its broadcast as `alternative_channel`, `alternative_channel_id`,
    `alternative_channel_kind`, so a backup channel can reach the data. A row that already carries a channel still
    gains its alternative when it has none, and never loses one it has.

Usage: merge_channel_fill.py [--write]
"""
import json
import feed_stamp
import os
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILL = os.path.join(ROOT, 'data', 'channel_fill.json')
CH = os.path.join(ROOT, 'match_channels.json')
FILLABLE = ('announced', 'announced_tv_id')
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')


def registry_ids():
    """The ids channels_frequencies.json actually holds. An id outside this set is a name wearing an id's clothes
    (the channels lane used to write the Arabic channel name into the id field), so it is never written as an id."""
    try:
        doc = json.load(open(REGISTRY, encoding='utf-8'))
    except Exception:                      # noqa: BLE001 - no registry, no id check
        return set()
    chans = doc.get('channels') or []
    return {c.get('channel_id') for c in chans if c.get('channel_id')}


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return ' '.join(s.split())


FAMILY_VERIFICATIONS = ('blanket_single_family', 'blanket_two_families', 'per_match_single_family',
                       'per_match_two_families')
FAMILY_SRC = os.path.join(ROOT, 'pipeline', 'channel_fill.json')


def family_of_row(r):
    """'network' or 'family' when the row names a broadcaster family rather than a channel.

    Owner 2026-12-07 (parent): a family name is not a channel. The matcher states this on its own rows as
    `level` ("network") and `verification` ("..._family"), and this merge was reading only `network_ar`, which the
    rows do not carry, so a network was written into channel_ar as if it were a channel. Both markers are read
    here, and the row keeps the name as a lead instead.
    """
    if r.get('network_ar'):
        return 'network'
    if str(r.get('level') or '').strip().lower() in ('network', 'family'):
        return 'network'
    if str(r.get('verification') or '').strip().lower() in FAMILY_VERIFICATIONS:
        return 'family'
    return None


def family_index():
    """The matcher's own table, keyed by kickoff and channel name: the file data/channel_fill.json does not carry
    level or verification, and pipeline/channel_fill.json does, so the marker is joined in rather than assumed."""
    try:
        rows = json.load(open(FAMILY_SRC, encoding='utf-8')).get('rows') or []
    except (OSError, ValueError):
        return {}
    out = {}
    for r in rows:
        fam = family_of_row(r)
        if fam and r.get('kickoff_utc') and r.get('channel_ar'):
            out[(r['kickoff_utc'], norm(r['channel_ar']))] = (fam, r.get('verification'))
    return out


def has_channel(m):
    return bool(m.get('broadcasts')) or bool(m.get('channel')) or any(p.get('channel') for p in m.get('pairs') or [])


def _ids_on(m, channel):
    """Every registry id this row already carries for a channel name."""
    out = set()
    for p in m.get('pairs') or []:
        if p.get('channel') and norm(p.get('channel')) == norm(channel) and p.get('channel_id'):
            out.add(p['channel_id'])
    for b in m.get('broadcasts') or []:
        if b.get('channel') and norm(b.get('channel')) == norm(channel) and b.get('channel_id'):
            out.add(b['channel_id'])
    if m.get('channel_id') and norm(m.get('channel_ar')) == norm(channel):
        out.add(m['channel_id'])
    return out


def _same_channel(m, cur, offered, offered_id, ids):
    """Owner 2026-12-07 (parent): the resolved registry id decides, and the name only when either side has no id.

    «أون سبورت» and «ON Sport» are one channel and the registry says so on both sides; comparing display strings
    called that a dispute and put a doubt on a card that has none. A rename is not a disagreement, and a name
    comparison can never see one. An id the registry does not hold is a name wearing an id's clothes, so it never
    decides anything and the name comparison still gets its turn.
    """
    cur_ids = {i for i in _ids_on(m, cur) if i in ids}
    if cur_ids and offered_id and offered_id in ids:
        return offered_id in cur_ids
    return norm(cur) == norm(offered)


def current_channel(m):
    for b in m.get('broadcasts') or []:
        if b.get('channel'):
            return b['channel']
    for p in m.get('pairs') or []:
        if p.get('channel'):
            return p['channel']
    return m.get('channel')


def alternative_of(r):
    ch = (r.get('alternative_channel_ar') or '').strip()
    if not ch:
        return {}
    return {'alternative_channel': ch, 'alternative_channel_id': r.get('alternative_channel_id') or None,
            'alternative_channel_kind': r.get('alternative_channel_kind') or 'tv'}


def _same_page(m, url):
    """True when this row already carries a value read from the same page the fill row names.

    One ysscores match page lists every channel carrying the fixture (beIN 7 with its commentator, الكأس 8 with
    another). Two rows from one page are two lines of one answer, not two sources disagreeing.
    """
    if not url:
        return False
    for p in m.get('pairs') or []:
        if (p.get('source_url') or '') == url:
            return True
    for b in m.get('broadcasts') or []:
        if (b.get('source_url') or '') == url:
            return True
    return False


def attach_alternative(m, alt):
    """Put the alternative on the first pair and the first broadcast that name a channel, never over an existing one."""
    if not alt:
        return False
    done = False
    for p in (m.get('pairs') or [])[:1] + (m.get('broadcasts') or [])[:1]:
        if p.get('channel') and not p.get('alternative_channel'):
            p.update(alt)
            done = True
    return done


def fix_ids(m, ch, fill_id, ids, src):
    """Write a resolvable channel id where the row carries none or carries a name in its place.

    The name never changes: this only repairs the id space, so a pair whose channel_id is the Arabic name (or
    nothing) gains the registry id, and the value it had is kept beside it rather than lost."""
    if not fill_id or fill_id not in ids:
        return 0
    fixed = 0
    for p in (m.get('pairs') or []) + (m.get('broadcasts') or []):
        if norm(p.get('channel')) != norm(ch):
            continue
        cur = p.get('channel_id')
        if cur == fill_id or cur in ids:
            continue
        if cur:
            p['channel_id_previous'] = cur
        p['channel_id'] = fill_id
        p['channel_id_source'] = src
        fixed += 1
    return fixed


def main():
    write = '--write' in sys.argv
    fill = json.load(open(FILL, encoding='utf-8'))
    doc = json.load(open(CH, encoding='utf-8'))
    idx = {}
    for m in doc.get('matches') or []:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, m)
    ids = registry_ids()
    fams = family_index()
    filled = agreed = conflicted = noted = missing = alternatives = idfix = 0
    families = 0
    for r in fill.get('rows') or []:
        m = idx.get(r.get('match_key'))
        if m is None:
            missing += 1
            continue
        state = r.get('channel_state')
        src = {'source': r.get('source'), 'url': r.get('source_url') or None, 'checked_at': r.get('checked_at') or None}
        ch = (r.get('channel_ar') or '').strip()
        fam = family_of_row(r) or (fams.get((m.get('kickoff_utc'), norm(ch))) or (None, None))[0]
        if fam and ch:
            # a network or a family is not this fixture's channel: the name stays as a lead, nothing is printed
            m['channel_level'] = fam
            m['channel_lead'] = ch
            m['channel_verification'] = r.get('verification') or (fams.get((m.get('kickoff_utc'), norm(ch))) or
                                                                  (None, None))[1]
            m['channel_note'] = '%s%s: %s only, not a channel' % (ch, '', fam)
            families += 1
            continue
        if state not in FILLABLE or not ch:
            # a name too vague to join, or no name at all: a note, never a channel
            m['channel_note'] = '%s%s' % (ch + ': ' if ch else '', r.get('note') or state or '')
            if r.get('commentator_state') and not m.get('commentator_ar'):
                # owner 2026-12-07 (parent): «غير مدرج» is not a name. The read happened and found nobody, and that
                # finding is worth serving as a state, so a card can say "no commentator listed" instead of "yet".
                m['commentator_state'] = r['commentator_state']
            if r.get('network_ar'):
                m['channel_note'] += ' (network only: %s)' % r['network_ar']
            noted += 1
            continue
        alt = alternative_of(r)
        cur = current_channel(m)
        if cur:
            if attach_alternative(m, alt):
                alternatives += 1
            if _same_channel(m, cur, ch, r.get('channel_id'), ids):
                for p in m.get('pairs') or []:
                    if p.get('channel') == cur and (src['source'] or 'yla shoot') not in p.setdefault('sources', []):
                        p['sources'].append(src['source'] or 'yla shoot')   # idempotent: a re-run adds nothing
                agreed += 1
                idfix += fix_ids(m, cur, r.get('channel_id'), ids, r.get('channel_id_source') or src['source'])
            elif _same_page(m, src['url']) and attach_alternative(
                    m, {'alternative_channel': ch, 'alternative_channel_id': r.get('channel_id') or None,
                        'alternative_channel_kind': r.get('channel_kind') or 'tv'}):
                # owner 2026-12-07: the same page listed a second channel for this fixture, each with its own
                # commentator. Both are true, so the second becomes the alternative instead of a dispute - a
                # disputed card would say the channel is in doubt when the source names two.
                alternatives += 1
                for p in m.get('pairs') or []:
                    if p.get('channel') == cur and (src['source'] or 'yla shoot') not in p.setdefault('sources', []):
                        p['sources'].append(src['source'] or 'yla shoot')
                m['channel_second_line'] = {'primary': cur, 'second': ch, 'source': src['source'],
                                            'source_url': src['url'], 'checked_at': src['checked_at'],
                                            'rule': 'one page named both; the row keeps the channel it already served '
                                                    'and records the other as the alternative'}
                agreed += 1
            else:
                m['channel_disputed'] = True
                m['channel_conflict'] = {'kept': cur, 'offered': ch, 'source': src['source'],
                                         'source_url': src['url'], 'checked_at': src['checked_at'],
                                         'rule': 'the row already carried a channel; a second source never overwrites it'}
                conflicted += 1
            continue
        kind = r.get('channel_kind') or 'tv'
        pair = {'channel': ch, 'commentator': r.get('commentator_ar') or None, 'sources': [src['source'] or 'yla shoot'],
                'platform': None, 'tags': [{'origin': 'yla_shoot', 'source': src['source']}],
                'origin': 'yla_shoot', 'origin_set': ['yla_shoot'], 'source_label': src['source'],
                'channel_id': r.get('channel_id') or None, 'channel_id_source': r.get('channel_id_source') or None,
                'source_url': src['url'], 'checked_at': src['checked_at'], 'channel_kind': kind,
                'commentator_state': ('announced' if (r.get('commentator_ar') or '').strip()
                                      else (r.get('commentator_state') or None))}
        pair.update(alt)
        m.setdefault('pairs', []).append(pair)
        m.setdefault('broadcasts', []).append({'platform': None, 'channel': ch, 'channel_id': r.get('channel_id') or None,
                                               'commentator_ar': r.get('commentator_ar') or None,
                                               'channel_kind': kind, 'broadcast_scope': None, 'region': None,
                                               'state': 'single', 'origin': 'yla_shoot',
                                               'source': src['source'], 'source_url': src['url'],
                                               'checked_at': src['checked_at'],
                                               'commentator_state': ('announced' if (r.get('commentator_ar') or '').strip()
                                                                     else (r.get('commentator_state') or None)), **alt})
        m['channel_state'] = 'announced'
        if (r.get('commentator_ar') or '').strip():
            m['commentator_state'] = 'announced'
        elif r.get('commentator_state'):
            m['commentator_state'] = r['commentator_state']
        filled += 1
        if pair.get('channel_id') and pair['channel_id'] not in ids:
            m['channel_id_note'] = 'fill offered an id channels_frequencies.json does not hold; kept as channel_id_unresolved'
            pair['channel_id_unresolved'] = pair.pop('channel_id')
            for b in m.get('broadcasts') or []:
                if norm(b.get('channel')) == norm(ch) and b.get('channel_id') not in ids:
                    b['channel_id_unresolved'] = b.pop('channel_id')
        if alt:
            alternatives += 1
    # Owner 2026-12-07 (parent): the rows this merge filled earlier from a family row still carry that family as
    # their channel, and the fill never revisits a row that already has one. So the family claim is re-read for every
    # row and the family is taken back out: the name stays as a lead, nothing is printed, and the row says why.
    taken_back = 0
    for m in doc.get('matches') or []:
        name = current_channel(m)
        claim = fams.get((m.get('kickoff_utc'), norm(name))) if name else None
        if not claim:
            continue
        pairs = [p for p in m.get('pairs') or []
                 if p.get('origin') == 'yla_shoot' and norm(p.get('channel')) == norm(name)]
        casts = [b for b in m.get('broadcasts') or []
                 if b.get('origin') == 'yla_shoot' and norm(b.get('channel')) == norm(name)]
        if not pairs and not casts:
            continue
        m['pairs'] = [p for p in m.get('pairs') or [] if p not in pairs]
        m['broadcasts'] = [b for b in m.get('broadcasts') or [] if b not in casts]
        if norm(m.get('channel') or '') == norm(name):
            m['channel'] = None
        if norm(m.get('commentator_ar') or '') == norm(name):
            m['commentator_ar'] = None
        m['channel_level'] = claim[0]
        m['channel_lead'] = name
        m['channel_verification'] = claim[1]
        m['channel_state'] = 'family_only'
        taken_back += 1
    print('family taken back out of %d row(s) this merge had filled' % taken_back)

    print('fill: %d written | %d already agreed | %d conflicted | %d noted only | %d rows not found | %d alternatives | %d ids fixed'
          % (filled, agreed, conflicted, noted, missing, alternatives, idfix))
    print('family rows kept as a lead, never a channel: %d' % families)
    if write:
        # owner 2026-12-07: the fill adds pairs after refresh_channels.py has already reconciled kinds, so a row
        # that read 'none' when it had no channel line keeps that stale kind and a filter would hide it. The
        # reconcile runs here, in the writer, before the single save.
        try:
            import refresh_channels as _rc
            _k = _rc.reconcile_channel_kinds(doc)
            print('channel_kind reconciled after fill: %d changed, %d labels unresolved'
                  % (_k.get('changed', 0), len(_k.get('unresolved') or [])))
        except Exception as e:
            print('channel_kind reconcile after fill failed: %s' % e)
        changed, stamp = feed_stamp.save_feed(CH, doc)
        print('wrote match_channels.json, version marker %s (%s)'
              % (stamp, 'moved' if changed else 'unchanged: the write changed nothing'))
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""One deterministic name -> registry-id resolver, and the list of what it cannot resolve.

Owner 2026-12-07: 297 channel entries carried an id that channels_frequencies.json does not hold, so for nearly half the
file the app had nothing to resolve. The registry decides identity: a name matches a registry row only when the name,
after normalisation, is exactly the row's channel_ar, one of its aliases_ar, or its ledger_name. Nothing is fuzzy, no
nearest neighbour, no substring - a name that could be two channels stays unresolved and is printed, because a wrong id
attaches another channel's frequency and identity to a fixture.

A match also has to agree on kind: an app-only platform never resolves to a satellite row and the other way round.

Usage: resolve_channel_ids.py [--write] [--quiet]
"""
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_name_key as nk  # noqa: E402  one key for a channel name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REG = os.path.join(ROOT, 'channels_frequencies.json')
CH = os.path.join(ROOT, 'match_channels.json')

_DIACRITICS = dict.fromkeys(range(0x064B, 0x0653))


def norm(s):
    """The one channel-name key, from channel_name_key: the registry and this resolver never fold differently."""
    return nk.key(s)


def index_registry(path=REG):
    """normalised name -> [channel_id], for every name the registry publishes for a channel."""
    by_name = {}
    rows = json.load(open(path, encoding='utf-8')).get('channels') or []
    for c in rows:
        names = [c.get('channel_ar'), c.get('ledger_name'), c.get('channel_id')]
        names += list(c.get('aliases_ar') or [])
        for n in names:
            k = norm(n)
            if k:
                by_name.setdefault(k, set()).add(c['channel_id'])
    return {k: sorted(v) for k, v in by_name.items()}


def add_channel_ids(rows, reg_path=REG):
    """Put the registry's channel id on every row that names a channel, or say why it has none.

    Owner 2026-12-07 (parent): the app cannot pick a channel logo for a match in progress because the live row
    carries channel_ar and no id at all. The id is resolved here the same way the centre resolves it - the
    registry's own index, and only when exactly one row matches and that row is a real channel - so a name that
    matches two channels, or a row that is only a name with no line and no platform, leaves the id empty with the
    reason on the row rather than a guess.
    """
    try:
        by_name = index_registry(reg_path)
        rows_reg = json.load(open(reg_path, encoding='utf-8')).get('channels') or []
        by_id = {c['channel_id']: c for c in rows_reg if c.get('channel_id')}
    except (OSError, ValueError):
        return 0
    got = 0
    for r in rows:
        if not r.get('channel_ar') or r.get('channel_id'):
            continue
        cid, why = resolve({'channel': r['channel_ar']}, by_name, by_id)
        if cid:
            r['channel_id'] = cid
            r['channel_id_source'] = why
            got += 1
        else:
            r['channel_id_unresolved'] = why
    return got


def kind_of(by_id, cid):
    return (by_id.get(cid) or {}).get('kind')


def hollow(by_id, cid):
    """A registry row that is only a name: no satellite line, no platform, and no record of one being missing.

    Owner 2026-12-07: a source naming a package is not a channel. Resolving "beIN Sports" or "MBC" to a row like
    that published a name with no frequency and no way to watch, which reads as a channel rather than as a gap.

    the rule was written for a brand row, and it was reading a numbered channel the same
    way. beIN Xtra 5 is a channel a source names as a fixture's carrier; this repo simply holds no transponder line
    for it, and the book now says so in `line_not_recorded` with the reason on the row. A row that states why it
    carries no line is not hollow - it is a channel whose line nobody has recorded yet - and it resolves. A row that
    says nothing (بي إن سبورت, إم بي سي) is still only a name and still does not.
    """
    row = by_id.get(cid) or {}
    return (not (row.get('satellites') or []) and not row.get('platform')
            and not row.get('line_not_recorded'))


def resolve(entry, by_name, by_id):
    """(channel_id, basis) when exactly one registry row matches the entry's own name and kind, else (None, reason)."""
    names = [entry.get('channel'), entry.get('channel_id'), entry.get('channel_name')]
    want_kind = (entry.get('channel_kind') or '').strip() or None
    hits, ambiguous, wrong_kind = {}, [], []
    for n in names:
        k = norm(n)
        if not k:
            continue
        for cid in by_name.get(k) or []:
            if want_kind and kind_of(by_id, cid) and kind_of(by_id, cid) != want_kind:
                wrong_kind.append(cid)
                continue
            if hollow(by_id, cid):
                wrong_kind.append(cid)
                continue
            hits.setdefault(cid, norm(n))
    if len(hits) == 1:
        cid = next(iter(hits))
        return cid, 'exact registry name %r' % hits[cid]
    if len(hits) > 1:
        return None, 'the name matches %d registry channels (%s)' % (len(hits), ', '.join(sorted(hits)))
    if wrong_kind:
        only = sorted(set(wrong_kind))[0]
        if hollow(by_id, only):
            return None, ('the registry row %r is only a name: no satellite line and no platform, so it names no '
                          'channel a viewer can watch' % only)
        return None, 'only a %s row matches, and the entry is %s' % (only, want_kind)
    return None, 'no registry row publishes this name'


# The sentence a pair carries when it holds an id. It names the book the id came from and the name that matched,
# because a field that describes a row has to describe the row it is on: the layers that first saw the pair wrote
# "not a registry name, alias or key after folding, so no id is claimed" and nothing re-read it afterwards.
RESOLVED_STATE = "resolved from channels_frequencies.json: the registry knows this row's channel name %r"


def correct_stale_id_states(doc, by_id):
    """Every pair that holds an id the book knows stops claiming that no id is claimed.

    the layer that first saw a pair wrote down why it claimed no id, and nothing ever
    re-read that sentence when the id arrived - seven published pairs carried a `channel_id` beside "not a registry
    name, alias or key after folding, so no id is claimed". Resolving the pair again cannot fix it, because this
    script skips an entry that already holds a valid id; the sentence is corrected here instead, for every pair
    whose id the book knows. Returns how many were corrected.
    """
    cleaned = 0
    for row in doc.get('matches') or []:
        for e in (row.get('pairs') or []) + (row.get('broadcasts') or []):
            cid = e.get('channel_id')
            if not cid or cid not in by_id:
                continue
            state = str(e.get('channel_id_state') or '')
            if 'no id is claimed' in state or 'not a registry name' in state:
                e['channel_id_state'] = RESOLVED_STATE % (e.get('channel'),)
                e.pop('channel_id_unresolved', None)
                cleaned += 1
    return cleaned


def main(argv):
    write = '--write' in argv
    quiet = '--quiet' in argv
    by_name = index_registry()
    by_id = {c['channel_id']: c for c in json.load(open(REG, encoding='utf-8'))['channels']}
    doc = json.load(open(CH, encoding='utf-8'))
    fixed, unresolved = 0, {}
    for row in doc.get('matches') or []:
        for e in (row.get('pairs') or []) + (row.get('broadcasts') or []):
            cid = e.get('channel_id')
            if not e.get('channel') or (cid and cid in by_id):
                continue
            got, basis = resolve(e, by_name, by_id)
            if got:
                e['channel_id_previous'] = cid
                e['channel_id'] = got
                e['channel_id_source'] = 'resolve_channel_ids.py: %s' % basis
                e['channel_id_state'] = RESOLVED_STATE % (e.get('channel'),)
                e.pop('channel_id_unresolved', None)
                fixed += 1
            else:
                unresolved.setdefault((e.get('channel'), cid), []).append(row.get('match_key'))
    # the layer that first saw a pair wrote down why it claimed no id, and nothing ever
    # re-read that sentence when the id arrived - seven published pairs carried a `channel_id` beside "not a
    # registry name, alias or key after folding, so no id is claimed". The resolver skips an entry that already
    # holds a valid id, so the stale sentence could never be corrected by resolving it again; it is corrected here,
    # for every pair that holds an id the book knows.
    cleaned = correct_stale_id_states(doc, by_id)
    if write and (fixed or cleaned):
        changed, stamp = feed_stamp.save_feed(CH, doc, scope={'merged': False, 'by': 'resolve_channel_ids'})
        print('match_channels.json written, version marker %s (%s)' % (stamp, 'moved' if changed else 'unchanged'))
    print('resolved %d entries into a registry id | %d names stay unresolved | %d stale id states corrected'
          % (fixed, len(unresolved), cleaned))
    if not quiet:
        for (name, cid), keys in sorted(unresolved.items(), key=lambda kv: -len(kv[1])):
            print('  %-28s id=%-22s entries=%-3d  %s' % (name, cid, len(keys), ' / '.join(keys[:2])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

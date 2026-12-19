#!/usr/bin/env python3
"""Register the channels the TV guide names that the registry does not carry.

Owner 2026-12-12 (parent): the guide listed 231 distinct channels for one day and 19 of them were in the
registry. The other 212 were real channels with real names, and the choice was between dropping them and
naming their state: "we do not know this channel's platform" is a reason to say so, not a reason to hide the
channel. So each one gets a row with `platform: "unknown"` - never null, because a null is a value that says
nothing and the guard that refused the build was right to refuse a null - `in_our_data: false`, and the
source and the first time we saw it.

The id comes from the fold the whole repo already uses for a channel name (`channel_name_key.key`), so the
same spelling always lands on the same row and a second run adds nothing. A name whose key two different
names both claim is not registered: two channels under one id is the case that must be settled by a person.

Usage: register_discovered_channels.py [--write] [--json]
"""
import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_name_key as nk  # noqa: E402  one key for a channel name
import channel_listing_layer as cl  # noqa: E402  the fold identity is decided by, which drops the word sport

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')
LAYER = os.path.join(ROOT, 'pipeline', 'channel_listing_layer.json')
SOURCE = 'listing'
UNKNOWN_PLATFORM = 'unknown'


def layer_names(path=LAYER):
    """Every channel name the layer's cards carry, in the order they appear, without repeats."""
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return []
    seen, out = set(), []
    for row in doc.get('matches') or []:
        for ch in (row.get('channels') or []):
            nm = (ch.get('name') or '').strip() if isinstance(ch, dict) else ''
            if nm and nm not in seen:
                seen.add(nm)
                out.append(nm)
    return out


def _id_for(name, taken):
    """A registry id for a discovered name: ASCII, and never one the registry already carries.

    `channel_name_key.key` keeps the letters the name has, and the guide writes «Sport TV 1 (Å TV 1)», so a raw
    key carried `å` into an id field - tests/test_registry_ids.py::test_no_id_is_a_display_name pins ids to
    ASCII, and it was right to. Non-ASCII letters are dropped; if that leaves nothing, or the id is taken, a
    numeric suffix keeps it unique rather than merging two channels under one id.
    """
    base = ''.join(ch for ch in nk.key(name) if ch.isascii() and ch.isalnum()) or 'channel'
    cid, n = base, 2
    while cid in taken:
        cid = '%s%d' % (base, n)
        n += 1
    return cid


def known_keys(rows):
    """Every key the registry already publishes for a channel, so a name it knows is never registered twice.

    The fold here is `channel_listing_layer.channel_key`, not `channel_name_key.key`: identity is decided by
    the former, and it drops the word "sport", so «Bein Sport 1» folds onto the `beinsports1` row that already
    exists. Registering it under the canonical key instead put two rows on one folded name, which
    test_the_registry_folds_every_name_to_exactly_one_channel caught on 2026-12-12.
    """
    keys = set()
    for c in rows:
        for s in [c.get('channel_id'), c.get('channel_ar'), c.get('ledger_name')] + list(c.get('aliases_ar') or []):
            k = cl.channel_key(s)
            if k:
                keys.add(k)
    return keys


def discover(registry_doc, names, now=None):
    """(rows to add, names skipped because two of them fold to one key). Nothing is written here."""
    now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    rows = registry_doc.get('channels') or []
    have = known_keys(rows)
    taken = {c.get('channel_id') for c in rows if c.get('channel_id')}
    add, clash = [], []
    by_key = {}
    # Owner 2026-12-19 (parent 21:17 EET): «الصفر مالوش سبب» - `0 registered` is a result when every name is
    # already known and a defect when a filter eats them all, and both printed the same line. Each filter counts
    # what it dropped now, so the number comes with the reason it is zero.
    dropped = {'empty_key': 0, 'already_known': 0, 'clash': 0}
    for nm in names:
        k = cl.channel_key(nm)
        if not k:
            dropped['empty_key'] += 1
            continue
        if k in have:
            dropped['already_known'] += 1
            continue
        if k in by_key and by_key[k] != nm:
            clash.append((nm, by_key[k]))
            dropped['clash'] += 1
            continue
        by_key[k] = nm
        if k in taken:
            clash.append((nm, k))
            dropped['clash'] += 1
            continue
        cid = _id_for(nm, taken)
        taken.add(cid)
        add.append({
            'channel_id': cid,
            'channel_ar': nm,
            'kind': 'discovered',
            'platform': UNKNOWN_PLATFORM,
            'app_only': False,
            'in_our_data': False,
            'aliases_ar': [],
            'satellites': [],
            'source_count': 0,
            'discovered': {'source': SOURCE, 'first_seen': now,
                           'why': ('the guide listed this channel and the registry does not carry it; the platform is '
                                   'unknown, which is a state and not a null. `listing` is the degree of proof, not '
                                   'a source name: nothing here was verified')},
        })
    return add, clash, dropped


def registered_reason(names, add, dropped, registry_rows):
    """Why this run registered what it registered - and, when it registered nothing, why nothing.

    One of three, never a bare zero: `nothing_on_the_cards` (the layer named no channel at all), `all_names_already
    known` (every name folds onto a row the registry carries), or `names_filtered_out` (something was dropped for a
    reason other than being known). The oldest `first_seen` rides along with the second: if every name has been
    known since a year ago, the source is not bringing anything new, which is a different question from a reader
    that stopped working.
    """
    if not names:
        return {'registered_reason': 'nothing_on_the_cards', 'dropped': dropped}
    if add:
        return {'registered_reason': 'names_registered', 'dropped': dropped}
    if dropped.get('already_known') and not (dropped.get('empty_key') or dropped.get('clash')):
        oldest = min((str((c.get('discovered') or {}).get('first_seen') or '') for c in registry_rows
                      if (c.get('discovered') or {}).get('first_seen')), default=None)
        return {'registered_reason': 'all_names_already_known', 'dropped': dropped,
                'registry_oldest_first_seen': oldest}
    return {'registered_reason': 'names_filtered_out', 'dropped': dropped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--registry', default=REGISTRY)
    ap.add_argument('--layer', default=LAYER)
    a = ap.parse_args()
    doc = json.load(open(a.registry, encoding='utf-8'))
    names = layer_names(a.layer)
    add, clash, dropped = discover(doc, names)
    reason = registered_reason(names, add, dropped, doc.get('channels') or [])
    out = {'names_on_the_cards': len(names), 'registered': len(add), 'clashes': len(clash),
           **reason,
           'rows_before': len(doc.get('channels') or []), 'clash_names': clash[:20]}
    if a.write and add:
        doc.setdefault('channels', []).extend(add)
        doc['channels'].sort(key=lambda c: str(c.get('channel_id') or ''))
        # 2026-12-13 (owner): this wrote the registry with json.dump and stamped `updated` by hand, so the commit
        # that added M+ Vamos at 21:42:08Z moved `updated` and left `updated_at` standing at 20:30:00Z - the same
        # file naming two instants for one write, and a reader checking `updated_at` calling a current file stale.
        # save_feed moves every stamp name the file carries, together, and only when the body changed.
        # 2026-12-16 (parent): the rows grew and the counters did not. The served file carried 371 rows with
        # `counts.channels` 360 at 01:26Z, after this script had added eleven in two cycles - a counter describing a
        # different file than the one it ships with is the same defect as a stamp describing a different instant.
        # `recount` is the one rule for this block (`build_kingofsat_channels.recount`), not a second copy of it.
        from build_kingofsat_channels import recount
        recount(doc)
        from feed_stamp import save_feed
        save_feed(a.registry, doc)
        out['rows_after'] = len(doc['channels'])
        out['counts_channels'] = (doc.get('counts') or {}).get('channels')
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print('discovered: %d name(s) on the cards, %d registered, %d clash(es), registry %d -> %d'
              % (len(names), len(add), len(clash), out['rows_before'], out.get('rows_after', out['rows_before'])))
        # the reason travels in the log line the step record keeps, so a zero arrives with its cause
        print('  reason: %s · dropped: already_known %d, empty_key %d, clash %d%s'
              % (out.get('registered_reason'), dropped.get('already_known', 0), dropped.get('empty_key', 0),
                 dropped.get('clash', 0),
                 (' · registry oldest first_seen %s' % out['registry_oldest_first_seen'])
                 if out.get('registry_oldest_first_seen') else ''))
        for nm, other in clash[:20]:
            print('  CLASH %s (folds with %s)' % (nm, other))
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""Add one spelling to a channel's row in the registry, and let the one name writer recompute the index.

Owner 2026-12-15 (parent): «قنوات الكأس» is what the card prints and the registry carries the channel as
«الكأس 1» with «Al Kass One» among its aliases, so the card's spelling has to reach the registry as an alias of
the same row. The alternative - a fallback in the builder that takes a frequency from `channel_alt` - was measured
and refused: that field names a second station on the same fixture, and eight of the nine rows it would have
filled carried another broadcaster's transponder.

This is the only shape a spelling is added in: the row is named by `channel_id`, the spelling is added, and
`normalize_channel_names.apply()` rebuilds `name_index` and the derived counts from the rows, so the file cannot
end up claiming a name the index does not carry. `--write` goes through `feed_stamp.save_feed`, the one writer
that moves the file's stamp only when the body moved.

    python3 scripts/add_channel_alias.py --channel alkassone --alias "قنوات الكأس" --json
    python3 scripts/add_channel_alias.py --channel alkassone --alias "قنوات الكأس" --write
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import channel_name_key as nk  # noqa: E402
import normalize_channel_names as normalize  # noqa: E402

DEFAULT_FILE = os.path.join(os.path.dirname(HERE), 'channels_frequencies.json')


def add(doc, channel_id, alias):
    """Add `alias` to the row named `channel_id` and rebuild the index. Returns the report.

    A spelling the row already carries under the same key is not added twice, and a row the file does not carry
    raises instead of writing anything: a typo in the id must not become a silent no-op.
    """
    alias = str(alias or '').strip()
    if not alias:
        raise ValueError('an empty spelling is not an alias')
    rows = doc.get('channels') or []
    row = next((c for c in rows if str(c.get('channel_id') or '').strip() == str(channel_id or '').strip()), None)
    if row is None:
        raise KeyError('the registry carries no row with channel_id %r' % channel_id)
    wanted = nk.key(alias)
    carried = [n for n in [row.get('channel_ar'), row.get('ledger_name')] + list(row.get('aliases_ar') or [])
               if isinstance(n, str) and nk.key(n) == wanted]
    if carried:
        normalize.apply(doc)
        return {'channel_id': row.get('channel_id'), 'alias': alias, 'added': False,
                'already_carried_as': carried[0], 'resolves_to': nk.key(alias) and _resolves(doc, alias)}
    before = dict((doc.get('counts') or {}))
    row['aliases_ar'] = list(row.get('aliases_ar') or []) + [alias]
    normalize.apply(doc)
    return {'channel_id': row.get('channel_id'), 'alias': alias, 'added': True,
            'already_carried_as': None, 'resolves_to': _resolves(doc, alias),
            'names_before': before.get('names'), 'names_after': (doc.get('counts') or {}).get('names')}


def remove(doc, channel_id, alias):
    """Take one spelling off a row and rebuild the index. The undo of `add`, and the repair of a wrong add.

    A spelling the row does not carry is not an error the file should swallow: it comes back in the report as
    `removed: False` with what the row does carry, so a caller can see the difference between "already gone" and
    "removed now" without reading the file.
    """
    alias = str(alias or '').strip()
    if not alias:
        raise ValueError('an empty spelling is not an alias')
    rows = doc.get('channels') or []
    row = next((c for c in rows if str(c.get('channel_id') or '').strip() == str(channel_id or '').strip()), None)
    if row is None:
        raise KeyError('the registry carries no row with channel_id %r' % channel_id)
    aliases = list(row.get('aliases_ar') or [])
    kept = [a for a in aliases if not (isinstance(a, str) and a.strip() == alias)]
    row['aliases_ar'] = kept
    normalize.apply(doc)
    return {'channel_id': row.get('channel_id'), 'alias': alias, 'removed': len(kept) != len(aliases),
            'aliases_ar': kept, 'resolves_to': _resolves(doc, alias)}


def apply_set_fields(doc, ops):
    """Set-only corrections from a `channel-registry-patch/1` op list (`kind: set_fields`).

    The channels lane prepares a patch as data and has no way to push it, so the ops are applied here, by the one
    script that writes a spelling onto a row. Each change states the field and the value it must end at (`to`), not
    a delta: a `to` applied twice leaves the file where one application left it, and a row the file does not carry
    raises instead of being skipped. `from` is the lane's record of the state it wrote against: a difference is
    reported, never enforced.
    """
    rows = doc.get('channels') or []
    by_id = {str(c.get('channel_id') or '').strip(): c for c in rows}
    notes, drift, changed = [], [], 0
    for op in ops or []:
        kind = str(op.get('kind') or 'set_fields')
        if kind != 'set_fields':
            raise ValueError('unknown op kind %r' % kind)
        cid = str(op.get('channel_id') or '').strip()
        row = by_id.get(cid)
        if row is None:
            raise KeyError('the registry carries no row with channel_id %r' % cid)
        for change in op.get('changes') or []:
            field = str(change.get('field') or '').strip()
            if not field:
                raise ValueError('%s: a change with no field' % cid)
            before = row.get(field)
            if change.get('from') is not None and before != change.get('from'):
                drift.append({'channel_id': cid, 'field': field,
                              'the_patch_wrote_against': change.get('from'), 'found': before})
            if before != change.get('to'):
                row[field] = change.get('to')
                changed += 1
                notes.append('%s %s: set' % (cid, field))
    normalize.apply(doc)
    return {'changed': changed, 'notes': notes, 'from_did_not_match': drift,
            'names': (doc.get('counts') or {}).get('names'),
            'name_keys': (doc.get('counts') or {}).get('name_keys'),
            'groups': (doc.get('counts') or {}).get('name_groups_with_more_than_one_spelling')}


def _resolves(doc, name):
    by_key, _conflicts = nk.index(doc.get('channels') or [])
    return by_key.get(nk.key(name))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--channel', help='the channel_id the spelling belongs to')
    ap.add_argument('--alias', help='the spelling to add or remove, as the source prints it')
    ap.add_argument('--patch', help='a channel-registry-patch/1 file whose set_fields ops are applied in order')
    ap.add_argument('--remove', action='store_true', help='take the spelling off the row instead of adding it')
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    with open(a.file, encoding='utf-8') as f:
        doc = json.load(f)
    if a.patch:
        with open(a.patch, encoding='utf-8') as f:
            report = apply_set_fields(doc, (json.load(f) or {}).get('ops'))
    elif a.channel and a.alias:
        report = remove(doc, a.channel, a.alias) if a.remove else add(doc, a.channel, a.alias)
    else:
        raise SystemExit('either --patch, or --channel with --alias')
    if a.write:
        import feed_stamp  # noqa: PLC0415
        changed, stamp = feed_stamp.save_feed(a.file, doc)
        report['written'] = {'changed': changed, 'stamp': stamp}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        if a.patch:
            print('changed %(changed)d field(s) | names %(names)s | name_keys %(name_keys)s | groups %(groups)s'
                  % report)
            if report['from_did_not_match']:
                print('from did not match on %d change(s)' % len(report['from_did_not_match']))
        elif a.remove:
            print('%s: %r -> %s (resolves to %s)'
                  % (report['channel_id'], report['alias'],
                     'removed' if report['removed'] else 'was not on the row', report['resolves_to']))
        else:
            print('%s: %r -> %s (resolves to %s)'
                  % (report['channel_id'], report['alias'], 'added' if report['added'] else 'already carried',
                     report['resolves_to']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""One key per channel name: a spelling that folds onto a name the row already publishes is not kept twice.

Owner 2026-12-10 (parent): a channel is one channel, so it has one key, one display name, and every other
spelling it is written in is an alias on that same row. Today the registry publishes 280 names for 75
channels, and 52 of them are groups of spellings that fold onto one key and differ only before the fold -
«BEIN SPORTS XTRA 1», «beIN SPORTS XTRA 1» and the row's own `beinsportsxtra1` are one channel written three
ways. A consumer that keys a channel by its name therefore sees the same channel under more than one key.

The rule, applied to every row (no channel is named here by hand):

  * the display name is `channel_ar` and it does not change - one row per channel already, pinned by
    tests/test_channels_frequencies_schema.py:test_a_channel_has_one_name;
  * a ledger name or an alias whose key is the display name's key, or the key of a spelling already kept on
    this row, is the same name written twice and is dropped;
  * a spelling with its own key stays, as an alias, in the order it was published;
  * the row carries `name_key` (its display name's key) and the file carries `name_index` (every published
    name's key -> channel_id), so a consumer reads one index instead of rebuilding the fold;
  * a key two rows both claim is not merged and not dropped: it is written into `name_conflicts` and the
    run says so, because two channels under one name is a fact a person has to settle.

Usage: normalize_channel_names.py [--write] [--json] [--file channels_frequencies.json]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_name_key as nk  # noqa: E402  one key for a channel name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FILE = os.path.join(ROOT, 'channels_frequencies.json')


def measure(rows):
    """What the file publishes today: names, keys, and the keys carrying more than one spelling."""
    names, groups = 0, {}
    for row in rows:
        for _, name in nk.published_names(row):
            names += 1
            groups.setdefault(nk.key(name), set()).add(name)
    multi = {k: sorted(v) for k, v in groups.items() if len(v) > 1}
    return {'names': names, 'keys': len(groups), 'groups_with_more_than_one_spelling': len(multi),
            'groups': multi}


def _script(name):
    """Which script a spelling is written in. Latin and Arabic are two keys for the same channel to a reader that
    folds them, and two different strings to a reader that does not."""
    return 'ar' if any('\u0600' <= ch <= '\u06ff' for ch in name) else 'lat'


def normalize_row(row):
    """(changed, dropped) - the row's spellings reduced to one per key, the display name untouched.

    2026-12-14 (parent): the app resolves a frequency by channel name from `channel_ar` + `aliases_ar` with a raw
    string match, so a Latin spelling of an Arabic channel is the only key that reader has. Folding it onto the
    Arabic name and dropping it left «أون سبورت» on the phone written as «ON Sport» with no frequency behind it. One
    spelling per key still holds inside one script; across scripts both spellings are kept, because they are two
    keys to two different readers.
    """
    display = row.get(nk.DISPLAY_FIELD)
    if not isinstance(display, str) or not display.strip():
        return False, []
    # 2026-12-15: one spelling per key holds inside one script, and the script that decides is the one the two
    # spellings are written in - not the display name's. Comparing every alias to the display kept «Al Kass One»
    # beside «Alkass One» on one latin row and made the row publish two spellings of one key. The same string twice
    # is not two spellings (a row whose ledger name and alias are the same Latin name publishes that name once to a
    # reader keying by name), so the comparison is on the string, not only on the key.
    seen = {(nk.key(display), _script(display)): display}
    kept, dropped = [], []
    # 2026-12-15 (owner): the app resolves a frequency by the raw name the card prints, so a spelling that comes
    # off a card stays in `aliases_ar` even when its key folds onto another spelling on the same row - the fold is
    # this repo's rule, the raw string is the app's. The row names those spellings in `aliases_raw_match`, which is
    # the only exception here and is written by hand on the row, never inferred.
    raw_match = {str(a) for a in (row.get('aliases_raw_match') or []) if isinstance(a, str)}
    for name in row.get('aliases_ar') or []:
        k = nk.key(name) if isinstance(name, str) else ''
        if not k:
            dropped.append(name)
            continue
        slot = (k, _script(name))
        first = seen.get(slot)
        if first is not None and str(first).lower() != str(name).lower() and name not in raw_match:
            dropped.append(name)
            continue
        seen[slot] = name
        kept.append(name)
    # a ledger name is not an alias, but it is the same name: if a different spelling of the ledger's own key and
    # script sits in the aliases, the alias is the duplicate that goes, because the ledger name is the one the
    # matcher reads. The identical string stays: it is the only spelling the app's raw name match has.
    ledger = row.get('ledger_name') or ''
    ledger_slot = (nk.key(ledger), _script(ledger))
    if ledger_slot[0]:
        kept = [a for a in kept
                if (nk.key(a), _script(a)) != ledger_slot or str(a).lower() == str(ledger).lower()
                or a in raw_match]
    changed = kept != (row.get('aliases_ar') or [])
    if 'aliases_ar' in row or kept:
        row['aliases_ar'] = kept
    row['name_key'] = nk.key(display)
    return changed, dropped


def apply(doc):
    """Normalise every row in place and return the report of what changed."""
    rows = doc.get('channels') or []
    before = measure(rows)
    changed_rows, dropped = [], []
    for row in rows:
        changed, gone = normalize_row(row)
        if changed:
            changed_rows.append(row.get('channel_id'))
        dropped += [{'channel_id': row.get('channel_id'), 'alias': a} for a in gone if isinstance(a, str)]
    by_key, conflicts = nk.index(rows)
    doc['name_index'] = dict(sorted(by_key.items()))
    if conflicts:
        doc['name_conflicts'] = {k: v for k, v in sorted(conflicts.items())}
    else:
        doc.pop('name_conflicts', None)
    after = measure(rows)
    counts = doc.get('counts') or {}
    counts['names'] = after['names']
    counts['name_keys'] = after['keys']
    counts['name_groups_with_more_than_one_spelling'] = after['groups_with_more_than_one_spelling']
    doc['counts'] = counts
    return {'before': {k: v for k, v in before.items() if k != 'groups'},
            'after': {k: v for k, v in after.items() if k != 'groups'},
            'groups_before': before['groups'], 'groups_after': after['groups'],
            'rows_with_an_alias_removed': len(changed_rows), 'rows_aliases_changed': changed_rows,
            'aliases_removed': dropped, 'name_conflicts': conflicts}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=DEFAULT_FILE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    with open(a.file, encoding='utf-8') as f:
        doc = json.load(f)
    report = apply(doc)
    if a.write:
        # a published file is written by the one stamp writer: the marker moves only when the body does, and
        # `built_from_sha` names the code that wrote the bytes (the rule every other writer of this file follows).
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import feed_stamp  # noqa: PLC0415
        changed, stamp = feed_stamp.save_feed(a.file, doc)
        report['written'] = {'changed': changed, 'stamp': stamp}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print('names %d -> %d | keys %d -> %d | groups of spellings that fold together %d -> %d'
              % (report['before']['names'], report['after']['names'], report['before']['keys'],
                 report['after']['keys'], report['before']['groups_with_more_than_one_spelling'],
                 report['after']['groups_with_more_than_one_spelling']))
        print('rows whose alias list changed: %d | aliases removed: %d | keys two rows claim: %d'
              % (report['rows_with_an_alias_removed'], len(report['aliases_removed']),
                 len(report['name_conflicts'])))
        # 2026-12-16 (parent 12:05 Cairo): the count alone left three runs unable to act - refresh-channels-frequencies
        # n125 and n126 both stopped on `keys two rows claim` with no key named, and the only way to find it was to
        # rebuild the file. The conflict already carries the key and the rows; print it.
        if report['name_conflicts']:
            print('the keys two rows claim, named:')
            _c = report['name_conflicts']
            _pairs = list(_c.items()) if isinstance(_c, dict) else [(str(x), '') for x in _c]
            for _k, _rows in _pairs[:20]:
                print('  %s: %s' % (_k, ', '.join(_rows) if isinstance(_rows, list) else _rows))
    return 0 if not report['name_conflicts'] else 2


if __name__ == '__main__':
    sys.exit(main())

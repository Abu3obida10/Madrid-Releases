#!/usr/bin/env python3
"""Fold a row that is only a second spelling of another channel into that channel's alias list.

Owner 2026-12-14 (main): `beinsportsenglish2` was added as its own row carrying `duplicate_of: beinsports2en`. The
two rows are one channel - the file's own note says so - but the second row claimed a key of its own, and
`tests.test_channel_names_one_key` refused every write of `channels_frequencies.json` with "keys two rows claim: 1"
(workflow run 82, step 4, exit 2). The registry then stood still for eighteen hours.

The fix is the file's rule, not the guard's: one channel is one row, so the spelling goes on the surviving row's
alias list and the duplicate row goes. The name index follows, because a spelling that maps to a row that no longer
exists is the same defect one indirection later.

    python3 scripts/fold_a_second_spelling_into_its_channel.py           # report only
    python3 scripts/fold_a_second_spelling_into_its_channel.py --go      # write channels_frequencies.json
"""
import argparse
import datetime as dt
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import channel_name_key as nk  # noqa: E402  the one key rule the registry's guard uses

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'channels_frequencies.json')


def fold(doc, now=None):
    """Return (doc, folds). Every row whose `duplicate_of` names a row in the file is folded into it."""
    channels = doc.get('channels') or []
    by_id = {r.get('channel_id'): r for r in channels if isinstance(r, dict) and r.get('channel_id')}
    index = doc.get('name_index') or {}
    folds = []
    keep = []
    for r in channels:
        target_id = str(r.get('duplicate_of') or '').strip()
        if not target_id or target_id not in by_id:
            keep.append(r)
            continue
        target = by_id[target_id]
        spelling = str(r.get('channel_id') or '').strip()
        aliases = target.setdefault('aliases_ar', [])
        # The row may not publish two spellings that fold onto one key: the guard reads that as one channel counted
        # twice. `BeIn Sports English 2` was already on this row, and the raw id folds onto the same key, so the id
        # is only written when the row does not already publish that key under another spelling.
        published = set()
        for name in [target.get('channel_ar'), target.get('ledger_name')] + list(aliases):
            if str(name or '').strip():
                published.add(nk.key(str(name).strip()))
        added = []
        for name in [r.get('ledger_name'), r.get('channel_ar'), spelling] + list(r.get('aliases_ar') or []):
            name = str(name or '').strip()
            if not name or name in aliases:
                continue
            if nk.key(name) in published:
                continue
            aliases.append(name)
            published.add(nk.key(name))
            added.append(name)
        folds.append({'folded': spelling, 'into': target_id, 'aliases_added': added,
                      'name_key': r.get('name_key')})
        for key_name, value in list(index.items()):
            if value == spelling:
                index[key_name] = target_id
    doc['channels'] = keep
    # The index the file publishes is the index the rule builds from the rows it still has: a spelling that maps to
    # a row that went is the same defect one indirection later, and a hand-edited index is a second implementation
    # of the key rule. `channel_name_key.index` is the rule's own.
    built, _dupes = nk.index(keep)
    doc['name_index'] = dict(sorted(built.items()))
    index = doc['name_index']
    if folds:
        note = doc.setdefault('recent_changes', {})
        if isinstance(note, dict):
            note['folded_second_spellings'] = (
                '%d row(s) that were only a second spelling of another channel were folded into that channel\'s '
                'alias list: one channel is one row, and a second row claiming the same key stops every write'
                % len(folds))
        stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')
        doc['generated_at'] = stamp
        counts = doc.get('counts')
        if isinstance(counts, dict):
            counts['channels'] = len(keep)
    return doc, folds


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--go', action='store_true')
    ap.add_argument('--path', default=PATH)
    a = ap.parse_args(argv)
    with io.open(a.path, encoding='utf-8') as fh:
        doc = json.load(fh)
    doc, folds = fold(doc)
    for f in folds:
        print('folded %s into %s (aliases added: %s)' % (f['folded'], f['into'], ', '.join(f['aliases_added']) or '-'))
    if not folds:
        print('nothing to fold: no row carries a duplicate_of that names a row in this file')
        return 0
    if not a.go:
        print('dry run: %d row(s) would be folded. Pass --go to write %s' % (len(folds), a.path))
        return 0
    with io.open(a.path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('wrote %s: %d row(s) folded' % (a.path, len(folds)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

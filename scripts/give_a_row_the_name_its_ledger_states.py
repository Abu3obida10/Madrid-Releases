#!/usr/bin/env python3
"""A row the ledger names is never published with no name at all.

parent instructed, 2026-12-17: "a name that exists in any field is not published as null". Measured on the
published registry, three rows carried `channel_ar: null` while the ledger beside them carried the name:
`saudisport1`, `saudisport2` and `saudisport3` (`ledger_name` Saudi Sport 1/2/3), each with a whole sourced
transponder on Badr 8 26.0E 12150.4 H. The guide could not name a channel it carries on a satellite.

So the row publishes the ledger's name and says where that name came from: `channel_ar_source: 'ledger_fallback'`.
The mark is the point - an English name with that mark is a name waiting for its Arabic one, not a name somebody
made up, and the first time a source states the Arabic the mark is what shows the change.

Usage: give_a_row_the_name_its_ledger_states.py [--write]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import normalize_channel_names as normalize  # noqa: E402  rebuilds name_index from the rows

REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')
MARK = 'ledger_fallback'


def apply(doc):
    """Give every unnamed row the name its ledger states. Returns the rows it touched."""
    touched = []
    for row in doc.get('channels') or []:
        if str(row.get('channel_ar') or '').strip():
            continue
        ledger = str(row.get('ledger_name') or '').strip()
        if not ledger:
            # nothing to publish: the row says so in its own field rather than wearing an invented name
            row['channel_ar_source'] = 'no_name_anywhere'
            continue
        row['channel_ar'] = ledger
        row['channel_ar_source'] = MARK
        touched.append({'channel_id': row.get('channel_id'), 'channel_ar': ledger})
    if touched:
        normalize.apply(doc)
    return touched


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    with open(REGISTRY, encoding='utf-8') as f:
        doc = json.load(f)
    touched = apply(doc)
    print('named from the ledger: %d row(s)' % len(touched))
    for t in touched:
        print('  %s -> %r' % (t['channel_id'], t['channel_ar']))
    if not args.write:
        print('dry run: pass --write to publish')
        return 0
    # Owner 2026-12-19 (parent 19:33 EET): the registry is a published file, so it is written through the one
    # writer every published file goes through - that is where the Latin-digit conversion and the write stamp live.
    import feed_stamp
    changed, stamp = feed_stamp.save_feed(REGISTRY, doc)
    print('written: %s (changed=%s, stamp=%s)' % (REGISTRY, changed, stamp))
    return 0


if __name__ == '__main__':
    sys.exit(main())

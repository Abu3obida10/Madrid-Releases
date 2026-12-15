#!/usr/bin/env python3
"""Give the documents already published the satellite line their channel resolves to.

The details builder writes `channel.tuning` (the registry line for the channel the card names) from the moment
this was added, but a document is only rewritten when its fixture is rebuilt - and a fixture that has finished is
not rebuilt again. Measured on `match_details/` at 2026-12-15T01:40Z: 1332 documents, 873 of them carry a
`channel` block, and exactly 1 carried the line (the one fixture rebuilt after the change). The cards for the
finished matches are the ones a reader opens after the fact, so they are backfilled here once, by the same
resolver the builder uses.

Two rules keep this a repair rather than a second writer:

  * the line comes from `build_match_details_feed.tuning_from_the_registry`, so a name the registry does not carry
    stays null with the same `tuning_absent` reason the builder would have written - no second matcher;
  * a document whose block would not change is not written at all, and a document is re-serialised exactly as the
    builder serialises it (`indent=1`, `ensure_ascii=False`), so the diff on a published file is the added field
    and nothing else. That round-trip is pinned by a test.

    python3 scripts/backfill_channel_tuning.py --json            # measure
    python3 scripts/backfill_channel_tuning.py --write --json    # repair
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_match_details_feed as feed  # noqa: E402

ROOT = os.path.dirname(HERE)
DEFAULT_DIR = os.path.join(ROOT, 'match_details')
DEFAULT_REGISTRY = os.path.join(ROOT, 'channels_frequencies.json')


def load_registry(path):
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    rows = doc.get('channels') or []
    import channel_name_key as nk
    by_key, _conflicts = nk.index(rows)
    return (by_key, {c.get('channel_id'): c for c in rows})


def document_files(directory):
    out = []
    for path in sorted(glob.glob(os.path.join(directory, '*.json'))):
        if os.path.basename(path) == 'index.json':
            continue
        out.append(path)
    return out


def backfill(directory, registry, write=False, limit=None):
    """Add the line to every published document that states a channel. Returns the counts, and the files."""
    report = {'documents': 0, 'with_a_channel_block': 0, 'already_had_the_key': 0, 'changed': 0,
              'named_no_channel': 0, 'now_with_a_line': 0, 'now_null': 0, 'null_reasons': {},
              'without_a_channel_block': 0,
              'unreadable': 0, 'files': []}
    for path in document_files(directory):
        if limit is not None and report['documents'] >= limit:
            break
        report['documents'] += 1
        try:
            with open(path, encoding='utf-8') as f:
                raw = f.read()
            doc = json.loads(raw)
        except Exception:
            report['unreadable'] += 1
            continue
        channel = doc.get('channel')
        if not isinstance(channel, dict) or not channel:
            report['without_a_channel_block'] += 1
            continue
        report['with_a_channel_block'] += 1
        if not str(channel.get('name_ar') or '').strip():
            # A block that states a state and no channel ("box_overdue", "not_read") names nothing to tune to, and
            # a `tuning: null` there would answer a question the card does not ask. Left byte for byte.
            report['named_no_channel'] += 1
            continue
        had_key = 'tuning' in channel
        if had_key:
            report['already_had_the_key'] += 1
        name = str(channel.get('name_ar') or '').strip()
        line, why = feed.tuning_from_the_registry(name, registry=registry)
        before = json.dumps({k: channel.get(k) for k in ('tuning', 'tuning_absent')}, sort_keys=True)
        channel['tuning'] = line
        if line is None:
            channel['tuning_absent'] = why
        else:
            channel.pop('tuning_absent', None)
        after = json.dumps({k: channel.get(k) for k in ('tuning', 'tuning_absent')}, sort_keys=True)
        if line is None:
            report['now_null'] += 1
            report['null_reasons'][why] = report['null_reasons'].get(why, 0) + 1
        else:
            report['now_with_a_line'] += 1
        if after == before and had_key:
            continue
        report['changed'] += 1
        report['files'].append(os.path.basename(path))
        if write:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(json.dumps(doc, ensure_ascii=False, indent=1))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=DEFAULT_DIR)
    ap.add_argument('--registry', default=DEFAULT_REGISTRY)
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    registry = load_registry(a.registry)
    report = backfill(a.dir, registry, write=a.write, limit=a.limit)
    if a.json:
        head = {k: v for k, v in report.items() if k != 'files'}
        head['first_files'] = report['files'][:5]
        print(json.dumps(head, ensure_ascii=False, indent=1))
    else:
        print('documents %(documents)d | with a channel block %(with_a_channel_block)d | changed %(changed)d'
              % report)
        print('now with a line %(now_with_a_line)d | null %(now_null)d %(null_reasons)s' % report)
    return 0


if __name__ == '__main__':
    sys.exit(main())

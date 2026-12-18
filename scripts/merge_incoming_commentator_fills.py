#!/usr/bin/env python3
"""Merge every commentator fill that has arrived, then get out of the way.

Owner 2026-12-15 15:04 Cairo (parent): `merge_a_commentator_fill.py` carried the right rule and its own test, and
nothing called it. `grep` for it across every `.yml`, `.py` and `.md` on `main` returned the test file and itself.
So `pipeline/commentator_fill.json` - the ONE file the centre reads for commentator names - was updated by hand: it
sat at `generated_at 2026-12-14T20:24:43Z` with a newest `read_at` of `2026-12-15T02:01:14Z` while four fills read
after that were delivered and never reached it. Every read after 02:01Z was invisible to the card, and the row it
should have named kept a read age of 93 hours.

This is the missing caller. It walks the inbox, merges each fill through `merge_a_commentator_fill.merge` - so the
rule stays in one place: keyed by `match_key`, a newer `read_at` wins, a null never erases a name - and then moves
the file it consumed into the done directory, so a second run over the same inbox is a no-op rather than a
duplicate entry in `merged_fills`.

Oldest first. Two fills for one fixture in one batch must land in the order they were read, or the older one wins by
being applied last.
"""
import argparse
import datetime as dt
import json
import os
import shutil

import merge_a_commentator_fill as one


def fill_read_at(doc):
    """The newest read inside a fill, which is what orders two fills against each other."""
    stamps = [str(r.get('read_at') or '') for r in (doc.get('rows') or []) if isinstance(r, dict)]
    stamps += [str(s.get('read_at') or '') for r in (doc.get('rows') or []) if isinstance(r, dict)
               for s in (r.get('sources') or []) if isinstance(s, dict)]
    stamps = [s for s in stamps if s]
    return max(stamps) if stamps else str(doc.get('generated_at') or '')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--inbox', default=os.path.join('pipeline', 'commentator_fills'))
    ap.add_argument('--into', default=os.path.join('pipeline', 'commentator_fill.json'))
    ap.add_argument('--done', default=None, help='where a consumed fill is moved; defaults to <inbox>/merged')
    a = ap.parse_args(argv)
    # 2026-12-18 (parent 18:28 EET): a consumed fill was MOVED to `<inbox>/merged`, which in git is a deletion plus
    # an untracked addition - so the centre lane's tree was dirty at push time and push.sh refused every attempt with
    # `refusing to push: uncommitted: pipeline/commentator_fills/cmt-fill-...json`, four attempts, and the centre
    # stayed at 15:54:33Z while five fixtures were in play. The inbox is tracked and this lane is the one that
    # consumes it, so the fill is now marked in place: `consumed_at` + `merged_into`, staged by this lane. Nothing
    # leaves the tree, so nothing has to be declared, and a fill cannot be merged twice because the mark is read.
    done = a.done
    try:
        names = sorted(n for n in os.listdir(a.inbox) if n.endswith('.json'))
    except OSError:
        print('commentator fills: no inbox at %s, nothing to merge (0 fills)' % a.inbox)
        return 0
    if not names:
        print('commentator fills: inbox %s is empty, nothing to merge (0 fills)' % a.inbox)
        return 0
    loaded, consumed = [], []
    for n in names:
        try:
            with open(os.path.join(a.inbox, n), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            print('::warning::commentator fills: %s could not be read (%s) - left in the inbox' % (n, e))
            continue
        if isinstance(doc, dict) and doc.get('consumed_at'):
            consumed.append(n)
            continue
        loaded.append((fill_read_at(doc), n))
    if consumed:
        print('commentator fills: %d fill(s) already consumed, not merged again' % len(consumed))
    loaded.sort()
    try:
        with open(a.into, encoding='utf-8') as fh:
            current = json.load(fh)
    except (OSError, ValueError):
        # a first run with no target yet: the fill is the file, and nothing is lost by starting from it.
        current = {'schema': 'commentator-fill/2', 'rows': [], 'summary': {}}
        print('commentator fills: %s did not exist, starting it from the first fill' % a.into)
    merged = 0
    for stamp, n in loaded:
        try:
            with open(os.path.join(a.inbox, n), encoding='utf-8') as fh:
                incoming = json.load(fh)
        except (OSError, ValueError):
            continue
        current, counts = one.merge(current, incoming)
        incoming['consumed_at'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        incoming['merged_into'] = a.into
        if done:
            os.makedirs(done, exist_ok=True)
            with open(os.path.join(done, n), 'w', encoding='utf-8') as fh:
                json.dump(incoming, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(a.inbox, n), 'w', encoding='utf-8') as fh:
            json.dump(incoming, fh, ensure_ascii=False, indent=1)
        merged += 1
        print('merged %s (read_at %s): added %d updated %d kept %d | rows %d named %d'
              % (n, stamp, counts['added'], counts['updated'], counts['kept'], counts['rows'], counts['named']))
    with open(a.into, 'w', encoding='utf-8') as fh:
        json.dump(current, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('commentator fills: %d fill(s) merged into %s, moved to %s' % (merged, a.into, done))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

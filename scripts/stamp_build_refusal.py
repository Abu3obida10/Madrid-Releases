#!/usr/bin/env python3
"""Make a refused build visible in the served file instead of a silent revert.

2026-12-10: the guard refused 23 builds in six hours and nobody knew, because a refusal is one line -
`git checkout -q -- expected_lineups.json` - and the run stays green. A guard that freezes the feed silently is a
freeze, not a guard.

So the refusal is written where the freeze is: `last_build_refused` inside expected_lineups.json names when the
refusal started, how many published fixtures with an XI the build kept, how many it had to keep, and which ones it
lost with the reason the guard already computes, and the causes it sorted them into - a build that ran out of page
budget is not a source that gave nothing. A reader of the file sees that the served copy is frozen and why.

The key is only rewritten when the verdict changes. The same refusal every cycle leaves the first `since` standing
and does not commit the file again; the red run carries the ongoing news. A passing build removes the key, so the
key's presence is the claim "the file you are reading is not this cycle's build".

2026-12-11 (parent): the same file carries the uniform `write_attempt` block every guard in this repo writes, so one
reader can ask one question of every published file. Because this script only rewrites the file when the verdict
changes, `refusals` here counts verdict changes rather than cycles, and `since` - not `refusals` - is what says how
long the file has been frozen. `non_null` is the fixture count the guard itself compares, named in `why`.
"""
import argparse
import json
import os
import sys

from write_attempt import KEY as ATTEMPT_KEY, nonnull, write_attempt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = 'last_build_refused'
VERDICT_FIELDS = ('kept', 'expected', 'comparable', 'not_read_this_cycle', 'lost', 'lost_by_cause',
                  'reasons')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def dump(doc, path, trailing_newline):
    body = json.dumps(doc, ensure_ascii=False, indent=1)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(body + ('\n' if trailing_newline else ''))


def same_verdict(a, b):
    """The same refusal: the same counts and the same lost fixtures. `at` is deliberately not compared."""
    return all(a.get(k) == b.get(k) for k in VERDICT_FIELDS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default=os.path.join(ROOT, 'expected_lineups.json'))
    ap.add_argument('--record', required=True, help='the JSON the guard wrote with --record')
    a = ap.parse_args()
    doc = load(a.file)
    rec = load(a.record)
    prev = doc.get(KEY)
    trailing_newline = False
    with open(a.file, 'rb') as f:
        trailing_newline = f.read().endswith(b'\n')

    if rec.get('ok'):
        if prev is None:
            print('stamp: the build passed and no refusal is recorded; nothing to change')
            return 0
        del doc[KEY]
        write_attempt(doc, nonnull(doc), False, path=a.file)
        dump(doc, a.file, trailing_newline)
        print('stamp: the build passed; %s removed, the served file is this cycle\'s build' % KEY)
        return 0

    new = {
        'since': (prev or {}).get('since') or rec.get('at'),
        'at': rec.get('at'),
        'kept': rec.get('kept'),
        'expected': rec.get('expected'),
        'comparable': rec.get('comparable', rec.get('expected')),
        'not_read_this_cycle': rec.get('not_read_this_cycle') or 0,
        'not_in_centre': rec.get('not_in_centre') or 0,
        'centre_in_window': rec.get('centre_in_window'),
        'centre_in_window_prev': rec.get('centre_in_window_prev'),
        'lost': rec.get('lost') or [],
        'lost_by_cause': rec.get('lost_by_cause') or {},
        'reasons': (rec.get('reasons') or [])[:10],
    }
    if prev is not None and same_verdict(prev, new):
        print('stamp: still refused for the same reason since %s (kept %s of %s); file unchanged'
              % (prev.get('since'), new['kept'], new['expected']))
        return 0
    doc[KEY] = new
    _previous = (doc.get(ATTEMPT_KEY) or {}).get('refusals') if isinstance(doc.get(ATTEMPT_KEY), dict) else None
    try:
        _refusals = int(_previous or 0) + 1
    except (TypeError, ValueError):
        _refusals = 1
    write_attempt(doc, new['comparable'], True, before=new['expected'], refusals=_refusals, path=a.file,
                  since=new['since'],
                  why='fixtures with an XI: kept %s of %s' % (new['kept'], new['expected']))
    dump(doc, a.file, trailing_newline)
    print('stamp: wrote %s: kept %s of %s, lost %s %s since %s'
          % (KEY, new['kept'], new['expected'], len(new['lost']), new['lost_by_cause'] or '', new['since']))
    return 0


if __name__ == '__main__':
    sys.exit(main())

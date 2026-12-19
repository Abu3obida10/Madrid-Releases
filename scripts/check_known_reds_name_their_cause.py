#!/usr/bin/env python3
"""Every red this lane records says why it is red, and who is fixing it.

Owner 2026-12-19 (parent): "12 سطر - كل واحد جنبه سطر سبب ومين المسؤول". `scripts/guards_baseline.json`
records the guards that are red on a healthy tree, and until today an entry was an exit code and a first
line of output - a name with no reason. A name with no reason is not a record, it is a postponement: the
next person reads `GREW centre_guard: centre_only 2, recorded 0` and still has to find out whether that is
a bug, a debt, or a number nobody updated.

So each entry carries two more fields:

    "cause": what is actually wrong, in one sentence, in plain words
    "owner": the lane responsible for it

and this guard fails when either is missing. It does not judge whether the cause is *good* - that is the
owner's job - only that the line does not pass for a reason nobody wrote.

Exit: 0  every recorded red names its cause and its owner
      1  a recorded red does not (each one named)
      3  the baseline is missing or cannot be read - the guard measured nothing
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASELINE = os.path.join(HERE, 'guards_baseline.json')
NOT_A_CAUSE = ('', '-', '?', 'unknown', 'cause unknown', 'tbd', 'unclear', 'no idea')


def problems(entries):
    """(line, what is missing) for every recorded red that does not say why it is red."""
    out = []
    for line, entry in sorted(entries.items()):
        if line.startswith('_'):
            continue
        if not isinstance(entry, dict):
            out.append((line, 'the entry is not an object'))
            continue
        cause = str(entry.get('cause') or '').strip()
        owner = str(entry.get('owner') or '').strip()
        if cause.lower() in NOT_A_CAUSE or len(cause) < 10:
            out.append((line, 'no cause written'))
        if owner.lower() in NOT_A_CAUSE or len(owner) < 2:
            out.append((line, 'no owner named'))
    return out


def main():
    if not os.path.exists(BASELINE):
        print('::error::known reds: no baseline at %s - this guard measured nothing' % BASELINE)
        return 3
    try:
        with open(BASELINE, encoding='utf-8') as fh:
            entries = json.load(fh)
    except (OSError, ValueError) as exc:
        print('::error::known reds: the baseline at %s cannot be read (%s) - this guard measured nothing'
              % (BASELINE, exc))
        return 3
    if not isinstance(entries, dict):
        print('::error::known reds: the baseline is a %s, not an object of entries - this guard measured nothing'
              % type(entries).__name__)
        return 3
    found = problems(entries)
    total = len([k for k in entries if not k.startswith('_')])
    for line, why in found:
        print('::error::known reds: %s - %s' % (line, why))
    if found:
        print('known reds: %d of %d recorded red(s) do not say why they are red' % (len({l for l, _ in found}), total))
        return 1
    print('known reds: %d recorded red(s), each with a cause and an owner' % total)
    return 0


if __name__ == '__main__':
    sys.exit(main())

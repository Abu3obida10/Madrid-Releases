#!/usr/bin/env python3
"""Rewrite scripts/guards_baseline.json under the verdict rule, by re-running every line it holds.

2026-12-17 (parent 11:32 Cairo). `first_message` was named for the first message and held the last one, so two
working guards were recorded as `ok ...` and a decision was taken to remove them. The rule now:

  * a recorded red carries the line that justifies its exit code - `::error::`, or a line opening with a verdict
    word (`GREW`, `GONE`, `SHRANK`, `FAIL`, ...);
  * a guard that printed no such line is recorded `measured: false` - it is not a red, it is a check nobody can act
    on, and the gate reports it as unmeasured instead of counting it among the forgiven;
  * the field is called `verdict_message`, because a name that describes a different thing is how the wrong
    diagnosis got through.

Every line is re-run rather than migrated from its old text: a value carried over is the old rule's answer with a new
name on it, which is the defect this file exists to stop.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_set_gate as gate  # noqa: E402

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'guards_baseline.json')


def main():
    doc = json.load(open(PATH, encoding='utf-8'))
    out = {}
    for line, entry in doc.items():
        if line == '_note':
            continue
        rc, verdict = gate.run(line, timeout=180)
        if rc == 0:
            print('DROPPED | green now | %s' % line)
            continue
        out[line] = {'rc': rc, 'verdict_message': verdict, 'measured': bool(verdict)}
        was = entry.get('first_message') or '(nothing)'
        flag = 'same' if was == verdict else 'CHANGED'
        print('%s | rc=%s measured=%s | %s' % (flag, rc, bool(verdict), line))
        if flag == 'CHANGED':
            print('    was: %s' % was[:150])
            print('    now: %s' % (verdict[:150] or '(no verdict line printed)'))
    with open(PATH, 'w', encoding='utf-8') as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write('\n')
    print('rewritten: %d entries | recorded red %d | recorded unmeasured %d'
          % (len(out), sum(1 for v in out.values() if v.get('measured')),
             sum(1 for v in out.values() if not v.get('measured'))))


if __name__ == '__main__':
    main()

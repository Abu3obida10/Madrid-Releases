"""Set one lane's dispatch cadence in the deployed payload, and refuse a cadence its own runs cannot finish in.

Why this exists (2026-12-15, parent 16:35 Cairo): the mirror was moved to 300 s and its runs still died - run 4069
lived 315 s and was cancelled, run 4065 finished `failure` after 389 s. A cadence is a claim about how long a run
takes, so the tool that writes it takes the measured floor with it and refuses anything faster. Hand-editing the
number in the payload is what let a rebuild restore an old cadence twice today.

    python3 scripts/set_a_lane_cadence.py --payload worker/madrid-live.deployed \
        --lane live-lane-mirror --every 900 --floor-s 739
"""

from __future__ import annotations

import argparse
import re
import sys

PLAN_RE = re.compile(r"const DSP_PLAN=\[([^\]]*)\];")
LANE_RE = re.compile(r"\{wf:'([^']+)',every:(\d+)\}")


def lanes(worker_src: str):
    m = PLAN_RE.search(worker_src)
    if not m:
        raise SystemExit('the payload carries no DSP_PLAN')
    return [(n, int(e)) for n, e in LANE_RE.findall(m.group(1))]


def set_cadence(worker_src: str, lane: str, every: int, floor_s: int | None = None) -> str:
    """Return the module with `lane` dispatched every `every` seconds. Other lanes are untouched, byte for byte."""
    plan = lanes(worker_src)
    names = [n for n, _ in plan]
    if lane not in names:
        raise SystemExit('no lane %r in DSP_PLAN; it carries %s' % (lane, names))
    if floor_s is not None and every < floor_s:
        raise SystemExit('%s at %d s is faster than its own longest measured run (%d s)' % (lane, every, floor_s))
    body = PLAN_RE.search(worker_src).group(1)
    new_body, changed = LANE_RE.subn(
        lambda m: "{wf:'%s',every:%d}" % (m.group(1), every) if m.group(1) == lane else m.group(0),
        body,
    )
    if changed != len(plan):
        raise SystemExit('refusing to rewrite a plan this tool does not fully understand')
    return worker_src[:PLAN_RE.search(worker_src).start(1)] + new_body + worker_src[PLAN_RE.search(worker_src).end(1):]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    ap.add_argument('--lane', required=True)
    ap.add_argument('--every', type=int, required=True)
    ap.add_argument('--floor-s', type=int)
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read()
    text = raw.decode('utf-8')
    before = lanes(text)
    after_src = set_cadence(text, a.lane, a.every, a.floor_s)
    out = a.out or a.payload
    open(out, 'wb').write(after_src.encode('utf-8'))
    print('before:', before)
    print('after :', lanes(after_src))
    return 0


if __name__ == '__main__':
    sys.exit(main())

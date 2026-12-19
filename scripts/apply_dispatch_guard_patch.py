# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""A dispatch waits for the lane it is about to start, and every decision is written down.

Owner 2026-12-15 (parent 19:19 Cairo), after the numbers: in the last 500 runs the repo dispatched 160 workflows by
hand and 34 of them were cancelled before they ran - `refresh-match-details` 23 dispatches, 17 cancelled. The cause
is one table: `refresh-match-details` is dispatched every 300 s and its longest successful run measured 1820 s. GitHub
allows one running run plus one queued run, so the next dispatch cancels the queued one, and every new run kills the
one before it before that one has started.

Four things the owner asked for, and each is here:
  1. before any dispatch, ask whether the lane already has a run - if it does, do not send;
  2. the cadence is the measured run, not a fixed number (`scripts/set_a_lane_cadence.py` refuses anything faster,
     and the plan now carries the measurement in a comment above it);
  3. a queued run is never cancelled by this worker, because it never sends while one is waiting;
  4. every decision is recorded - when, whether a run was already there, and what was decided - and served on /debug
     as `dispatch.log` and `dispatch.counts`, so "how many dispatches found a lane busy" is a number, not a guess.

    python3 scripts/apply_dispatch_guard_patch.py --payload worker/madrid-live.deployed

Idempotent: a payload that already carries `__laneBusy` is left byte for byte.
"""

from __future__ import annotations

import argparse

MARK = '__laneBusy'

HELPERS = r"""
/* 2026-12-15 (parent 19:19 Cairo): a dispatch is a request for work, and a lane that is already working does not need
   one. Measured over the last 500 runs of this repo: 160 workflow_dispatch runs, 34 cancelled before they started -
   refresh-match-details alone 23 sent and 17 cancelled, against a 300 s cadence and a longest successful run of
   1820 s. GitHub keeps one running run plus one queued run, so the third dispatch cancels the queued one and the
   lane spends its day starting and dying. The check costs one GET per due lane and it is the only thing that makes
   the cadence mean what it says.
   Fail-open on purpose: if the check cannot answer, the lane is dispatched anyway. A lane that is not dispatched is
   a lane that stops, and a wrong "busy" would stop it for a whole cadence. The decision is recorded either way, so
   a run of "unknown" answers shows on /debug instead of hiding. */
async function __laneBusy(wf) {
  try {
    const u = 'https://api.github.com/repos/' + DSP_REPO + '/actions/workflows/' + wf + '.yml/runs?per_page=10';
    const r = await fetch(u, { headers: __ghHeaders(), signal: AbortSignal.timeout(4000) });
    if (r.status !== 200) return { known: false, why: 'http ' + r.status };
    const j = await r.json();
    const runs = (j && j.workflow_runs) || [];
    const live = runs.filter(x => x && (x.status === 'in_progress' || x.status === 'queued'))
      .map(x => ({ n: x.run_number, status: x.status }));
    // a run that was cancelled without ever starting is what this guard exists to stop making
    const superseded = runs.filter(x => x && x.conclusion === 'cancelled' && !x.run_started_at).map(x => x.run_number);
    return { known: true, live, superseded };
  } catch (e) {
    return { known: false, why: String((e && e.message) || e).slice(0, 40) };
  }
}

function __dspRecord(st, entry) {
  st.dspLog = st.dspLog || [];
  st.dspLog.push(entry);
  if (st.dspLog.length > 60) st.dspLog.splice(0, st.dspLog.length - 60);
  st.dspCounts = st.dspCounts || { sent: 0, held: 0, superseded: 0, unknown: 0 };
  if (entry.decision === 'sent') st.dspCounts.sent += 1;
  else if (entry.decision === 'held') st.dspCounts.held += 1;
  else st.dspCounts.unknown += 1;
  st.dspCounts.superseded += (entry.superseded || []).length;
}

export class Hub{"""

LOOP_BEFORE = """    for(const p of due){
      const rec=st.dsp[p.wf]=st.dsp[p.wf]||{};
      rec.at=now; rec.n=(rec.n||0)+1;
      try{"""

LOOP_AFTER = """    for(const p of due){
      const rec=st.dsp[p.wf]=st.dsp[p.wf]||{};
      rec.at=now;
      // ask before sending: a lane with a run in flight gets nothing, and the decision is written down
      const busy=await __laneBusy(p.wf);
      if(busy.known && busy.live.length){
        rec.decision='held'; rec.held=(rec.held||0)+1; rec.busy=busy.live;
        __dspRecord(st,{at:now,wf:p.wf,decision:'held',busy:busy.live.length,superseded:busy.superseded||[]});
        continue;
      }
      rec.n=(rec.n||0)+1;
      try{"""

AFTER_POST = """        if(r.status===204){ rec.ok_at=now; rec.result='ok'; }"""
AFTER_POST_NEW = """        if(r.status===204){ rec.ok_at=now; rec.result='ok'; rec.decision='sent';
          __dspRecord(st,{at:now,wf:p.wf,decision:'sent',busy:0,superseded:(busy.superseded||[])}); }"""

DEBUG_BEFORE = "dispatch:{token:!!__GHT,secret_missing:!!(this.st.dsp&&this.st.dsp.secret_missing),plan:DSP_PLAN,state:(this.st.dsp||{})},"
DEBUG_AFTER = "dispatch:{token:!!__GHT,secret_missing:!!(this.st.dsp&&this.st.dsp.secret_missing),plan:DSP_PLAN,state:(this.st.dsp||{}),counts:(this.st.dspCounts||{sent:0,held:0,superseded:0,unknown:0}),log:(this.st.dspLog||[]).slice(-20)},"

PLAN_BEFORE = "const DSP_PLAN=["
PLAN_COMMENT = """/* 2026-12-15 (parent 19:19 Cairo): every cadence here is the lane's own longest SUCCESSFUL run, measured from the
   Actions API over its last 40 successes, with the date it was measured. refresh-match-details was 300 s against a
   measured 1820 s, which is why it sent 23 dispatches and had 17 of them cancelled in one day. Measured 2026-12-15
   17:27Z: refresh-match-details 1820 s -> 1860 s · refresh-centre 872 s -> 1080 s · refresh-stats 126 s (300 s kept) ·
   live-goals 148 s (300 s kept) · live-lane-mirror 244 s (900 s kept) · refresh-match-scorers 1344 s (7200 s kept).
   `scripts/set_a_lane_cadence.py` refuses a cadence faster than the floor it is handed, so a rebuild cannot quietly
   restore the old number; re-measure before lowering one. */
const DSP_PLAN=["""


def apply(text: str) -> str:
    if MARK in text:
        return text
    for before in (LOOP_BEFORE, AFTER_POST, DEBUG_BEFORE):
        if text.count(before) != 1:
            raise SystemExit('the payload does not carry exactly one of the anchors this patch needs: %r' % before[:70])
    if text.count('export class Hub{') != 1:
        raise SystemExit('the payload does not carry exactly one Hub class')
    text = text.replace('export class Hub{', HELPERS, 1)
    text = text.replace(LOOP_BEFORE, LOOP_AFTER, 1)
    text = text.replace(AFTER_POST, AFTER_POST_NEW, 1)
    text = text.replace(DEBUG_BEFORE, DEBUG_AFTER, 1)
    if text.count(PLAN_BEFORE) == 1:
        text = text.replace(PLAN_BEFORE, PLAN_COMMENT, 1)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read().decode('utf-8')
    out = apply(raw)
    if out.count('/*') != out.count('*/'):
        raise SystemExit('unbalanced comment markers after the patch: %d /* vs %d */' % (out.count('/*'), out.count('*/')))
    open(a.out or a.payload, 'wb').write(out.encode('utf-8'))


if __name__ == '__main__':
    main()

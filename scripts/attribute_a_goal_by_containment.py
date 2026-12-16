#!/usr/bin/env python3
"""Attribute a goal post whose club name is shorter than the centre's, and record every binding.

Owner 2026-12-16 (parent 23:18 EET). Al-Fayha x Al-Nassr, `2026-12-16|17:30|ys:582749|ys:101918`, finished 2-4 and
the centre still serves `status=unknown` with no score. The worker saw fourteen goal posts for it and parked every
one as `not-attributed`: the post says "النصر" and the centre says "النصر السعودي", and `sim` of the two keys is
**0.333** against `attribute`'s threshold of 0.85. So the event arrived and was thrown away.

The patch adds `attribute2` beside `attribute` and leaves the threshold alone:

  * the strict pass runs first, unchanged, and answers `why: 'strict'`;
  * when it finds nothing, a second pass matches by token containment - every token of the shorter key present in
    the longer one - and attributes **only** when exactly one fixture in the centre matches on both sides;
  * zero candidates and more than one are both returned with their reason (`no-candidate`, `ambiguous`) and the
    candidate count, so the caller records a named defect instead of dropping the event;
  * every containment binding writes one line to `glog`: the two names the post used, the two names in the centre
    they matched, and the match key - so a wrong binding is reviewable rather than invisible.

A goal already parked as `not-attributed` is retried once per tick with the same function, and the retry cannot
apply a post twice: `apply` records the post id in the row's `seen` list, and the retry skips a post already there.

    python3 scripts/attribute_a_goal_by_containment.py --payload worker/madrid-live.deployed

Idempotent: a payload that already carries `attribute2` is left byte for byte.
"""

from __future__ import annotations

import argparse

MARK = 'attribute2'
MARK_WINDOW = 'retryParkedGoals(st.fx.filter'

IMPORT_BEFORE = "import {parse2,key,attribute,norm,sim,classifyNews} from './parse.js';"
IMPORT_AFTER = "import {parse2,key,attribute,attribute2,norm,sim,classifyNews} from './parse.js';"

ATTR_HEAD = 'export function attribute(team,opp,fx,thr=0.85){'

ATTR2 = r'''/* 2026-12-16 (parent 23:18 EET): the centre names a club in full ("النصر السعودي") and a post names it short
   ("النصر"). sim() of the two keys is 0.333 against a threshold of 0.85, so fourteen goal posts on Al-Fayha x
   Al-Nassr were parked as `not-attributed` and the match still serves `unknown`. The threshold stays; what is added
   is a second pass that matches by token containment and answers only when exactly one fixture matches on both
   sides. Zero and more than one come back with their reason, so the caller names the defect instead of dropping it. */
export function attribute2(team, opp, fx, thr=0.85) {
  const strict = attribute(team, opp, fx, thr);
  if (strict) return { match: strict, why: 'strict', names: [team, opp], cands: 1 };
  const tok = s => key(s).split(' ').filter(Boolean);
  const covers = (a, b) => {
    const A = tok(a), B = tok(b);
    if (!A.length || !B.length) return false;
    const [sh, lo] = A.length <= B.length ? [A, B] : [B, A];
    return sh.every(t => lo.includes(t));
  };
  const hits = [];
  for (const f of fx) {
    const s1 = covers(team, f.home) && covers(opp, f.away);
    const s2 = covers(team, f.away) && covers(opp, f.home);
    if (s1 || s2) hits.push({ f: f, side: s1 ? 'home' : 'away' });
  }
  if (hits.length === 1) {
    return { match: { s: 0, f: hits[0].f, side: hits[0].side, via: 'containment' }, why: 'containment',
             names: [team, opp], cands: 1 };
  }
  return { match: null, why: hits.length ? 'ambiguous' : 'no-candidate', names: [team, opp], cands: hits.length };
}

'''

CALL_BEFORE = "    const a=attribute(r.team,r.opp,fx);"
CALL_AFTER = r'''    const A2=attribute2(r.team,r.opp,fx); const a=A2.match;
    if(a&&a.via==='containment'){
      (st.glog||(st.glog=[])).push({ch:c.handle,id:p.id,kind:'attribution',via:'containment',
        event_names:[r.team,r.opp],matched:{home:a.f.home,away:a.f.away},match_key:a.f.key,
        post_time_utc:new Date(p.t).toISOString(),first_seen_utc:new Date(t1).toISOString()});
      st.ver++;
    }'''

PARK_BEFORE = "    if(!a) return this.park(c,p,'not-attributed');"
PARK_AFTER = r'''    if(!a){ (st.err||(st.err=[])).push({build:BUILD,t:Date.now(),ch:c.handle,
      e:'goal not attributed ('+A2.why+'): "'+String(r.team)+'" v "'+String(r.opp)+'" matched '+A2.cands+' fixture(s) in the centre'});
      return this.park(c,p,'not-attributed:'+A2.why); }'''

PARKFN = "  park(c,p,why){ this.st.parked.push({t:new Date().toISOString(),ch:c.handle,id:p.id,why,text:p.text.slice(0,300)}); }"

RETRY = PARKFN + r'''
  /* 2026-12-16 (parent 23:18 EET): a goal parked before the resolver could read it is not lost. It is retried once
     per tick against the fixtures around kickoff, and the retry cannot apply the same post twice: apply() records
     the post id in the row's `seen`, and a post already there is skipped. A post that still does not attribute stays
     parked with its reason. */
  retryParkedGoals(act, now){
    const st=this.st; if(!st.parked||!st.parked.length||!act.length) return;
    const fx=act.map(f=>({key:f.key,home:f.home,away:f.away,f}));
    const keep=[];
    for(const e of st.parked){
      if(!/^not-attributed/.test(String(e.why||''))){ keep.push(e); continue; }
      let r=null; try{ r=parse2(e.text); }catch(_){ r=null; }
      if(!r||!r.goal||r.kind!=='goal_scored'||!r.team||!r.opp){ keep.push(e); continue; }
      const A2=attribute2(r.team,r.opp,fx);
      if(!A2.match){ keep.push(e); continue; }
      const f=A2.match.f.f; const m=st.m[f.key];
      if(m&&(m.seen||[]).some(s=>s.post===e.id)){ continue; }
      const c={handle:e.ch,role:'goals'}; const pt=Date.parse(e.t);
      const p={id:e.id,text:e.text,t:isFinite(pt)?pt:now};
      this.apply(c,p,now,r,A2.match);
      (st.glog||(st.glog=[])).push({build:BUILD,t:now,ch:e.ch,id:e.id,kind:'attribution',
        via:A2.why==='containment'?'containment-retry':'strict-retry',event_names:[r.team,r.opp],
        match_key:f.key,first_seen_utc:new Date(now).toISOString()});
      st.ver++;
    }
    st.parked=keep.slice(-60);
  }'''

ACT_BEFORE = "    const act=st.fx.filter(f=>now>=f.ko-PRE&&now<=f.ko+POST); const wasActive=!!st.active;"
# 2026-12-16 (parent 23:29 EET): the first retry used `act` - the fixtures around kickoff - and attributed nothing,
# because the goals that matter most (Al-Fayha x Al-Nassr, 17:30Z) are hours past that window by the time the
# resolver can read them. A parked post is retried against every fixture of the last six hours instead, which is
# the span a night's parked goals can come from; `attribute2` still answers only for exactly one match.
ACT_AFTER = """    const act=st.fx.filter(f=>now>=f.ko-PRE&&now<=f.ko+POST); const wasActive=!!st.active;
    /* 2026-12-16 (parent 23:18 EET): a goal post parked as not-attributed is retried with the resolver above, so an
       event that arrived before the names could be matched is not lost to the hour it arrived in. The list is the
       last six hours of fixtures, not just the ones around kickoff: the goals worth recovering are the ones from
       earlier in the evening, and `act` no longer holds them. */
    try{ this.retryParkedGoals(st.fx.filter(f=>f.ko>=now-6*3600e3&&f.ko<=now+POST), now); }catch(e){ st.err.push({build:BUILD,t:now,ch:'goals',e:'parked goal retry '+String(e).slice(0,40)}); }"""


def apply(text: str) -> str:
    """Both halves are applied on their own, so a payload that already carries one still gets the other."""
    if MARK not in text:
        for anchor in (IMPORT_BEFORE, ATTR_HEAD, CALL_BEFORE, PARK_BEFORE, PARKFN):
            if text.count(anchor) != 1:
                raise SystemExit('the payload does not carry exactly one of the anchors this patch needs: %r'
                                 % anchor[:70])
        text = text.replace(IMPORT_BEFORE, IMPORT_AFTER, 1)
        text = text.replace(ATTR_HEAD, ATTR2 + ATTR_HEAD, 1)
        text = text.replace(CALL_BEFORE, CALL_AFTER, 1)
        text = text.replace(PARK_BEFORE, PARK_AFTER, 1)
        text = text.replace(PARKFN, RETRY, 1)
    if MARK_WINDOW not in text:
        if text.count(ACT_BEFORE) != 1:
            raise SystemExit('the payload does not carry exactly one of the anchors this patch needs: %r'
                             % ACT_BEFORE[:70])
        text = text.replace(ACT_BEFORE, ACT_AFTER, 1)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--payload', required=True)
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    raw = open(a.payload, 'rb').read().decode('utf-8')
    out = apply(raw)
    if out.count('/*') != out.count('*/'):
        raise SystemExit('unbalanced comment markers after the patch: %d /* vs %d */'
                         % (out.count('/*'), out.count('*/')))
    open(a.out or a.payload, 'wb').write(out.encode('utf-8'))
    print('patched: attribute2=%d glog binding=%d retry=%d' % (
        out.count('attribute2'), out.count("via:'containment'"), out.count('retryParkedGoals')))


if __name__ == '__main__':
    main()

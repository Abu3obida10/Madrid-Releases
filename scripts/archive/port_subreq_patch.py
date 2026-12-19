#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Port the subrequest-budget change onto the payload that is actually live.

2026-12-16 (parent 05:21 + 05:26 Cairo). The patch was written against the committed
payload 1ff9971d, which had stopped being the live one at 20:04Z. Uploading it put the
worker in 500/1101 for 3m20s: old code reading Durable Object state a newer build wrote.
The change itself is still right, so it is ported here by anchor instead of by hunk
offsets: every anchor must appear exactly once in the payload, and a missing or doubled
anchor is a hard failure, never a silent skip.

Usage: python3 scripts/port_subreq_patch.py [--in PATH] [--out PATH]
Prints the sha256 before and after. Exits 1 if any anchor is not exactly once.
"""
import argparse
import hashlib
import sys

DROPPED_RECORD = (
    "\n        /* 2026-12-16 (parent 05:13 Cairo): \"a source that drops has to be recorded by its name and with how many goals"
    "\n           it was bringing - goals that vanish without the screen knowing is worse than the error itself.\" The err line"
    "\n           keeps its 60 characters so one loud source cannot fill the list; the record beside it keeps everything. */"
    "\n        st.dropped=st.dropped||{};"
    "\n        st.dropped[c.handle]={at:now,url:'https://t.me/s/'+c.handle,err:String(r.reason||''),"
    "\n          posts_last:(st.ok[c.handle]&&st.ok[c.handle].posts!=null)?st.ok[c.handle].posts:null,"
    "\n          last_ok_at:(st.ok[c.handle]&&st.ok[c.handle].at)?new Date(st.ok[c.handle].at).toISOString():null,"
    "\n          subreq_n:__SUB.n};"
)

DECLS = (
    "\n/* 2026-12-16 (parent 05:13 Cairo): the free plan allows 50 external subrequests per invocation and a redirect counts"
    "\n   as two. The tick was crossing it without saying so, and three goal sources were dropped with a message cut to 60"
    "\n   characters and no URL. Every external read the tick makes now goes through `__sub`, which counts, and the count is"
    "\n   published beside the tick it belongs to. */"
    "\nlet __SUB={n:0,max:0,at:0};"
    "\nfunction __sub(u,o){ __SUB.n++; if(__SUB.n>__SUB.max) __SUB.max=__SUB.n; return fetch(u,o); }"
    "\nlet __LA_IN_TICK=0;"
)

LANE_GUARD = (
    "\n  /* 2026-12-16 (parent 05:13 Cairo): \"the tick does the list read and the details it actually needs, nothing else.\""
    "\n     This costs up to nine raw.githubusercontent.com reads, it was being called from the dispatch loop inside the"
    "\n     tick, and the tick is the invocation that ran out of subrequests. The tick now reads the last measured document"
    "\n     and never fetches: when the document is old it says so and the lane counter skips instead of counting on a stamp"
    "\n     it cannot vouch for. /debug still refreshes it - a reader asking for lane ages is exactly the moment to pay. */"
    "\n  if (allowFetch === false || (__LA_IN_TICK && now - __LA_IN_TICK < 60000)) {"
    "\n    const doc = __LA_CACHE || null;"
    "\n    return { at: doc ? doc.at : null, cached: true, fetched: false,"
    "\n      stale_ms: doc ? (now - __LA_T) : null, lanes: (doc && doc.lanes) || {} };"
    "\n  }"
)

SUBREQ_FIELD = (
    "subreq:{n:__SUB.n,max:__SUB.max,rule:'external subrequests made by the last tick, counted at every read "
    "this file makes; the free plan allows 50 per invocation and a redirect counts as two. max is the largest "
    "tick this isolate has seen'},"
)

# (name, old, new) - each old must appear exactly once
EDITS = [
    ("publish the counter on /debug",
     "max_read_age_s:(()=>{let mx=null;",
     SUBREQ_FIELD + "max_read_age_s:(()=>{let mx=null;"),
    ("the tick resets and marks the counter",
     "this.bump('alarms'); st.lastTickAt=now;",
     "this.bump('alarms'); st.lastTickAt=now; __SUB.n=0; __SUB.at=now; __LA_IN_TICK=now;"),
    ("every goal poll goes through the counter",
     "await fetch('https://t.me/s/'+c.handle",
     "await __sub('https://t.me/s/'+c.handle"),
    ("a rejected source is recorded by name",
     "if(r.status==='rejected'){ const em=String(r.reason).slice(0,60);",
     "if(r.status==='rejected'){ const em=String(r.reason).slice(0,60);" + DROPPED_RECORD),
    ("a source that answers again is no longer dropped",
     "const {t1,ps}=r.value; st.ok[c.handle]={at:t1,ms:t1-r.value.t0};",
     "const {t1,ps}=r.value; st.ok[c.handle]={at:t1,ms:t1-r.value.t0,posts:ps.length}; "
     "if(st.dropped&&st.dropped[c.handle]) delete st.dropped[c.handle];"),
    ("the counter and the lane-age permission exist",
     "let __LA_CACHE = null, __LA_T = 0;\nasync function __laneAges(st) {\n  const now = Date.now();",
     "let __LA_CACHE = null, __LA_T = 0;" + DECLS + "\nasync function __laneAges(st, allowFetch) {\n  const now = Date.now();" + LANE_GUARD),
    ("the lane-age fetch is counted too",
     'await fetch("https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/"',
     'await __sub("https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/"'),
    ("the tick does not pay for lane ages, and the dropped list is published",
     "lane_ages:await __laneAges(this.st),guard_blocks:await __guardBlocks()",
     "lane_ages:await __laneAges(this.st,false),sources_dropped:(this.st.dropped||null),guard_blocks:await __guardBlocks()"),
]

# what the ported payload must contain afterwards - the same strings tests/a_dropped_source_is_named_with_its_cost.test.mjs pins
REQUIRED = [
    "st.dropped[c.handle]={at:now,url:'https://t.me/s/'+c.handle,err:String(r.reason||''),",
    "posts_last:(st.ok[c.handle]&&st.ok[c.handle].posts!=null)?st.ok[c.handle].posts:null,",
    "posts:ps.length",
    "if(st.dropped&&st.dropped[c.handle]) delete st.dropped[c.handle];",
    "async function __laneAges(st, allowFetch) {",
    "if (allowFetch === false || (__LA_IN_TICK && now - __LA_IN_TICK < 60000)) {",
    "__LA_IN_TICK=now;",
    "fetched: false",
    "subreq:{n:__SUB.n,max:__SUB.max,",
    "sources_dropped:(this.st.dropped||null),",
]


def port(text):
    """Apply every edit. Raises on an anchor that is missing or appears more than once."""
    for name, old, new in EDITS:
        n = text.count(old)
        if n != 1:
            raise SystemExit("anchor %r for %s appears %d times, expected exactly 1" % (old[:60], name, n))
        text = text.replace(old, new)
    for want in REQUIRED:
        if want not in text:
            raise SystemExit("ported payload is missing %r" % want[:60])
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", default="worker/madrid-live.deployed")
    ap.add_argument("--out", dest="dst", default="worker/madrid-live.deployed")
    a = ap.parse_args(argv)
    with open(a.src, encoding="utf-8", newline="") as f:
        text = f.read()
    before = hashlib.sha256(text.encode("utf-8")).hexdigest()
    out = port(text)
    after = hashlib.sha256(out.encode("utf-8")).hexdigest()
    if a.src == a.dst and before == after:
        raise SystemExit("nothing changed - the payload already carries the port")
    with open(a.dst, "w", encoding="utf-8", newline="") as f:
        f.write(out)
    print("in  %s  %s" % (a.src, before))
    print("out %s  %s" % (a.dst, after))
    print("%d edits applied, %d required strings present" % (len(EDITS), len(REQUIRED)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

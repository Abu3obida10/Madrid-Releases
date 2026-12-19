// Measured 2026-12-19 06:03:09Z and 06:05:52Z: two feed cycles 114,266 and 163,483 ms apart against a 10,000 ms
// target, with two rows live, while alarm_late_ms read 1 ms - the alarm was delivered on time and the cycle still
// did not run. So a path returns from poll365 without reading, and nothing named it. This counter names every one
// of them, and the detail cycle's exits for the same reason: a return nothing counts is a return nobody can see.
//
// Counters only. No branch changes what it does, and the names must cover every exit before the read - a counter
// that misses one exit reports "none" for a cycle that never read.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// poll365: the four exits before the read, plus 'none' for the cycle that actually reads
assert.match(src, /const __pskip=\(why\)=>\{ st\.pollSkips=st\.pollSkips\|\|\{gate:0,park:0,error:0,empty:0,none:0\};/,
  'poll_skips must declare the five names it can record');
for (const [why, where] of [
  ['park', "if(st.park365&&Date.now()<st.park365.until){ __pskip('park'); return; }"],
  ['gate', "if(now-(st.l365||0)<__gate){ __pskip('gate'); return; }"],
  ['park', "{ this.park365(now,r.status); __pskip('park'); return; }"],
  ['error', "e:String(e).slice(0,60)}); __pskip('error'); return; }"],
  ['empty', "e:'empty games array (refused, cache kept)'}); __pskip('empty'); return; }"],
]) {
  assert.ok(src.includes(where), `poll365 must name its ${why} exit: ${where}`);
}
assert.ok(src.includes("this.pgap(now); __pskip('none');"), 'a cycle that reads must say so, or none is never counted');

// the detail cycle's own exits, enq included - that is the one that spends the cycle on enrichment
assert.match(src, /const __dskip=\(why\)=>\{ st\.detailSkips=st\.detailSkips\|\|\{gate:0,cap:0,breaker:0,enq:0,none:0\};/,
  'detail_skips must declare its five names');
for (const [why, where] of [
  ['gate', "if(t-(st.ld||0)<gap){ __dskip('gate'); return; }"],
  ['cap', "__dskip('cap'); return; }"],
  ['breaker', "breaker_gaps:st.lateGaps||null}); __dskip('breaker'); return; }"],
  ['enq', ">15000){ __dskip('enq'); await this.enrich365(); return; }"],
]) {
  assert.ok(src.includes(where), `detailTick must name its ${why} exit: ${where}`);
}
assert.ok(src.includes("return; }\n    __dskip('none');"), 'a detail cycle that proceeds to read must say so');

// published by name, with the last reason and its time, so the answer is read and not inferred
for (const field of ['poll_skips:(this.st.pollSkips||null)', 'poll_skip_last:', 'detail_skips:(this.st.detailSkips||null)', 'detail_skip_last:']) {
  assert.ok(src.includes(field), `/debug must publish ${field}`);
}

// and none of this is allowed to change a decision: every named exit still returns where it returned
assert.equal((src.match(/__pskip\('gate'\); return;/g) || []).length, 1, 'the gate exit still returns');
assert.equal((src.match(/__dskip\('enq'\); await this\.enrich365\(\); return;/g) || []).length, 1, 'the enq exit still enriches then returns');

console.log('poll_skips/detail_skips: every exit before a read is named, last reason and time on /debug');

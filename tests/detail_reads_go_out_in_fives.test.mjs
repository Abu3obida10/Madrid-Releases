// Owner 2026-12-14 (parent 17:11 Cairo, decision): one detail read per cycle made a row wait (cycle x live rows),
// 200 s at the twenty rows of 2026-12-17. The read itself is 21 ms median, so the wait was rotation. Five reads per
// cycle, favourite first, and the hourly cap moves 400 -> 2,000 because a detail read is a subrequest.
import fs from 'node:fs';
import assert from 'node:assert';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

// 1. the single-read line is gone and a batch replaced it
assert.ok(!/const c=this\.detailCands\(t\)\[0\]; if\(!c\) return;/.test(src),
  'the one-read-per-cycle line must be gone: it is what made a row wait cycle x live rows');
assert.ok(/if\(__batch\.length>=5\) break;/.test(src), 'the batch must be capped at five');
assert.ok(/await Promise\.allSettled\(__batch\.map\(c=>this\.__detOne\(c,t,now\)\)\);/.test(src),
  'the batch must go out in parallel, not one after another');
assert.ok(/async __detOne\(c,t,now\)\{/.test(src), 'the single read must be its own method so a batch can run it');

// 2. run the selection against twenty candidates, favourite first
// the queue is stalest-first with the favourite only as a tiebreak, so the favourite sits at the END here -
// exactly the case that made it wait four cycles. The selection must pull it forward anyway.
const start = src.indexOf('const __cands=this.detailCands(t);');
const endMark = 'if(__f&&c.k===__f.k) continue; __batch.push(c); }';
const sel = src.slice(start, src.indexOf(endMark) + endMark.length);
const cands = [];
for (let i = 0; i < 20; i++) cands.push({ k: 'M' + i, fav: i === 19 ? 1 : 0, last: i });
const batch = new Function('cands', 't', sel.replace('const __cands=this.detailCands(t);', 'const __cands=cands;') + '\n return __batch;')(cands, 0);
assert.strictEqual(batch.length, 5, 'five reads per cycle, no more');
assert.strictEqual(batch[0].k, 'M19', 'the favourite must be read every cycle even when the queue puts it last');
assert.strictEqual(new Set(batch.map(c => c.k)).size, 5, 'no row twice in one batch');

// 3. the cap is 2,000, and the old 400 is gone from the code
assert.ok(/if\(st\.detH\.n>=2000\)/.test(src), 'the hourly detail cap must be 2,000');
assert.ok(!/detH\.n>=400\)/.test(src), 'the 400 cap must be gone: it bound the rotation, not the quota');
assert.ok(/hourly detail cap 2000 reached/.test(src), 'the log line must carry the number it enforces');

// 4. the read body moved into __detOne unchanged: the monotonic score rule and the park still ride with it
const one = src.slice(src.indexOf('async __detOne(c,t,now){'), src.indexOf('async scorersTick('));
assert.ok(/mm\.h=Math\.max\(mm\.h,dh\); mm\.a=Math\.max\(mm\.a,da\);/.test(one), 'the monotonic score rule must survive the move');
assert.ok(/this\.park365\(t,r\.status\)/.test(one), 'a 403/429 must still park the lane from inside the read');

console.log('ok: detail reads go out five at a time with the favourite first, and the cap is 2,000');

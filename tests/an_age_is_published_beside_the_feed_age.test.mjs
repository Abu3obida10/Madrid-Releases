import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const payload = fs.readFileSync(path.join(here, '..', 'worker', 'madrid-live.deployed'), 'utf8');

function workerSource(src) {
  for (const p of src.split(/^--[0-9a-f]{16,}(?:--)?$/m)) {
    if (/name="worker\.js"/.test(p)) { const i = p.indexOf('\n\n'); return i < 0 ? p : p.slice(i + 2); }
  }
  return src;
}
const code = workerSource(payload);
const d0 = code.indexOf("if(u.pathname==='/debug')");
const d1 = code.indexOf("if(u.pathname==='/'||u.pathname==='')");
assert.ok(d0 > 0 && d1 > d0, 'the /debug response is in the payload');
const debug = code.slice(d0, d1);

/* the rule: any age or staleness field on this response must be readable next to the age of the feed */
const ageKeys = [...debug.matchAll(/\b([A-Za-z_$][\w$]*(?:_age_s|stale[\w$]*|_stale))\s*:/g)].map(m => m[1]);
assert.ok(ageKeys.length >= 3, `the response carries age fields (found ${ageKeys.length})`);
assert.ok(debug.includes('feed_freshness:__ff'), 'and the feed freshness block is published on the same response');
assert.ok(code.includes('feed_age_s:'), 'the feed age has a name');
assert.ok(code.includes('freshness_record_age_s:'), 'and so does the age of the record that reported input_stale_n');
assert.ok(code.includes('freshness_record_stale:'), 'and the record\'s own verdict, which nothing published before');

/* the two reads happen on /debug only, never on the tick */
assert.equal((code.match(/__feedFreshness\(\)/g) || []).length, 2, 'one definition and one call, both on /debug');

/* it degrades by saying so: a failed read is an error field, not a zero */
assert.ok(code.includes("out.error = 'feed_http_'"), 'a failed feed read is named');
assert.ok(code.includes('cached: false'), 'and the block says whether it was served from the two minute cache');

/* and the record that lies by being old is carried as a value, not inferred */
const m = code.match(/out\.freshness_record_stale = \(d\.record_stale === true\);/);
assert.ok(m, 'record_stale is published as the file states it');

console.log('an age is published beside the feed age');

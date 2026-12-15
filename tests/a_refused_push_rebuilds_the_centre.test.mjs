// node tests/a_refused_push_rebuilds_the_centre.test.mjs
// 2026-12-15 (parent 21:55 Cairo). The centre lane rebuilt nothing after a refused push: it re-committed the build it
// already had onto the new tip. Measured in run #3497 - it built 95 rows against a main that carried 97 (the two
// fixtures pipeline/elgoal_weekly.json had carried back onto the page were missing from its checkout), the content
// guard refused the push, the lane re-committed the same 95 rows, the guard refused again, three times, 671 seconds,
// nothing published. The guard was right every time; the reply to it was wrong.
//
// Publishing a build made on an older tree puts stale data under a fresh commit, which is worse than failing. So a
// refused push now means: reset to the new tip, REBUILD from sources, push again.
//
// This reverses the 2026-12-14 decision recorded in the workflow. The problem that decision was solving - the step
// being killed with the build still uncommitted - is handled by the commit that already exists before any push.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const wf = readFileSync(new URL('../.github/workflows/refresh-centre.yml', import.meta.url), 'utf8');

// the retry loop, taken whole
const start = wf.indexOf('for i in 1 2; do');
assert.ok(start > 0, 'the centre lane retries with a bounded loop');
const done = wf.indexOf('\n          done', start);
assert.ok(done > start, 'and the loop closes');
const loop = wf.slice(start, done);

assert.ok(!/SKIP_BUILD=1/.test(loop),
  'a refused push may not fall back to re-committing the build it already has - that is the loop #3497 died in');
assert.match(loop, /SKIP_BUILD=0/, 'a refused push leaves the loop in rebuild mode');

const buildAt = loop.indexOf('python3 scripts/build_match_center.py');
assert.ok(buildAt > 0, 'the build runs inside the retry loop, so the next attempt rebuilds from the new tip');
assert.ok(loop.indexOf('git reset -q --hard origin/main') < buildAt,
  'and it runs AFTER the reset onto the new tip, not before it');

const rebuilds = loop.match(/rebuilding from the new tip/g) || [];
assert.ok(rebuilds.length >= 2,
  'both refusal paths say they rebuild - a push that raced and a push that carried nothing are two ways to lose the '
  + 'same race, and both were re-committing the old build');

// the loop is bounded: each attempt now costs a full build, and the step has its own window. A later loop in this
// file retries a push alone and may keep three attempts - only a loop that BUILDS is bounded to two.
for (const m of wf.matchAll(/for i in 1 2 3; do/g)) {
  const tail = wf.slice(m.index, m.index + 4000);
  const close = tail.indexOf('\n          done');
  const body = close > 0 ? tail.slice(0, close) : tail;
  assert.ok(!body.includes('build_match_center.py'),
    'a loop that rebuilds may not have three attempts: each rebuild costs a full build inside the step window');
}

// the reversal is recorded where the next reader will look for it
assert.match(wf, /REVERSED/, 'the reversal of the 2026-12-14 decision is written down, not left to git blame');
assert.match(wf, /stale data under a fresh commit/, 'and the reason is on the line that reverses it');

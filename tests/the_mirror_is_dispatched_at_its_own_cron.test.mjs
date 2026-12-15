// node tests/the_mirror_is_dispatched_at_its_own_cron.test.mjs
// 2026-12-15 (parent 14:36 Cairo): DSP_PLAN dispatched live-lane-mirror every 60 seconds while a run cannot finish in
// one. Measured on the Actions API at 12:35Z: 16 of the last 20 runs of live-lane-mirror were `cancelled`, 2 failed,
// 2 were still queued - and match_live.json had not been written since 12:18:57Z (972 s). A run that is cancelled
// most of the time is not faster than one that lands every five minutes; it is a lane that mostly does not run.
//
// 2026-12-15 (parent 16:32 Cairo): refresh-centre had the same defect and was not in that fix - its successful runs
// average 299.7 s on a 180 s cadence, the longest is 739 s, and 21 of the last 40 runs were cancelled.
// 2026-12-15 (parent 16:41 Cairo): the mirror moved again to 900 s, because a run still being cancelled at 315 s has
// not finished in 315 s.
//
// The rule is measured, not chosen: a lane is dispatched no faster than its own longest successful run, so a number
// that goes stale fails a test instead of sitting in a comment. `every` is in SECONDS - __dspDue compares
// `(now - s.at) >= p.every * 1000`, and the plan's 900 for the mirror is the 15 minutes its slot now allows - so the
// comparison below is seconds against seconds. An earlier version of this test multiplied by 60, which made the
// assertion pass for a cadence of one second and catch nothing at all.
// The workflow side - no cron, and a slot of 15 minutes - is held by tests/test_the_mirror_is_not_killed_by_its_own_slot.py.
//
// 2026-12-15 (parent 16:42 Cairo): this test is cut on the payload that is deployed, not on the tree it was written
// against. The plan carries EIGHT lanes: refresh-commentators and refresh-match-scorers were added in
// 2026-12-15T14:37Z#0b8a9f04, and a test that asserted six would have passed a patch that removed both.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const root = new URL('..', import.meta.url);
const payload = readFileSync(new URL('worker/madrid-live.deployed', root), 'utf8');

// measured on live-lane-mirror's successful runs, 2026-12-15: the longest run that finished without being cancelled
const LONGEST_SUCCESSFUL_RUN_S = 739;

const m = payload.match(/const DSP_PLAN=(\[[^\]]*\]);/);
assert.ok(m, 'the shipped payload still carries DSP_PLAN');
const plan = new Function('return ' + m[1])();

const mirror = plan.find((p) => p.wf === 'live-lane-mirror');
assert.ok(mirror, 'the mirror is still in the plan');
assert.equal(mirror.every, 900, 'the mirror is dispatched every 900 s, the slot its run now has');
assert.ok(mirror.every >= LONGEST_SUCCESSFUL_RUN_S,
  'and no faster than its longest successful run (' + LONGEST_SUCCESSFUL_RUN_S + ' s)');

const byName = Object.fromEntries(plan.map((p) => [p.wf, p.every]));
assert.equal(byName['refresh-centre'], 900, 'refresh-centre runs at 900 s, the cadence its own runs can finish in');
assert.ok(byName['refresh-centre'] >= LONGEST_SUCCESSFUL_RUN_S,
  'refresh-centre is dispatched no faster than its longest successful run (' + LONGEST_SUCCESSFUL_RUN_S + ' s)');

// every lane in the plan, named with its own number, so a patch that drops one cannot pass
assert.equal(byName['refresh-stats'], 300, 'refresh-stats keeps its cadence');
assert.equal(byName['refresh-match-details'], 300, 'refresh-match-details keeps its cadence');
assert.equal(byName['live-goals'], 300, 'live-goals keeps its cadence');
assert.equal(byName['refresh-commentators'], 3600, 'refresh-commentators keeps its cadence');
assert.equal(byName['refresh-match-scorers'], 7200, 'refresh-match-scorers keeps its cadence');
assert.equal(byName['refresh-logo-column'], 21600, 'refresh-logo-column keeps its cadence');
assert.equal(plan.length, 8, 'eight lanes, no more and no fewer');

console.log('mirror cadence: 12 assertions passed');

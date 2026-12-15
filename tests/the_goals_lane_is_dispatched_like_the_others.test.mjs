// node tests/the_goals_lane_is_dispatched_like_the_others.test.mjs
// 2026-12-15 (parent 13:42 Cairo): GitHub is not running this repo's cron - the worker's own comment records
// "65 active workflows, 44 of them carrying a cron, and ZERO schedule events in the last 30 runs of the whole repo".
// The lanes that stay alive are the ones the worker dispatches through DSP_PLAN. `live-goals` - the lane that reads
// ysscores and FilGoal and writes data/live_goals_sources.json - is not in that plan, and the Actions API agrees:
// workflow 454140342 has two runs, both workflow_dispatch, zero schedule. Its file has been frozen since
// 2026-12-14T19:50:57Z while its cron says every five minutes.
//
// The fix is one entry: a lane nobody dispatches is a lane that does not run, however correct its script is.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

const m = payload.match(/const DSP_PLAN=(\[[^\]]*\]);/);
assert.ok(m, 'the shipped payload still carries DSP_PLAN');
const plan = new Function('return ' + m[1])();

const wfs = plan.map((p) => p.wf);
assert.ok(wfs.includes('live-lane-mirror'), 'the mirror lane is still dispatched');
assert.ok(wfs.includes('refresh-centre'), 'the centre lane is still dispatched');
assert.ok(wfs.includes('refresh-stats'), 'the stats lane is still dispatched');
assert.ok(wfs.includes('refresh-match-details'), 'the details lane is still dispatched');

const goals = plan.find((p) => p.wf === 'live-goals');
assert.ok(goals, 'the goals lane is dispatched');
assert.ok(Number.isFinite(goals.every) && goals.every > 0, 'it carries a cadence in seconds');
assert.ok(goals.every <= 300, 'its cadence is five minutes or tighter, like its own cron');

console.log('dispatch plan: 8 assertions passed');

// 2026-12-15 (parent 14:00 Cairo): `refresh-logo-column` has never run once - zero runs, not a late lane. The logo
// index it guards moves on the order of days, so six hours is the pace; what matters is that it is dispatched at all.
const logo = plan.find((p) => p.wf === 'refresh-logo-column');
assert.ok(logo, 'the logo column lane is dispatched');
assert.ok(logo.every <= 21600, 'its cadence is six hours or tighter');
console.log('dispatch plan: logo column asserted');

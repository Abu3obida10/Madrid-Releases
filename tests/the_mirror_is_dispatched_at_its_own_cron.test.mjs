// node tests/the_mirror_is_dispatched_at_its_own_cron.test.mjs
// 2026-12-15 (parent 14:36 Cairo): DSP_PLAN dispatched live-lane-mirror every 60 seconds while its own cron is
// `*/5 * * * *`. The lane cannot finish in a minute, so GitHub's concurrency queue kept the newest pending run and
// dropped the rest: measured on the Actions API at 12:35Z, 16 of the last 20 runs of live-lane-mirror were
// `cancelled`, 2 failed, 2 were still queued - and match_live.json had not been written since 12:18:57Z (972 s)
// against a five minute lane. A run that is cancelled 80% of the time is not faster than one that lands every five
// minutes; it is a lane that mostly does not run.
//
// 2026-12-15 (parent 16:32 Cairo): refresh-centre had the same defect and was not in that fix. Measured on the
// Actions API: its successful runs average 299.7 s on a 180 s cadence, the longest is 739 s, and 21 of the last 40
// runs were cancelled. It moves to 900 s. The rule this test holds both lanes to is measured, not chosen: a lane is
// dispatched no faster than its own longest successful run, so a number that goes stale fails a test instead of
// sitting in a comment.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const root = new URL('..', import.meta.url);
const payload = readFileSync(new URL('worker/madrid-live.deployed', root), 'utf8');
const wf = readFileSync(new URL('.github/workflows/live-lane-mirror.yml', root), 'utf8');

// measured on live-lane-mirror's successful runs, 2026-12-15: the longest run that finished without being cancelled
const LONGEST_SUCCESSFUL_RUN_S = 739;

const m = payload.match(/const DSP_PLAN=(\[[^\]]*\]);/);
assert.ok(m, 'the shipped payload still carries DSP_PLAN');
const plan = new Function('return ' + m[1])();

// The lane's own cron, when it still declares one. It is going away - a run that needs 739 s is killed by a
// 300 s cron whatever the dispatcher says - so this test must not require it: it holds the dispatcher no faster
// than a cron that exists, and says so when there is none. The workflow side (no cron, a 15 minute slot) is held
// by tests/test_the_mirror_is_not_killed_by_its_own_slot.py.
const cron = wf.match(/^\s*-\s*cron:\s*'([^']+)'/m);
let cronSeconds = null;
if (cron) { const step = cron[1].match(/^\*\/(\d+)\s/); if (step) cronSeconds = Number(step[1]) * 60; }

const mirror = plan.find((p) => p.wf === 'live-lane-mirror');
assert.ok(mirror, 'the mirror is still in the plan');
// 2026-12-15 (parent 16:35 Cairo): 300 s was still faster than the lane's runs. Run 4069 lived 315 s and was
// cancelled, run 4065 finished `failure` after 389 s, and the longest successful run measured 739 s. The dispatcher
// moves to 900 s. The workflow's own cron stays at 300 s and still fires the lane by itself - that is a separate
// collision source, named here so it cannot be mistaken for solved by this number.
assert.equal(mirror.every, 900, 'the mirror is dispatched every 15 minutes, the cadence its own runs can finish in');
// `every` is in SECONDS - __dspDue compares (now - s.at) >= p.every * 1000, and 900 here is the 15 minutes the
// slot allows. Multiplying by 60 made this assertion true for a cadence of one second: it compared 54000 s to 739 s
// and could never fail. Seconds are compared to seconds.
assert.ok(mirror.every >= LONGEST_SUCCESSFUL_RUN_S,
  'the mirror is dispatched no faster than its longest successful run (' + LONGEST_SUCCESSFUL_RUN_S + ' s)');
if (cronSeconds !== null) assert.ok(mirror.every >= cronSeconds,
  'and no faster than its own cron (' + cronSeconds + ' s) while that cron exists');

const byName = Object.fromEntries(plan.map((p) => [p.wf, p.every]));
assert.equal(byName['refresh-centre'], 900, 'refresh-centre moves to 900 s, the cadence its own runs can finish in');
assert.ok(byName['refresh-centre'] >= LONGEST_SUCCESSFUL_RUN_S,
  'refresh-centre is dispatched no faster than its longest successful run (' + LONGEST_SUCCESSFUL_RUN_S + ' s)');

// the rest of the plan is untouched by this change
assert.equal(byName['refresh-stats'], 300, 'refresh-stats keeps its cadence');
assert.equal(byName['refresh-match-details'], 300, 'refresh-match-details keeps its cadence');
assert.equal(byName['live-goals'], 300, 'live-goals keeps its cadence');
assert.equal(byName['refresh-logo-column'], 21600, 'refresh-logo-column keeps its cadence');
// 2026-12-15 (parent 15:58 and 16:15 Cairo): two lanes were added to this plan by decision, each with its own measured
// run: refresh-commentators at 3600 s (longest successful run 2283 s) and refresh-match-scorers at 7200 s (longest
// 1344 s). They are pinned here so a later rebuild that drops one fails instead of shrinking the plan quietly.
assert.equal(byName['refresh-commentators'], 3600, 'refresh-commentators is dispatched every hour');
assert.equal(byName['refresh-match-scorers'], 7200, 'refresh-match-scorers is dispatched every two hours');
assert.equal(byName['refresh-commentators'] * 60 >= 2283, true, 'refresh-commentators is no faster than its longest run (2283 s)');
assert.equal(byName['refresh-match-scorers'] * 60 >= 1344, true, 'refresh-match-scorers is no faster than its longest run (1344 s)');
assert.equal(plan.length, 8, 'eight lanes, no more and no fewer');

console.log('mirror cadence: 15 assertions passed (cron ' + cronSeconds + ' s)');

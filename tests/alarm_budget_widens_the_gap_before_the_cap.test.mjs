// The alarm budget: the gap widens as the day's alarm count approaches the Durable Object's 100,000/day, and a
// followed club's live match keeps its 1 s. The day's arithmetic, measured not assumed: 86,400 s / 10 s = 8,640
// alarms (8.64% of the cap), which is what 17 Dec spent (8,089). Only 1 s for 24 h reaches 86,400.
import fs from 'node:fs';
import assert from 'node:assert/strict';

// The payload carries this only once the pending patch is deployed. Until then this checks the patch itself and says
// so, because a test that is red between the merge and the deploy is a test nobody keeps.
const root = new URL('..', import.meta.url);
const src = fs.readFileSync(new URL('worker/madrid-live.deployed', root), 'utf8');
if (!src.includes('function __alarmBudget')) {
  // 2026-12-19 (parent 06:20 Cairo): this read `worker/pending`, a directory that has never existed in this repo -
  // the lane parks an unmerged patch in `worker/parked`, so the test threw ENOENT instead of saying what it meant.
  const parked = fs.readdirSync(new URL('worker/parked', root)).filter((n) => n.endsWith('.patch'));
  const named = parked.find((n) => n.includes('alarm-budget'));
  assert.ok(named, 'the payload has no __alarmBudget and no alarm-budget patch is parked');
  const patch = fs.readFileSync(new URL('worker/parked/' + named, root), 'utf8');
  assert.ok(patch.includes('ALARM_CAP_DAY'), 'the parked patch must carry the day cap constant');
  assert.ok(patch.includes('function __alarmBudget'), 'the parked patch must carry the budget function');
  assert.ok(patch.includes('alarm_budget'), 'and it must say on the row why it widened');
  console.log('alarm budget: worker/parked/' + named + ' is not in the payload yet; the numbers below run after the deploy');
  process.exit(0);
}
const m = src.match(/const ALARM_CAP_DAY=[\s\S]*?function __alarmBudget\([\s\S]*?\n\}\n/);
assert.ok(m, '__alarmBudget and its constants must exist in the payload');
const { __alarmBudget } = new Function(`const TICK=1000;\n${m[0]}; return { __alarmBudget };`)();

// under the soft line nothing changes
let b = __alarmBudget(0, false, true, false);
assert.equal(b.ms, 10000, 'an active day under 60% keeps the 10 s gap');
assert.equal(b.throttled, null);
assert.equal(__alarmBudget(0, false, false, true).ms, 900000, 'idle keeps the 15 min heartbeat');

// the soft line widens the gap and says so
b = __alarmBudget(60000, false, true, false);
assert.equal(b.ms, 20000, '60% of the day: the active gap doubles');
assert.equal(b.throttled, 'alarm_budget', 'and the row says why');

// the hard line widens it again
b = __alarmBudget(85000, false, true, false);
assert.equal(b.ms, 30000, '85% of the day: 30 s');
assert.equal(b.throttled, 'alarm_budget');

// a followed club's live match is never slowed, at any spend
for (const used of [0, 60000, 85000, 99000, 100000]) {
  assert.equal(__alarmBudget(used, true, true, false).ms, 1000, `fav live at ${used} alarms must stay 1 s`);
}

// a full day active at 10 s is 8,640 alarms - 8.64% of the cap, far under the soft line
let used = 0, t = 0;
while (t < 24 * 3600e3) { used += 1; t += __alarmBudget(used, false, true, false).ms; }
assert.equal(used, 8640, `a 24 h active day at 10 s is 8,640 alarms, spent ${used}`);
assert.ok(used < 60000, 'and it never reaches the soft line, which is why the guard is a backstop');

// the only path to the cap is 1 s for 24 h, and that path is a followed match - exempt on purpose
let fav = 0;
for (let i = 0; i < 86400; i++) { assert.equal(__alarmBudget(fav++, true, true, false).ms, 1000); }
assert.equal(fav, 86400, '24 h at 1 s is 86,400 alarms = 86.4% of the cap, and it stays 1 s by the owner rule');
console.log(`alarm budget: 24 h at 10 s = ${used} alarms; the soft line needs 60,000; a favourite live stays 1 s`);

// node tests/a_stuck_run_is_seen_on_a_tick.test.mjs
// 2026-12-15 (parent 23:00 Cairo). The stuck guard was only asked when a lane came due. refresh-match-scorers run #84
// was created 20:30:11Z and still `in_progress` at 24 minutes - past the twenty-minute limit - and the worker said
// nothing, because that lane is only judged every 7200 s. A guard that is silent about the shape that actually
// happens is not a guard.
//
// The question this test asks of the new guard, before anything else: WHAT WILL IT BE SILENT ABOUT? It is silent
// about a lane whose run is younger than the limit (correct), and about a night with nothing in play (by decision).
// It is not silent about a run past the limit on a lane that is not due - that is the case that was missed.
//
// Pinned here, against the shipped payload:
//   1. nothing in play -> no api.github.com read at all;
//   2. a match in play -> every lane is asked, including lanes that are not due;
//   3. a run past the limit writes one err line naming the lane, the run, its age and the limit;
//   4. five minutes per lane: a second tick inside the window reads nothing;
//   5. ten minutes per line: a lane that stays stuck does not flood err.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function decl(name) {
  const m = payload.match(new RegExp('(?:const|let|var)\\s+' + name + '\\s*=\\s*(.+?);\\n'));
  assert.ok(m, 'the shipped payload declares ' + name);
  return m[1];
}
function fn(name) {
  let start = payload.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  if (payload.slice(Math.max(0, start - 6), start) === 'async ') start -= 6;
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

const shipped = [
  'const DSP_PLAN=' + decl('DSP_PLAN') + ';',
  'const DSP_STUCK_MIN=' + decl('DSP_STUCK_MIN') + ';',
  'const STUCK_SWEEP_MS=' + decl('STUCK_SWEEP_MS') + ';',
  'const STUCK_ERR_MS=' + decl('STUCK_ERR_MS') + ';',
  fn('__dspStuck'),
  fn('__stuckSweep'),
].join('\n');
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const build = (laneBusy) => new AsyncFunction('__laneBusy', shipped + '\nreturn __stuckSweep;')(laneBusy);

const NOW = Date.parse('2026-12-15T20:54:00Z');
const stuckCentre = { known: true, live: [{ n: 3512, status: 'in_progress', age_min: 24 }], superseded: [] };
const freshStats = { known: true, live: [{ n: 900, status: 'in_progress', age_min: 3 }], superseded: [] };
const idle = { known: true, live: [], superseded: [] };

function state(inPlay) {
  return { inPlayNow: inPlay, err: [], dsp: { 'refresh-centre': { at: NOW, n: 254, ok_at: NOW } } };
}

// 1. nothing in play: no read at all
{
  let calls = 0;
  const sweep = await build(async () => { calls++; return stuckCentre; });
  const st = state(0);
  const r = await sweep(st, NOW);
  assert.equal(calls, 0, 'a night with nothing in play costs nothing');
  assert.equal(st.err.length, 0);
  assert.equal(r.why, 'nothing in play');
}

// 2 + 3. a match in play: every lane is asked, and the stuck one is named
{
  let calls = 0;
  const sweep = await build(async (wf) => { calls++; return wf === 'refresh-centre' ? stuckCentre : (wf === 'refresh-stats' ? freshStats : idle); });
  const st = state(2);
  const r = await sweep(st, NOW);
  assert.equal(calls, decl('DSP_PLAN').match(/wf:/g).length, 'every lane in the plan is asked, due or not');
  assert.equal(r.checked, calls);
  assert.equal(st.err.length, 1, 'one stuck lane, one line');
  const line = st.err[0].e;
  assert.ok(line.includes('refresh-centre'), 'the line names the lane: ' + line);
  assert.ok(line.includes('#3512'), 'the line names the run: ' + line);
  assert.ok(line.includes('24 min'), 'the line carries the age: ' + line);
  assert.ok(line.includes('> ' + decl('DSP_STUCK_MIN')), 'the line carries the limit: ' + line);
  assert.equal(st.err[0].ch, 'dispatch');
  assert.equal(st.dsp['refresh-centre'].stuck, 1, 'the lane records that it was seen stuck');
  assert.equal(st.dsp['refresh-centre'].stuck_reason, 'stuck_run_older_than_timeout');
  assert.ok(!st.err.some(x => x.e.includes('refresh-stats')), 'a run at 3 minutes is not stuck and says nothing');
}

// 4. five minutes per lane: a second tick inside the window reads nothing
{
  let calls = 0;
  const sweep = await build(async () => { calls++; return stuckCentre; });
  const st = state(1);
  await sweep(st, NOW);
  const first = calls;
  await sweep(st, NOW + 60e3);
  assert.equal(calls, first, 'a tick one minute later does not read api.github.com again');
  await sweep(st, NOW + 5 * 60e3 + 1);
  assert.equal(calls, first * 2, 'after five minutes each lane is asked again');
}

// 5. ten minutes per line: a lane that stays stuck does not flood err
{
  const sweep = await build(async (wf) => (wf === 'refresh-centre' ? stuckCentre : idle));
  const st = state(1);
  await sweep(st, NOW);
  await sweep(st, NOW + 5 * 60e3 + 1);
  assert.equal(st.err.length, 1, 'the same stuck run is not repeated inside ten minutes');
  await sweep(st, NOW + 10 * 60e3 + 2);
  assert.equal(st.err.length, 2, 'after ten minutes it is said again, because it is still stuck');
}

// 6. the call is on the tick, not only in the due path
assert.ok(payload.includes('try{ await __stuckSweep(st, now); }catch(e){'),
  'the sweep runs on every tick');
assert.ok(payload.indexOf('await __stuckSweep(st, now)') > payload.indexOf('st.inPlayNow=__inPlay;'),
  'and it runs after the tick knows what is in play');

console.log('a stuck run is seen on a tick, not only when its lane comes due');

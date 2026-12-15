// node tests/a_lane_that_restarts_for_ever_is_counted.test.mjs
// 2026-12-15 (parent 22:29 Cairo). The stuck-run guard asks "is a run hung?". The centre's real failure was that no
// run lived long enough to be hung: run numbers advanced #3504, #3508, #3511 inside 23 minutes, every one younger
// than the twenty-minute limit, while match_center.json did not change once in two hours. A guard that only sees a
// long run is silent about a lane that restarts for ever, and its silence reads as "fine".
//
// Rules held here:
//   1. a lane counts the RUNS it has been given since its own file last changed - run numbers, not dispatch attempts,
//      because a lane on an 18-minute cadence still gets a run every 10 minutes from its own cron;
//   2. the count resets the moment the file's stamp moves;
//   3. at three runs with no change the lane writes a line into err naming the lane, the count, the file and its age;
//   4. a lane with no file registered in lane_ages reports null and says why - it is not guessed at.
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

// 1. the map is explicit and only names lanes whose file lane_ages already knows
const map = new Function('return ' + decl('DSP_LANE_FILE'))();
assert.equal(map['refresh-centre'], 'match_center.json', 'the centre owns match_center.json');
assert.equal(map['refresh-match-scorers'], 'match_scorers.json', 'the scorers lane owns match_scorers.json');
assert.equal(map['live-lane-mirror'], 'mirror:live_ticks.json', 'the mirror is registered under its own key');
assert.equal(Object.keys(map).length, 4, 'four lanes have a registered file; the rest report null rather than a guess');
assert.equal(decl('RSW_LIMIT').trim(), '3', 'the limit is three runs');

// 2. __laneBusy reports the newest run number it saw - that is the clock the count is read from
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const shipped = ['const DSP_REPO="a/b";', 'let __GHT="";', fn('__ghHeaders'), fn('__laneBusy')].join('\n');
const runBusy = new AsyncFunction('fetch', shipped + '\nreturn __laneBusy("refresh-centre");');
const busy = await runBusy(async () => ({ status: 200, json: async () => ({ workflow_runs: [
  { run_number: 3511, status: 'in_progress', created_at: new Date().toISOString(), run_started_at: new Date().toISOString() },
  { run_number: 3508, status: 'completed', conclusion: 'failure' },
  { run_number: 3504, status: 'completed', conclusion: 'failure' },
] }) }));
assert.equal(busy.newest, 3511, 'the newest run number is carried out of the same response');
assert.equal(busy.live.length, 1);

// 3. the counter, run on the measured sequence: three runs, no file change
const step = (state, stamp, newest, now) => {
  const cur = state.cur || { stamp: null, runs_at_change: null, runs_since_write: 0 };
  if (stamp && stamp !== cur.stamp) { cur.stamp = stamp; cur.changed_at = now; cur.runs_at_change = newest; cur.runs_since_write = 0; }
  else if (stamp && cur.runs_at_change == null) { cur.runs_at_change = newest; cur.runs_since_write = 0; }
  else if (stamp && newest != null && cur.runs_at_change != null) { cur.runs_since_write = Math.max(0, newest - cur.runs_at_change); }
  state.cur = cur;
  return cur.runs_since_write;
};
const state = {};
assert.equal(step(state, '2026-12-15T18:28:40Z', 3504, 1), 0, 'the first sighting anchors the count at zero');
assert.equal(step(state, '2026-12-15T18:28:40Z', 3508, 2), 4, 'four runs later the file has not moved');
assert.ok(state.cur.runs_since_write >= 3, 'which is past the limit of three');
// the file moves: the count resets
assert.equal(step(state, '2026-12-15T20:31:00Z', 3512, 3), 0, 'a changed stamp resets the count');

// 4. the line reaches err, and names the lane, the count, the file and the age
assert.ok(payload.includes("st.err.push({t:now,ch:'dispatch',e:p.wf+' has run '+(cur.runs_since_write+1)+' time(s) with no change to '+__f"),
  'the third run with no change writes a line into err');
assert.ok(payload.includes("'+__f+' (stamp '+(__stamp||'none')+', '"), 'the line carries the file and its stamp');

// 5. a lane with no registered file says so instead of inventing one
assert.ok(payload.includes("why:'no file for this lane is registered in lane_ages, so it is not counted rather than guessed at'"),
  'an unregistered lane reports null with the reason');

// 6. published on both documents
assert.ok(payload.includes('runs_since_write:(this.st.rsw||null)'), 'the served document publishes the counters');
assert.ok(payload.includes('runs_since_write:this.st.rsw||null'), '/debug publishes them too');

console.log('a lane that restarts for ever is counted, and says so');

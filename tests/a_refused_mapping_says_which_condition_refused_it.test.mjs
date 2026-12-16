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

/* every way out of the write loop is counted, and every counter has the name of its condition */
const drops = ['already_mapped', 'no_team_id', 'team_id_mismatch', 'one_team_id_kickoff_mismatch', 'written'];
for (const d of drops) assert.ok(code.includes(`__drop.${d}++`), `the ${d} exit is counted`);

assert.ok(code.includes('__drop.already_mapped++; continue;'), 'the already-mapped skip counts itself');
assert.ok(code.includes("if(verdict==='no_team_id'){ xwRefused++; __drop.no_team_id++; continue; }"),
  'and the two refusals that used to share one counter are separated by name');
assert.ok(code.includes("if(verdict==='team_id_mismatch'){ xwRefused++; __drop.team_id_mismatch++; continue; }"));
assert.ok(code.includes('__drop.one_team_id_kickoff_mismatch++; continue;'));
assert.ok(code.includes('__drop.written++'), 'and the one exit that writes is counted too');

/* the counter that was declared on 2026-12-13 and never published now reaches the log */
assert.ok(code.includes('st.mapLog.xw_refused=xwRefused'), 'xwRefused is published, not just incremented');
assert.ok(code.includes('st.mapLog.mapped_dropped_by=__drop'));

/* the log keeps its fixed shape: the two new keys are in the declared key list */
const keys = code.match(/const __MAP_LOG_KEYS = \[([\s\S]*?)\];/);
assert.ok(keys, 'the key list is in the payload');
for (const k of ['mapped_dropped_by', 'xw_refused']) assert.ok(keys[1].includes(`'${k}'`), `${k} is in the fixed key set`);

/* and the shaper carries them through: run it */
const start = code.indexOf('const __MAP_LOG_KEYS');
const end = code.indexOf('\n}', code.indexOf('function __mapLogShape(')) + 2;
const shape = new Function(`${code.slice(start, end)}\nreturn __mapLogShape;`)();
const full = shape({ t: 'x', need: 15, mapped: 0, mapped_dropped_by: { already_mapped: 9, written: 0 }, xw_refused: 0 });
assert.deepEqual(full.mapped_dropped_by, { already_mapped: 9, written: 0 });
assert.equal(full.xw_refused, 0, 'a measured zero stays a zero');
const early = shape({ t: 'x', need: 0 });
assert.equal(early.mapped_dropped_by, null, 'a tick that never reached the loop says null, not an empty object');
assert.deepEqual(Object.keys(full).sort(), Object.keys(early).sort(), 'and the key set does not move');

console.log('a refused mapping says which condition refused it');

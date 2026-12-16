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

/* ---- the general rule: no state log may be assigned in two places with two key sets ---- */
function topKeys(body) {
  const keys = []; let depth = 0;
  for (let i = 0; i < body.length; i++) {
    const c = body[i];
    if ('{[('.includes(c)) depth++;
    else if ('}])'.includes(c)) depth--;
    else if (depth === 0 && (i === 0 || ' ,\n'.includes(body[i - 1]))) {
      const m = /^([A-Za-z_$][\w$]*)\s*:/.exec(body.slice(i));
      if (m) { keys.push(m[1]); i += m[0].length - 1; }
    }
  }
  return keys.sort();
}
const shapes = new Map();
for (const m of code.matchAll(/\bst\.([A-Za-z_$][\w$]*)\s*=\s*\{/g)) {
  const name = m[1];
  const start = m.index + m[0].length - 1;
  let depth = 0, j = start;
  for (; j < code.length; j++) { if (code[j] === '{') depth++; else if (code[j] === '}') { depth--; if (depth === 0) break; } }
  const k = topKeys(code.slice(start + 1, j));
  if (!shapes.has(name)) shapes.set(name, new Set());
  shapes.get(name).add(k.join(','));
}
const split = [...shapes].filter(([, sets]) => sets.size > 1).map(([n]) => n);
assert.deepEqual(split, [], `these logs are published in more than one shape: ${split.join(', ')}`);

/* ---- and the two shapers that make that true for the logs that had already split ---- */
for (const f of ['function __pinLogShape(', 'function __mapLogShape(']) assert.ok(code.includes(f), `${f.slice(9, -1)} is in the payload`);
function shaper(fn) {
  const start = code.indexOf(`const __${fn === 'pin' ? 'PIN' : 'MAP'}_LOG_KEYS`);
  const end = code.indexOf('\n}', code.indexOf(`function __${fn}LogShape(`)) + 2;
  return new Function(`${code.slice(start, end)}\nreturn __${fn}LogShape;`)();
}
const pin = shaper('pin'), map = shaper('map');

/* the two shapes pinLog actually published on 2026-12-16 */
const pinEarly = { t: 'a', need: 0, games: 0, pinned: 0, orphan_verdicts_cleared: 0, team_id_mismatch: 0,
  team_id_unverified: 0, static_checked: 3, static_refused: 0, static_unverified: 0, dyn_refused: 2, stale_pin: 1, ev: [] };
const pinMain = { t: 'b', need: 4, games: 9, pinned: 1, orphan_verdicts_cleared: 0, min: 1.2, margin: 0.2,
  fold_empty: 0, team_id_mismatch: 1, team_id_unverified: 2, static_checked: 3, static_refused: 0, static_unverified: 1, ev: [{ k: 1 }] };
const a = pin(pinEarly), b = pin(pinMain);
assert.deepEqual(Object.keys(a).sort(), Object.keys(b).sort(), 'both pinLog paths publish the same key set');
assert.equal(b.dyn_refused, null, 'a value the main path does not measure is null, not missing');
assert.equal(a.min, null, 'and the same the other way round');
assert.equal(a.dyn_refused, 2, 'what the early path did measure survives');
for (const k of ['team_no_id', 'team_one_loose']) assert.ok(k in b, `${k} is published, not just counted`);

/* map_log keeps its own shape too */
const m1 = map({ t: 'a', need: 1, mapped: 0, mapped_dropped_by: { written: 0 } }), m2 = map({ t: 'b' });
assert.deepEqual(Object.keys(m1).sort(), Object.keys(m2).sort(), 'map_log still has one shape');

/* ---- idle_inputs is written once and called twice ---- */
assert.equal((code.match(/idle_inputs:__idleInputs\(this\.st\)/g) || []).length, 2, 'both places call the one function');
assert.equal((code.match(/idle_inputs:\(\(\)=>\{/g) || []).length, 0, 'and no copy of the body is left inline');
assert.ok(code.includes('function __idleInputs(st)'), 'the function exists');

/* ---- the pin guard names its condition ---- */
assert.ok(code.includes("st.pinSkip={at:now,reason:'too_soon'}"), 'the interval names itself');
assert.ok(code.includes("st.pinSkip={at:now,reason:'no_games'}"), 'and so does an empty feed');
assert.ok(code.includes('st.pinRanN=(st.pinRanN||0)+1'), 'a run is counted when it starts');
assert.ok(code.includes('pin_skip_reason:'), 'and /debug publishes the reason');

console.log('every log publishes one shape');

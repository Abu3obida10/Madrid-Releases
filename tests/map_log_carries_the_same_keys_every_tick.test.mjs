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

assert.ok(code.includes('function __mapLogShape('), 'the shipped payload shapes map_log before it is published');

const start = code.indexOf('const __MAP_LOG_KEYS');
const end = code.indexOf('\n}', code.indexOf('function __mapLogShape(')) + 2;
assert.ok(start >= 0 && end > start, 'and carries the key list and the shaper together');
const shaper = code.slice(start, end);

const shape = new Function(`${shaper}\nreturn __mapLogShape;`)();

/* the two shapes the live route actually published on 2026-12-16 */
const full = { t: '2026-12-16T09:14:12.903Z', need: 37, mapped: 22, map_fixed: 0, xw: 393, xw_err: null, ar: 3,
  ar_log: [{ key: 'k' }], ar_amb: 0, ar_games: 351, fz: 15, fz_ev: [{ key: 'k', none: true }], fz_games: 351,
  mapped_total: 25, games: 351 };
const truncated = { t: '2026-12-16T09:44:27.699Z', need: 15, mapped: 0, map_fixed: 0, xw: 393, xw_err: null, ar: 0, ar_log: [], ar_amb: 0 };
const early = { t: '2026-12-16T10:00:00.000Z', need: 0, mapped: 0, map_fixed: 2 };

const keysOf = (o) => Object.keys(o).sort();
const a = shape(full), b = shape(truncated), c = shape(early);

assert.deepEqual(keysOf(a), keysOf(b), 'two ticks of different shapes publish the same key set');
assert.deepEqual(keysOf(b), keysOf(c), 'and so does a tick that returned before it started');

const unmeasured = ['ar_games','fz','fz_ev','mapped_total','games','fz_games','ar_amb_sample'];
for (const k of unmeasured) {
  assert.ok(k in b, `the truncated tick still carries ${k}`);
  assert.equal(b[k], null, `${k} on the truncated tick is null, not missing and not zero`);
  assert.ok(k in c, `the early tick still carries ${k}`);
  assert.equal(c[k], null, `${k} on the early tick is null`);
}
for (const k of ['need','mapped','map_fixed','xw','xw_err','ar','ar_amb','ar_log']) {
  assert.ok(k in b, `the truncated tick carries ${k}, which it did measure`);
}

/* a measured zero is not null: the difference between "we looked and found none" and "we never looked" */
assert.equal(b.need, 15, 'a measured number survives');
assert.equal(b.mapped, 0, 'a measured zero stays a zero');
assert.equal(b.ar, 0, 'and so does the Arabic pass count');
assert.equal(a.fz, 15, 'the full tick keeps what it measured');
assert.equal(a.mapped_total, 25);
assert.equal(a.games, 351);
assert.deepEqual(a.fz_ev, [{ key: 'k', none: true }], 'the sample rides along unchanged');

/* the samples are keys like any other: null when the pass that collects them did not run */
assert.equal(b.fz_ev, null, 'a pass that did not run contributes a null sample, not a missing key');
assert.deepEqual(b.ar_log, [], 'a pass that did run keeps its (empty) sample list');
assert.equal(b.fz_games, null, 'and the pool size it never counted is null');

/* and it must survive a missing log entirely */
const d = shape(null);
assert.deepEqual(keysOf(d), keysOf(a), 'even with no log at all the key set is the same');
assert.equal(d.t, null);

console.log('map_log carries the same keys every tick');

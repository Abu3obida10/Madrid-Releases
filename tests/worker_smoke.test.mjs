// node tests/worker_smoke.test.mjs
// Loads the shipped payload as a module and runs the tick builder once. `node --check` is a syntax check, not a run:
// on 2026-12-13 a patch passed `node --check` and took /live_ticks.json to zero rows with
// "ReferenceError: st is not defined at Hub.ticks", because a name that exists only in a sibling method was used
// inside ticks(). This test would have caught it before the deploy.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const open = payload.indexOf('name="worker.js"');
const from = payload.indexOf('\n\n', open) + 2;
const to = payload.indexOf('\n--', from);
const file = join(tmpdir(), 'worker-smoke-' + process.pid + '.mjs');
writeFileSync(file, payload.slice(from, to));

// these three live in the bundle's other parts (parse.js, rss.js, sources.js); the entry module reads them as globals
globalThis.MAP365 = globalThis.MAP365 || {};
globalThis.resolveGoals = globalThis.resolveGoals || (() => []);
globalThis.classifyNews = globalThis.classifyNews || (() => null);

const { Hub } = await import(pathToFileURL(file).href);
unlinkSync(file);
const now = Date.now();
const row = (over) => Object.assign({ h: 1, a: 0, status: 'LIVE', status365: 'LIVE', status365_text: '45',
  lastSeenAt: now - 30e3, minute: 45, minute_text: "45'", minute_at: now - 30e3, seen: [], events: [], pending: [],
  seq: 0, home: 'a', away: 'b', baseline: '365scores', off: false }, over);
const build = (m) => {
  const inst = Object.create(Hub.prototype);
  inst.st = { m, off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  return { out: inst.ticks(false, false), st: inst.st };
};

// 1. the builder runs and returns the row it was given
{
  const { out } = build({ '2026-12-13|12:00|ys:1|ys:2': row() });
  const keys = Object.keys(out.matches || {});
  assert.equal(keys.length, 1);
  assert.equal(out.matches[keys[0]].status, 'LIVE');
  assert.equal(out.matches[keys[0]].home_goals, 1);
}
// 2. a negative score never leaves the builder as a score
{
  const { out, st } = build({ '2026-12-06|15:45|ys:1|ys:2': row({ h: -1, a: -1 }) });
  const r = out.matches['2026-12-06|15:45|ys:1|ys:2'];
  assert.equal(r.home_goals, null);
  assert.equal(r.away_goals, null);
  assert.equal(r.home_goals_invalid, -1);
  assert.ok(st.err.some((e) => e.ch === 'range'), 'the invalid score is logged');
}
console.log('worker smoke: 2 cases pass');

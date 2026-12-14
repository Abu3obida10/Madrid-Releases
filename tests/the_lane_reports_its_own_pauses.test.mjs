// node tests/the_lane_reports_its_own_pauses.test.mjs
// 2026-12-14 (parent 12:21 Cairo): three numbers nobody could read. How long the lane spends paused, when ysscores
// last answered, and how many challenges fall in each hour. Without them a monitor sees a cumulative counter and
// guesses: measured that morning, 208 challenges over the lane's life, four in the last hour, and no way to say what
// share of the day was spent paused.
//
// Also renamed here: `detections_this_hour` counted detail READS (st.detH, the 400/hour cap), not detections. A field
// whose name says one thing and whose value counts another is read wrong by everyone who reads it - I read it wrong
// in a report this morning.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const dir = mkdtempSync(join(tmpdir(), 'pauses-'));
for (const part of payload.split('\n--')) {
  const name = part.match(/name="([^"]+)"/);
  if (!name) continue;
  if (name[1].endsWith('.js') || name[1].endsWith('.mjs')) {
    writeFileSync(join(dir, name[1]), part.slice(part.indexOf('\n\n') + 2));
  }
}
globalThis.MAP365 = globalThis.MAP365 || {};
globalThis.resolveGoals = globalThis.resolveGoals || (() => []);
globalThis.classifyNews = globalThis.classifyNews || (() => null);

const { Hub } = await import(pathToFileURL(join(dir, 'worker.js')).href);
const inst = Object.create(Hub.prototype);
inst.st = { m: {}, off: {}, fx: [], ok: {}, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0,
  active: false, idle: true, parked: [], glog: [], s365log: [], deg: {}, req: {}, cards: {}, alerts: {}, dyn: {},
  ysChalN: 208, ysChalStep: 44, ysPause: Date.now() + 300e3, ysLast200: Date.parse('2026-12-14T09:17:00Z'),
  pausedMs: 0, detH: { h: 499234, n: 7 },
  chalByHour: { [Math.floor(Date.now() / 3600e3)]: 4 } };
inst.dt = { det: {} };
inst.load = async () => {}; inst.loadDet = async () => {}; inst.applyDyn = () => {}; inst.save = async () => {};
inst.s = { storage: { get: async () => null, put: async () => {}, setAlarm: async () => {}, deleteAlarm: async () => {} } };

const d = await (await inst.fetch(new Request('https://worker.example/debug'))).json();
const y = d.ys_urls || {};
// lane_blocked is written by the ticks document, not by /debug: measured this morning that the two fields live only
// in /live_ticks.json, which is why the monitor that read /debug was blind to them.
const lt = await (await inst.fetch(new Request('https://worker.example/live_ticks.json'))).json();
const lb = lt.lane_blocked || {};

assert.ok('last_200_utc' in y, '/debug publishes when ysscores last answered');
assert.equal(y.last_200_utc, '2026-12-14T09:17:00.000Z');
assert.ok('paused_ms_total' in y, '/debug publishes the accumulated pause');
assert.equal(typeof y.paused_ms_total, 'number');
assert.ok('challenges_by_hour' in y, '/debug publishes challenges per hour');
assert.equal(Object.keys(y.challenges_by_hour || {}).length, 1, 'one hour bucket in this fixture');
assert.equal(Object.values(y.challenges_by_hour)[0], 4);

assert.ok('detail_reads_this_hour' in lb, 'the detail-read counter is named for what it counts');
assert.equal(lb.detail_reads_this_hour, 7);
assert.ok(!('detections_this_hour' in lb), 'the old name is gone, not kept beside the new one');

assert.ok(payload.includes('st.ysLast200=now;'), 'a 200 is what records a last answer');
assert.ok(!payload.includes('st.ysLast200=now; } else'), 'and nothing else sets it');

rmSync(dir, { recursive: true, force: true });
console.log('lane pause counters: 9 assertions passed');

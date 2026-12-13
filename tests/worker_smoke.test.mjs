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

// 3. a delayed row does not freeze for ever: past the kickoff window it is unknown, not delayed
const koKey = (minAgo) => {
  const d = new Date(now - minAgo * 60e3);
  const p2 = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}|${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}|ys:1|ys:2`;
};
{
  const k = koKey(250);
  const { out } = build({ [k]: row({ status: 'DELAYED', status365: 'DELAYED', status365_text: 'Delayed',
    minute: null, minute_text: null, minute_at: now - 250 * 60e3, h: null, a: null, lastSeenAt: now - 240 * 60e3 }) });
  const r = out.matches[k];
  assert.equal(String(r.status).toLowerCase(), 'unknown',
    'a row still saying delayed 250 min after kickoff must not stay delayed');
}
// 4. a genuinely delayed row inside the window keeps saying delayed
{
  const k = koKey(20);
  const { out } = build({ [k]: row({ status: 'DELAYED', status365: 'DELAYED', status365_text: 'Delayed',
    minute: null, minute_text: null, minute_at: now - 20 * 60e3, h: null, a: null, lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  assert.equal(String(r.status).toUpperCase(), 'DELAYED', '20 min after kickoff the row is still delayed');
}

// 5. a row whose status is UNKNOWN is not a live row: it must not reach the live digest or a channel-added row
{
  const k = koKey(250);
  const inst = Object.create(Hub.prototype);
  inst.st = { m: { [k]: row({ status: 'UNKNOWN', status365: 'UNKNOWN', minute: null, minute_text: null,
    minute_at: now - 250 * 60e3, h: null, a: null, lastSeenAt: now - 240 * 60e3 }) },
    off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  const d = inst.liveDigest(now);
  assert.equal(d.count, 0, 'an UNKNOWN row is not in play');
}
// 6. the lineups path is spelled two ways: the files on disk use 2026_12_13, the app builds 2026-12-13.
// A 404 for a file that exists is the worst kind of wrong answer, so both spellings resolve to the name on disk.
{
  const dashed = 'lineups/2026-12-13_11_30_ys_8543_ys_8686.json';
  const under  = 'lineups/2026_12_13_11_30_ys_8543_ys_8686.json';
  assert.equal(Hub.__lvLineupKey(dashed), under, 'the dashed date is normalised to the name on disk');
  assert.equal(Hub.__lvLineupKey(under), under, 'a name already on disk is left alone');
  assert.equal(Hub.__lvLineupKey('match_details/index.json'), 'match_details/index.json', 'only lineups paths are touched');
}
console.log('worker smoke: 6 cases pass');

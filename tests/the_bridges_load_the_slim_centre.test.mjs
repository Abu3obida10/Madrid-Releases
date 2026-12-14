// node tests/the_bridges_load_the_slim_centre.test.mjs
// 2026-12-14 (parent 09:49 Cairo): the centre passed the worker's parse limit and every route was served without the
// overlay. The fix reads match_center.slim.json first and keeps the full file as a fallback.
//
// This test exists because the first version of that fix passed `node --check` and a text assertion and still broke
// the served document: the third fetch was added to the array but not to the destructuring, so __keyBridges threw
// `rslim is not defined` and the served /live_ticks.json carried `map_n: 0, legacy_n: 0, translated: 0,
// untranslated: 384` - key translation off on every row. Only running the route shows that.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
// every module of the multipart payload, written beside each other: the worker imports its siblings by name, so
// extracting worker.js alone is a test that only passes where those files happen to be lying around.
const dir = mkdtempSync(join(tmpdir(), 'bridges-'));
for (const part of payload.split('\n--')) {
  const name = part.match(/name="([^"]+)"/);
  if (!name) continue;
  const body = part.slice(part.indexOf('\n\n') + 2);
  if (name[1].endsWith('.js') || name[1].endsWith('.mjs')) writeFileSync(join(dir, name[1]), body);
}
const file = join(dir, 'worker.js');

globalThis.MAP365 = globalThis.MAP365 || {};
globalThis.resolveGoals = globalThis.resolveGoals || (() => []);
globalThis.classifyNews = globalThis.classifyNews || (() => null);

const SLIM = { schema: 1, generated_utc: '2026-12-14T08:00:00Z',
  matches: [{ match_key: '2026-12-13|20:00|ys:1|ys:2', legacy_keys: ['old-key-1'] }] };
const FULL = { schema: 1, generated_utc: '2026-12-14T08:00:00Z',
  matches: [{ match_key: '2026-12-13|20:00|ys:1|ys:2', legacy_keys: ['old-key-1'] }] };
const STATS = { key_map: {} };

const stub = (opts) => async (url) => {
  const u = String(url && url.url ? url.url : url);
  if (u.includes('match_stats.json')) return new Response(JSON.stringify(STATS), { status: 200 });
  if (u.includes('match_center.slim.json')) {
    return opts.slimMissing ? new Response('not found', { status: 404 })
      : new Response(JSON.stringify(SLIM), { status: 200 });
  }
  if (u.includes('match_center.json')) return new Response(JSON.stringify(FULL), { status: 200 });
  return new Response('{}', { status: 200 });
};

const serve = async () => {
  const { Hub } = await import(pathToFileURL(file).href + '?v=' + Math.random());
  const inst = Object.create(Hub.prototype);
  inst.st = { m: {}, off: {}, fx: [], ok: {}, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0,
    active: true, idle: false, parked: [], glog: [], s365log: [], deg: {}, req: {}, cards: {}, alerts: {}, dyn: {} };
  inst.dt = { det: {} };
  // the route normally loads its own state from storage; this test is about the bridge, not the storage
  inst.load = async () => {}; inst.loadDet = async () => {}; inst.applyDyn = () => {}; inst.save = async () => {};
  inst.s = { storage: { get: async () => null, put: async () => {}, setAlarm: async () => {},
    deleteAlarm: async () => {} } };
  const res = await inst.fetch(new Request('https://worker.example/live_ticks.json'));
  return res.json();
};

// 0. every fetch in the loader is destructured, and every destructured name is fetched
// This is the check the first version of the patch failed: the third fetch was added to the array and the
// destructuring still said `[rs,rc]`, so the served document carried `rslim is not defined` and key translation
// was off on every row.
{
  const m = payload.match(/const \[([^\]]+)\]\s*=\s*await Promise\.all\(\[([\s\S]*?)\]\);/);
  assert.ok(m, 'the loader destructures its fetches');
  const names = m[1].split(',').map((x) => x.trim()).filter(Boolean);
  const fetches = (m[2].match(/fetch\(/g) || []).length;
  assert.equal(names.length, fetches, 'destructured ' + names.join(',') + ' against ' + fetches + ' fetch(es)');
}

// 1. the slim file is what gets loaded, and the bridges do not throw
{
  globalThis.fetch = stub({ slimMissing: false });
  const doc = await serve();
  assert.equal(doc.ticks_keys.bridge_error, null, 'the bridge must not throw: ' + doc.ticks_keys.bridge_error);
  assert.equal(doc.ticks_keys.map_n, 0, 'match_stats carries the map; this stub carries none');
  assert.equal(doc.ticks_keys.legacy_n, 1, 'the legacy key came from the slim centre');
  // the route only writes centre_skipped when there is something to skip, so absence is the healthy case
  assert.ok(!doc.centre_skipped, 'a slim file under the limit is not a skip: ' + doc.centre_skipped);
}

// 2. a missing slim file falls back to the full centre and says so
{
  globalThis.fetch = stub({ slimMissing: true });
  const doc = await serve();
  assert.equal(doc.ticks_keys.bridge_error, null, 'the fallback must not throw either');
  assert.equal(doc.ticks_keys.legacy_n, 1, 'the full file carried the same legacy key');
  assert.match(String(doc.centre_skipped || ''), /slim/, 'the body says the slim file was not the one served');
}

rmSync(dir, { recursive: true, force: true });
console.log('bridge tests: 3 passed');

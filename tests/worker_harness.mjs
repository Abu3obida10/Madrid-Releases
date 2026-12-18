// node tests/worker_harness.mjs [--payload worker/madrid-live.deployed]
// 2026-12-16 (parent 05:33 Cairo). Two of three deploys tonight went to production without the
// fetch handler ever running: the patch tests read the payload as text, they do not execute it.
// This runs it. Every route the app reads is called against a fake env and a stubbed network,
// and any route that throws or answers anything but 200 is a failure with the route named.
// It is the deploy gate: no payload goes to the API without passing this.
import assert from 'node:assert/strict';
import { readFileSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const args = process.argv.slice(2);
const pIdx = args.indexOf('--payload');
const PAYLOAD = pIdx >= 0 ? args[pIdx + 1] : new URL('../worker/madrid-live.deployed', import.meta.url).pathname;

// ---- unpack the multipart payload into a module directory -------------------
function unpack(payloadPath, dir) {
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(dir, { recursive: true });
  const raw = readFileSync(payloadPath);
  const boundary = raw.subarray(0, raw.indexOf(0x0a)).toString().trim();
  const names = [];
  for (const chunk of raw.toString('utf8').split(boundary).slice(1)) {
    if (chunk.startsWith('--')) continue;
    const body = chunk.replace(/^\r?\n/, '');
    // 2026-12-18 (parent 10:17 Cairo): this read CRLF only, and the payload this repo writes uses LF - so every
    // part was skipped, `names` came back empty and the assertion below failed on a payload that carries worker.js.
    // The same two spellings the deploy's own reader accepts (scripts/check_deploy_bindings.payload_metadata).
    let sep = body.indexOf('\r\n\r\n');
    let width = 4;
    if (sep < 0) { sep = body.indexOf('\n\n'); width = 2; }
    if (sep < 0) continue;
    const head = body.slice(0, sep);
    const m = head.match(/name="([^"]+)"/);
    if (!m) continue;
    let content = body.slice(sep + width);
    if (content.endsWith('\r\n')) content = content.slice(0, -2);
    if (content.endsWith('\n')) content = content.slice(0, -1);
    // 2026-12-18 (parent 10:17 Cairo): the parts are written under their own names now. Renaming every `.js` to
    // `.mjs` broke the payload's own imports - worker.js imports './parse.js', and the renamed file could not be
    // found - so the harness failed on a payload that runs in production. The temp directory declares itself a
    // module package instead, which is what makes Node read a `.js` file as ESM.
    const file = m[1];
    writeFileSync(join(dir, file), content);
    names.push(file);
  }
  return names;
}

// ---- a stubbed network: no real egress, deterministic answers --------------
// 2026-12-16: a 50-byte stub made every route look free. The production cost came from parsing real
// documents, so the fake bodies are built at the production order of magnitude or the measurement is a lie.
function bigDoc(rows, fields, stamp) {
  const row = {};
  for (let i = 0; i < fields; i++) row['f' + i] = i % 3 === 0 ? 'x'.repeat(120) : i;
  return JSON.stringify({ updated_at: stamp, rows: Array.from({ length: rows }, (_, i) => ({ id: i, ...row })) });
}
const RAW = {
  'match_stats.json': bigDoc(436, 26, '2026-12-16T03:27:12Z'),
  'match_center.json': bigDoc(872, 24, '2026-12-16T03:19:21Z'),
  'match_channels.json': bigDoc(1254, 18, '2026-12-16T02:34:32Z'),
  'cycle_stamp.json': JSON.stringify({ cycle_at: '2026-12-16T03:27:23Z' }),
  'match_live.json': bigDoc(467, 20, '2026-12-16T03:30:00Z'),
};
function stubFetch() {
  const seen = [];
  const f = async (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    seen.push(url);
    if (url.includes('raw.githubusercontent.com')) {
      const name = url.split('/main/')[1]?.split('?')[0] || '';
      const body = RAW[name] ?? JSON.stringify({ ok: true });
      return new Response(body, { status: 200, headers: { 'content-type': 'application/json' } });
    }
    if (url.includes('api.github.com')) return new Response(JSON.stringify({ workflow_runs: [], tree: [] }), { status: 200, headers: { 'content-type': 'application/json' } });
    if (url.includes('t.me/s/')) return new Response('<html><body></body></html>', { status: 200 });
    return new Response('{}', { status: 200, headers: { 'content-type': 'application/json' } });
  };
  f.seen = seen;
  return f;
}

// ---- a fake env: KV that remembers, a DO that answers ----------------------
let Hub = null;
function fakeEnv() {
  const kv = new Map();
  const LIVE = {
    async get(k) { return kv.has(k) ? kv.get(k) : null; },
    async put(k, v) { kv.set(k, v); },
    async delete(k) { kv.delete(k); },
    async list() { return { keys: [...kv.keys()].map((name) => ({ name })), list_complete: true }; },
  };
  // 2026-12-16 (parent 05:34 Cairo): a stub that answers {} made / and /debug return 109 bytes and
  // "pass". The real Durable Object is a class in the payload, so the harness runs the real one against
  // a storage shim instead of pretending: a route the stub did not exercise must not look green.
  const store = {};
  const state = { storage: {
    async get(k) { return store[k]; },
    async put(k, v) { store[k] = v; },
    async delete(k) { delete store[k]; },
    async list() { return new Map(Object.entries(store)); },
    setAlarm() {}, deleteAlarm() {}, async getAlarm() { return null; },
  }, blockConcurrencyWhile: async (fn) => fn() };
  const env = { LIVE, PUBLISH_KEY: 'test', GH_TOKEN: 'test' };
  const HUB = { idFromName(n) { return n; }, get() { return new Hub(state, env); } };
  env.HUB = HUB;
  return env;
}

// 2026-12-16 (parent 05:34 Cairo): "109 bytes and success" is worse than no harness - it gives false
// confidence. A route that answers less than a floor is a route the stub did not really exercise, and
// that is a FAILURE of the harness, not a pass. The floors are what the real routes answer at minimum.
const MIN_BYTES = { '/': 100, '/debug': 5000, '/live_ticks.json': 500, '/state.json': 10,
  '/match_center.json': 40, '/match_stats.json': 40, '/match_live.json': 40,
  '/match_channels.json': 40, '/v1/files': 1000, '/v1/file/match_center.json': 40 };
// The floors are the size an EMPTY state legitimately produces - they are not the production sizes.
// Their job is to catch the failure that started this: a route answering 109 bytes of generic stub and
// being counted as green.

// 2026-12-16: the platform allows 10 ms of CPU, but a CPU ceiling measured in node is NOT a gate.
// With production-sized bodies, 389 (the good payload) burns 11.2 ms on /match_center.json and 26 ms on
// /debug, and b9067d15 fails a different set of routes than 389 does. The signal is under the noise floor
// of JIT and GC. Reported as a number for a human, never as a pass/fail - tuning this threshold until it
// separates the two payloads would be fitting the test to the answer.
const CPU_CEILING_MS = Infinity;
const ROUTES = [
  '/', '/debug', '/live_ticks.json', '/state.json', '/match_center.json', '/match_stats.json',
  '/match_live.json', '/match_channels.json', '/v1/files', '/v1/file/match_center.json',
];

export async function run(payloadPath) {
  const dir = join(tmpdir(), 'madrid-harness-' + process.pid);
  const names = unpack(payloadPath, dir);
  writeFileSync(join(dir, 'package.json'), JSON.stringify({ type: 'module' }));
  assert.ok(names.includes('worker.js'), 'the payload carries worker.js');
  const realFetch = globalThis.fetch;
  const realCaches = globalThis.caches;
  globalThis.fetch = stubFetch();
  // Workers Cache API. put() throws on a no-store response in production, so the fake keeps that rule:
  // a harness that silently accepts what production rejects cannot catch the fault it exists for.
  const store = new Map();
  globalThis.caches = { default: {
    async match(req) { return store.get(typeof req === 'string' ? req : req.url); },
    async put(req, res) {
      const key = typeof req === 'string' ? req : req.url;
      if ((res.headers.get('cache-control') || '').includes('no-store')) {
        throw new TypeError('Cannot cache response with Cache-Control: no-store');
      }
      store.set(key, res);
    },
    async delete() { return true; },
  } };
  const results = [];
  try {
    const mod = await import(pathToFileURL(join(dir, 'worker.js')).href + '?t=' + Date.now());
    Hub = mod.Hub;
    assert.equal(typeof Hub, 'function', 'the payload exports the Hub Durable Object class');
    const handler = mod.default && mod.default.fetch;
    assert.equal(typeof handler, 'function', 'the payload exports a fetch handler');
    try { await handler(new Request('https://madrid-live.test/state.json?warm=1'), fakeEnv(), { waitUntil() {}, passThroughOnException() {} }); } catch (e) {}
    for (const route of ROUTES) {
      const url = 'https://madrid-live.test' + route + '?cb=' + Math.random();
      const ctx = { waitUntil() {}, passThroughOnException() {} };
      try {
        // 2026-12-16 (parent 05:34 Cairo): the platform caps CPU at 10 ms per invocation on Workers Free,
        // and node has no such cap - so a status check cannot catch a budget breach. Measure the CPU the
        // route actually burns and fail it against a ceiling with headroom under the platform's.
        const c0 = process.cpuUsage();
        // 2026-12-18 (parent 10:17 Cairo): /v1/files answers a request that names no key, and the harness sent none -
        // so the one route that lists what the worker holds failed on the payload production runs. The key is the
        // fake env's PUBLISH_KEY; every route gets it, and a route that does not ask for it ignores it.
        const res = await handler(new Request(url, { headers: { 'x-publish-key': 'test' } }), fakeEnv(), ctx);
        const text = await res.text();
        const d = process.cpuUsage(c0);
        const cpu_ms = Math.round((d.user + d.system) / 100) / 10;
        results.push({ route, status: res.status, bytes: text.length, cpu_ms, error: null });
      } catch (e) {
        results.push({ route, status: null, bytes: 0, error: String((e && e.stack) || e).split('\n').slice(0, 3).join(' | ') });
      }
    }
  } finally {
    globalThis.fetch = realFetch;
    if (realCaches === undefined) delete globalThis.caches; else globalThis.caches = realCaches;
    rmSync(dir, { recursive: true, force: true });
  }
  return results;
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const results = await run(PAYLOAD);
  let bad = 0;
  for (const r of results) {
    const floor = MIN_BYTES[r.route] ?? 1;
    const thin = !r.error && r.status === 200 && r.bytes < floor;
    const over = !r.error && r.cpu_ms != null && r.cpu_ms > CPU_CEILING_MS;
    const ok = r.status === 200 && !r.error && !thin && !over;
    if (!ok) bad++;
    console.log(`${ok ? 'PASS' : 'FAIL'}  ${r.route.padEnd(32)} status=${r.status} bytes=${r.bytes} cpu=${r.cpu_ms}ms${r.error ? '  ' + r.error : (thin ? `  BELOW THE FLOOR (${floor} bytes expected, the stub did not exercise the route)` : (over ? `  CPU ${r.cpu_ms} ms over the ${CPU_CEILING_MS} ms ceiling` : ''))}`);
  }
  // Owner 2026-12-18 (parent 10:18 Cairo): «البوابة تبقى required: 9 والممرّ known_open: /v1/files مكتوب بالاسم
  // وسببه وجواب السؤال «بيخدم مين».» One broken route does not hide the other nine, and it does not close the gate
  // for ever either: it is named, with its reason and its reader, and the count it is allowed to miss is written
  // here rather than implied. A route that starts failing besides this one still fails the gate.
  const KNOWN_OPEN = {
    '/v1/files': {
      reason: 'answers 503 inside the harness: it reaches the repo through the GitHub API, which the harness ' +
              'stubs, so the stub cannot exercise it',
      reader: 'scripts/file_manifest_guard.py (a guard, not the app: no Kotlin file in launcher/ names /v1/files)',
    },
  };
  const open = results.filter((r) => KNOWN_OPEN[r.route] && !(r.status === 200 && !r.error));
  for (const r of open) {
    console.log(`KNOWN-OPEN  ${r.route}  status=${r.status} - ${KNOWN_OPEN[r.route].reason}; read by ${KNOWN_OPEN[r.route].reader}`);
  }
  const required = results.length - open.length;
  const failedRequired = results.filter((r) => !KNOWN_OPEN[r.route] && !(r.status === 200 && !r.error)).length;
  console.log(`\nrequired: ${required} of ${results.length} routes must answer 200; known_open: ${open.length} (${open.map((r) => r.route).join(', ') || 'none'})`);
  console.log(`${results.length - bad}/${results.length} routes answered 200, ${bad} failed (${failedRequired} of them required)`);
  process.exit(failedRequired === 0 ? 0 : 1);
}

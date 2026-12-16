// node tests/worker_files_negative.test.mjs
//
// The negative states of /v1/files, measured on the shipped payload with no network and no KV.
//
// Owner 2026-12-16 (parent 21:24 Cairo): the listing must answer "I do not know" when its index is absent or short,
// instead of a success with a truncated list. The absence and the flagged truncation were already handled. Measured
// on the payload as shipped, with the index stubbed: an `audit:tree` that is present, NOT flagged truncated and EMPTY
// answered `ok:true complete:true nested_count 0 nested_measured true` with every served directory at 0, and one
// carrying a single file answered `ok:true` with `lineups:0`. A reader counting from that gets a number for a listing
// that never happened - the same defect as a build clock in a field named for a read.
//
// Each case imports a fresh copy of the module (`?s=N`), because the audit is cached in module state and a success
// would otherwise answer the next case.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

/* The payload is a multipart form of the worker's modules. Each part carries `Content-Disposition: form-data;
   name="x.js"; filename="x.js"` and a Content-Type line, and the last part's chunk ends with the closing boundary
   (`--<hex>--`), which is not part of the module. */
function parts(text) {
  const out = [];
  for (const chunk of text.split(/^--[0-9a-f]{20,}\r?\n/m)) {
    if (!chunk.trim()) continue;
    const i = chunk.indexOf('\n\n');
    if (i < 0) continue;
    const m = chunk.slice(0, i).match(/name="([^"]+)"/);
    if (!m || !m[1].endsWith('.js')) continue;
    out.push([m[1], chunk.slice(i + 2).replace(/\n--[0-9a-f]{20,}--[\s\S]*$/, '')]);
  }
  return out;
}

const ps = parts(payload);
assert.ok(ps.length > 1, 'the payload is a multipart bundle of the worker modules');
assert.ok(ps.some(([n]) => n === 'worker.js'), 'the bundle carries the entry module');

const dir = mkdtempSync(join(tmpdir(), 'worker-files-neg-'));
for (const [n, b] of ps) writeFileSync(join(dir, n), b);

const workerSrc = ps.find(([n]) => n === 'worker.js')[1];
const lvMatch = workerSrc.match(/const __LV_FILES = new Set\(\[([\s\S]*?)\]\)/);
const LV_FILES = lvMatch ? JSON.parse('[' + lvMatch[1] + ']') : [];
assert.ok(LV_FILES.length > 0, 'the served register is readable from the payload');

globalThis.caches = { default: { match: async () => undefined, put: async () => {}, delete: async () => {} } };

function env(kv) {
  return {
    LIVE: {
      get: async (k) => (k in kv ? kv[k] : null),
      put: async (k, v) => { kv[k] = v; },
      delete: async (k) => { delete kv[k]; },
      list: async () => ({ keys: Object.keys(kv).map((name) => ({ name })) }),
    },
    HUB: { idFromName: () => 'hub', get: () => ({ fetch: async () => new Response('') }) },
    PUBLISH_KEY: 'pk',
  };
}

// the manifest lists the repo's root files; the tree call is the one that answers 403 when the budget is gone
function ghStub({ manifest = LV_FILES } = {}) {
  return async (url) => {
    const u = String(url);
    if (u.includes('manifest.json')) {
      return new Response(JSON.stringify(manifest), { status: 200, headers: { 'content-type': 'application/json' } });
    }
    return new Response('{"message":"API rate limit exceeded"}', {
      status: 403,
      headers: { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '9999999999' },
    });
  };
}

async function call(n, kv, fetchStub) {
  globalThis.fetch = fetchStub;
  const mod = await import(pathToFileURL(join(dir, 'worker.js')).href + '?s=' + n);
  const ctx = { waitUntil() {}, passThroughOnException() {} };
  const res = await mod.default.fetch(new Request('https://w.example/v1/files'), env(kv), ctx);
  const body = await res.json();
  return { status: res.status, body };
}

const blob = (path) => ({ type: 'blob', path, size: 10 });
const tree = (paths) => ({ ts: Date.now(), truncated: false, tree: paths.map(blob) });

// a good index: the registered index file plus one file in each served directory
const GOOD = ['match_details/index.json', 'match_details/a.json', 'lineups/b.json', 'player_stats/c.json',
  'match_events/d.json', 'momentum/e.json'];
const counts = { match_details: 2, lineups: 1, player_stats: 1, match_events: 1, momentum: 1 };
let n = 0;

// 1. no index at all, and GitHub refuses the tree call
{
  const { status, body } = await call(++n, {}, ghStub());
  assert.equal(body.ok, false, 'a missing index must not answer ok');
  assert.equal(body.complete, false);
  assert.equal(status, 503, 'an index nobody could read is not a 200');
  assert.equal(body.error, 'github_rate_limited_403', 'the reason names the rate limit, not a missing file');
}

// 2. an index that says it is truncated
{
  const { status, body } = await call(++n, { 'audit:tree': JSON.stringify({ ts: Date.now(), truncated: true, tree: [] }) }, ghStub());
  assert.equal(body.ok, false, 'a truncated index is not a complete listing');
  assert.equal(status, 503);
  assert.equal(body.error, 'tree_truncated');
}

// 3. an index that is present, not flagged, and empty
{
  const { status, body } = await call(++n, { 'audit:tree': JSON.stringify(tree([])) }, ghStub());
  assert.equal(body.ok, false, 'an empty index must not answer ok');
  assert.equal(body.complete, false);
  assert.equal(status, 503);
  assert.equal(body.error, 'index_empty');
  assert.equal(body.index_short, true, 'the response says the index was short');
  assert.equal(body.nested_measured, false, 'a short index is not a measurement');
  assert.equal(body.nested_count, undefined, 'the count is withheld, not printed as a zero');
  assert.ok((body.dirs || []).every((d) => d.json_files === null), 'no directory count is published from a short index');
}

// 4. an index that is short: it does not carry the registered match_details/index.json
{
  const { status, body } = await call(++n, { 'audit:tree': JSON.stringify(tree(['match_details/a.json'])) }, ghStub());
  assert.equal(body.ok, false, 'an index without the registered index file is not a listing of this repo');
  assert.equal(status, 503);
  assert.equal(body.error, 'index_no_match_details_index');
  assert.equal(body.nested_count, undefined);
}

// 5. an index that lost a directory the last good one had
{
  const lost = ['match_details/index.json', 'player_stats/c.json'];
  const kv = { 'audit:tree': JSON.stringify(tree(lost)), 'audit:tree:counts': JSON.stringify(counts) };
  const { status, body } = await call(++n, kv, ghStub());
  assert.equal(body.ok, false, 'a served directory that emptied is a shortage, not a zero');
  assert.equal(status, 503);
  assert.match(String(body.error), /^index_shrank_/, 'the reason names the shortage');
  assert.ok(/lineups/.test(String(body.error)), 'and names which directory');
}

// 6. a good index still answers ok, with the real counts - the fix must not turn a healthy listing red
{
  const { status, body } = await call(++n, { 'audit:tree': JSON.stringify(tree(GOOD)) }, ghStub());
  assert.equal(body.ok, true, 'a good index is still a complete listing');
  assert.equal(status, 200);
  assert.equal(body.nested_count, GOOD.length, 'every nested file is counted, index.json included');
  assert.equal(body.nested_measured, true);
  assert.equal(body.index_short, false);
  const dirs = Object.fromEntries((body.dirs || []).map((d) => [d.dir, d.json_files]));
  assert.equal(dirs.match_details, 2, 'the directory counts are the index’s own');
  assert.equal(dirs.lineups, 1);
}

rmSync(dir, { recursive: true, force: true });
console.log('worker files negative: %d cases pass', n);

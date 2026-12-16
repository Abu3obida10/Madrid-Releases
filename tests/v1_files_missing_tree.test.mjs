// node tests/v1_files_missing_tree.test.mjs
//
// Owner 2026-12-13 (parent 15:57Z, still open at 20:43Z): "/v1/files now takes the tree from KV with api_calls 0 -
// that is confirmed. What is not confirmed: if the tree goes missing, does the response come back ok:false with a
// reason, or does it still come back ok:true with a shortened list?" A listing that answers ok:true while it could
// not count is the same defect as a counter that lies: the caller cannot tell "there are no nested files" from
// "we could not look".
//
// This runs the shipped payload - the six modules out of worker/madrid-live.deployed, as they are - against a
// stubbed KV and a stubbed GitHub, so the answer is the code's behaviour and not a copy of its logic. Three states:
//
//   A  no tree in KV, and the GitHub tree read fails (403, the state measured at 13:40Z)
//   B  no tree in KV, and the GitHub tree read succeeds
//   C  a fresh tree in KV
//
// The assertions are the three things the parent asked about: the verdict, the reason, and whether the unmeasured
// count is sent at all - plus the status, after the parent's 20:48Z decision that a failure must not answer 200.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const PAYLOAD = new URL('../worker/madrid-live.deployed', import.meta.url);

// Owner 2026-12-16 18:41: this read the framing as CRLF only, and the committed payload is framed with LF (that is
// what the repo's own join_parts writes and what the API took at 15:40:40Z), so indexOf('\r\n') was -1, every
// chunk was skipped, and the test reported "the payload has no worker.js part: this test is blind". Both framings
// are read now, and a payload it cannot split still fails loudly.
function parts(buf) {
  const text = buf.toString('utf8');
  const firstBreak = text.indexOf('\n');
  const boundary = text.slice(0, firstBreak < 0 ? text.length : firstBreak).trim();
  const out = new Map();
  for (const chunk of text.split(boundary)) {
    const sep = chunk.search(/\r?\n\r?\n/);
    if (sep < 0) continue;
    const head = chunk.slice(0, sep);
    const m = /name="([^"]+)"/.exec(head);
    if (!m) continue;
    const after = chunk.slice(sep).replace(/^\r?\n\r?\n/, '');
    let body = after;
    if (body.endsWith('\r\n')) body = body.slice(0, -2);
    else if (body.endsWith('\n')) body = body.slice(0, -1);
    out.set(m[1], body);
  }
  return out;
}

// The payload is the multipart body the API returns: one part per module. Written out as .mjs so Node can import
// them, with the module specifiers renamed to match - nothing else is touched.
const dir = mkdtempSync(join(tmpdir(), 'madrid-live-payload-'));
const mods = parts(readFileSync(PAYLOAD));
assert.ok(mods.has('worker.js'), 'the payload has no worker.js part: this test is blind');
for (const [name, body] of mods) {
  const rewritten = name === 'worker.js'
    // Owner 2026-12-16 18:41: the specifier rewrite only matched [a-z0-9], so `from './goals_merge.js'` kept its
    // .js name while the file was written as .mjs and Node answered ERR_MODULE_NOT_FOUND. Every module name this
    // payload uses has to be covered, underscores included.
    ? body.replace(/(from '\.\/[\w.-]+)\.js'/g, "$1.mjs'")
    : body;
  writeFileSync(join(dir, name.replace(/\.js$/, '.mjs')), rewritten);
}

const WORKER = pathToFileURL(join(dir, 'worker.mjs')).href;

// The manifest the worker audits itself against: the served-file set out of the payload, so the stub stands in for a
// repo that publishes exactly what the worker serves. Anything less and the audit answers repo_missing for a reason
// that has nothing to do with the tree.
const SERVED = [...new Set([...mods.get('worker.js').matchAll(/const __LV_(?:REPO_)?FILES = new Set\(\[([^\]]*)\]\)/g)]
  .flatMap((m) => [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1])))];
assert.ok(SERVED.length > 40, 'the served-file set was not found in the payload: this test is blind');

async function freshWorker() {
  // a query string gives a new module instance, so the worker's module-level caches (the audit, the file list, the
  // API counter) start empty in every scenario - otherwise scenario B would be reading scenario A's failure.
  return (await import(WORKER + '?n=' + Math.random())).default;
}

const TREE_OK = {
  truncated: false,
  tree: [
    { path: 'match_details', type: 'tree' },
    { path: 'lineups', type: 'tree' },
    { path: 'player_stats', type: 'tree' },
    { path: 'match_details/1.json', type: 'blob', size: 10 },
    { path: 'match_details/2.json', type: 'blob', size: 20 },
    { path: 'lineups/a.json', type: 'blob', size: 30 },
  ],
};

function stubGitHub(treeFails) {
  const seen = [];
  globalThis.fetch = async (url) => {
    const u = typeof url === 'string' ? url : url.url;
    seen.push(u);
    if (u.includes('api.github.com') && u.includes('git/trees')) {
      if (treeFails) {
        return new Response(JSON.stringify({ message: 'API rate limit exceeded for 1.2.3.4.' }), {
          status: 403, headers: { 'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '1765650000' },
        });
      }
      return new Response(JSON.stringify(TREE_OK), { status: 200, headers: { 'content-type': 'application/json' } });
    }
    if (u.includes('api.github.com') && u.includes('/commits/')) {
      return new Response(JSON.stringify({ sha: 'a'.repeat(40) }), { status: 200, headers: { 'content-type': 'application/json' } });
    }
    if (u.includes('raw.githubusercontent.com') && u.includes('manifest.json')) {
      return new Response(JSON.stringify(SERVED), { status: 200, headers: { 'content-type': 'application/json' } });
    }
    return new Response('{"ok":false}', { status: 404 });
  };
  return seen;
}

async function call(tree) {
  const kv = new Map();
  if (tree) kv.set('audit:tree', JSON.stringify(tree));
  const env = {
    LIVE: {
      async get(k) { return kv.has(k) ? kv.get(k) : null; },
      async put(k, v) { kv.set(k, v); },
      async delete(k) { kv.delete(k); },
    },
    PUBLISH_KEY: 'test-key',
    HUB: { idFromName: (n) => n, get: () => ({ fetch: async () => new Response('{}') }) },
  };
  const worker = await freshWorker();
  const res = await worker.fetch(new Request('https://madrid-live.example/v1/files'), env, {});
  return { status: res.status, body: await res.json(), kv };
}

// A. no tree in KV, GitHub tree read fails: the state measured at 13:40Z, where 403 became "742 files missing".
{
  stubGitHub(true);
  const { status, body, kv } = await call(null);
  assert.equal(status, 503, 'a failed audit is 503: the tree is an external dependency that is not there, and the caller should retry');
  assert.equal(body.ok, false, 'a listing that could not count must not say ok');
  assert.equal(body.complete, false);
  assert.equal(body.audit_ok, false);
  assert.equal(body.stale_audit, false, 'there was no earlier good audit to be stale');
  // Owner 2026-12-16 18:41: this pinned the wording `tree http 403`, and the worker now writes `tree_http_403...`.
  // The owner's rule: a test holds the meaning, not the sentence - so neither spelling is pinned. What has to be
  // true is that the reason names the status, carries the rate-limit signal, and is a real string.
  // The reason is the pair: `/v1/files` answers `error` (a short code) and `error_detail` (what the read said), and
  // the status and the quota live in the detail. Reading only `error` is what made this look like a bare code.
  const reason = [body.error, body.error_detail].filter(Boolean).map(String).join(' ');
  assert.ok(/\b403\b/.test(reason), 'the reason has to name the status that failed: ' + reason);
  assert.ok(/rate_limited|remaining=0/.test(reason),
    'the rate-limit headers are what tell 403 apart from a refusal: ' + reason);
  assert.ok(reason && !/^(undefined|null|\[object Object\])$/.test(reason),
    'a reason that is empty or undefined is a guard that cannot see: ' + reason);
  assert.equal('nested_count' in body, false, 'an unmeasured count must be absent, never 0: ' + body.nested_count);
  assert.equal(body.nested_measured, false);
  assert.deepEqual(body.nested_files, []);
  // Owner 2026-12-16 18:44: this listed three directories by hand, and the payload audits five now (match_events and
  // momentum were added), so the assertion failed on a list that had nothing to do with what it was checking. The
  // point is that every directory the payload audits comes back unmeasured - null, never 0 - so the list is the
  // payload's own __DIRS, read out of the shipped source.
  const payloadText = readFileSync(PAYLOAD, 'utf8');
  const dirsAt = payloadText.indexOf('__DIRS = [');
  assert.ok(dirsAt > 0, 'the payload lists the directories it audits');
  const dirsSrc = payloadText.slice(payloadText.indexOf('[', dirsAt), payloadText.indexOf(']', dirsAt) + 1);
  const expectedDirs = JSON.parse(dirsSrc);
  assert.ok(expectedDirs.length > 0, 'the directory list has to be readable for this test to mean anything');
  assert.deepEqual(body.dirs.map((d) => [d.dir, d.json_files]), expectedDirs.map((d) => [d, null]));
  assert.ok(body.count > 0, 'the flat list is the served root files and is still real');
  assert.equal(kv.has('audit:tree'), false, 'a failed read must not be stored as the tree');
}

// B. no tree in KV, GitHub tree read succeeds: the fallback is a real measurement, and it is stored for the next call.
{
  stubGitHub(false);
  const { body, kv } = await call(null);
  assert.equal(body.ok, true);
  assert.equal(body.nested_count, 3, 'two match_details files and one lineup');
  assert.equal(body.nested_measured, true);
  assert.equal(kv.has('audit:tree'), true, 'the tree read is stored so the next call does not pay for it again');
}

// C. a fresh tree in KV: no GitHub call at all, and the count comes from the stored tree with its age.
{
  stubGitHub(true);
  const { body } = await call({ ts: Date.now(), truncated: false, tree: TREE_OK.tree });
  assert.equal(body.ok, true);
  assert.equal(body.api_calls, 0, 'a fresh tree in KV costs no api.github.com calls - that is the whole point');
  assert.equal(body.nested_count, 3);
  assert.ok(typeof body.tree_age_s === 'number', 'a stored tree is a measurement, and it says how old it is');
}

rmSync(dir, { recursive: true, force: true });
console.log('ok: /v1/files with no tree in KV -> ok:false + reason, nested_count absent; with a tree -> a real count');

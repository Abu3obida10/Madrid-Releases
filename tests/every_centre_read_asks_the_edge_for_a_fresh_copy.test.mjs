// node tests/every_centre_read_asks_the_edge_for_a_fresh_copy.test.mjs
// 2026-12-15 (parent 19:08 Cairo). The worker served match_center.slim.json stamped 15:25:29Z at 242,977 bytes for
// over an hour while the repo held 243,551 bytes stamped 16:58:01Z. Nothing on /debug said so, and the one counter
// that looked like it would (mc_fetch_failures) belonged to mcBase(), which nothing calls - so it read 0 and the
// diagnosis said "no failures" about a path that never ran.
//
// Cause: __keyBridges() fetched the centre files with no cache directive at all, so the edge answered from its own
// copy. Every other fetch in the payload adds `?t=` or `cf:{cacheTtl:...}`; these three did not.
//
// Two rules are held here:
//   1. a fetch of a file that changes, from raw.githubusercontent, carries `cf:{cacheTtl:0}` or a cache-buster;
//   2. a centre read is attempted twice, every attempt is recorded with its outcome, and two failures leave a
//      reason behind instead of silence.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function fn(name) {
  const start = payload.indexOf('async function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

function fetchCalls(text) {
  const out = [];
  const re = /\bfetch\(/g;
  let m;
  while ((m = re.exec(text))) {
    let i = m.index + 'fetch('.length, depth = 1;
    while (i < text.length && depth > 0) {
      const ch = text[i];
      if (ch === '(') depth++;
      else if (ch === ')') depth--;
      i++;
    }
    out.push({ at: m.index, call: text.slice(m.index, i) });
  }
  return out;
}

// 1. the rule across the whole payload: a repo file that changes is never read through the edge's copy
const offenders = [];
for (const { at, call } of fetchCalls(payload)) {
  if (!call.includes('raw.githubusercontent.com')) continue;
  if (call.includes('cacheTtl')) continue;
  if (call.includes('?t=') || call.includes('?cb=') || call.includes('Math.floor(now')) continue;
  const name = (call.match(/main\/([A-Za-z0-9_.\-]+)/) || [])[1] || '?';
  offenders.push(name + ' (offset ' + at + ')');
}
assert.deepEqual(offenders, [],
  'every raw.githubusercontent fetch carries cf:{cacheTtl:0} or a cache-buster; these do not: ' + offenders.join(', '));

// 2. the centre read: two attempts, both recorded, and a reason left behind when it gives up
const decls = 'let MCATTEMPTS=[], MCLASTERR=null;';
const src = decls + '\n' + fn('__centreFetch') +
  '\nreturn { go: __centreFetch, attempts: () => MCATTEMPTS, err: () => MCLASTERR };';

const make = (behaviour) => {
  const seen = [];
  const f = async (url, init) => {
    seen.push({ url, init });
    return behaviour(seen.length);
  };
  const api = new Function('fetch', 'AbortSignal', 'setTimeout', src)(f, { timeout: (ms) => ({ ms }) }, (cb) => cb());
  return { api, seen };
};

// a good read: one attempt, one record, and the edge is asked for a fresh copy
{
  const { api, seen } = make(() => ({ ok: true, status: 200 }));
  const r = await api.go('https://raw.githubusercontent.com/x/main/match_center.slim.json', 30000, Date.now());
  assert.ok(r && r.ok, 'a 200 is returned');
  assert.equal(seen.length, 1, 'a successful read is not retried');
  assert.deepEqual(seen[0].init.cf, { cacheTtl: 0 }, 'the read asks the edge not to answer from its cache');
  assert.equal(seen[0].init.signal.ms, 30000, 'and it allows 30 seconds, not 4');
  assert.equal(api.attempts().length, 1, 'the attempt is recorded');
  assert.equal(api.attempts()[0].ok, true, 'with its outcome');
}

// a refused read: tried twice, both recorded, reason kept
{
  const { api, seen } = make(() => ({ ok: false, status: 429 }));
  const r = await api.go('https://raw.githubusercontent.com/x/main/match_center.json', 30000, Date.now());
  assert.equal(r, null, 'two failures return nothing rather than a stale body dressed as fresh');
  assert.equal(seen.length, 2, 'and it is tried twice');
  assert.equal(api.attempts().length, 2, 'both attempts are recorded');
  assert.ok(api.attempts().every(a => a.ok === false && a.status === 429), 'with the status that refused them');
  assert.match(String(api.err()), /failed twice: http 429/, 'and the reason survives for /debug');
}

// a throw is recorded too, not swallowed
{
  const { api } = make(() => { throw new Error('The operation was aborted due to timeout'); });
  const r = await api.go('https://raw.githubusercontent.com/x/main/match_stats.json', 30000, Date.now());
  assert.equal(r, null);
  assert.equal(api.attempts().length, 2, 'a thrown attempt is an attempt');
  assert.match(String(api.err()), /timeout/, 'and its message is the one that survives');
}

console.log('every_centre_read_asks_the_edge_for_a_fresh_copy: all assertions passed');

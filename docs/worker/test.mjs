// Node harness for the two worker patches: fake KV, real Request/Response. Run: node docs/worker/test.mjs
import { handlePair, handlePairPage } from './pairing-route.js';
import { handleReport } from './error-ingest.js';

class KV {
  constructor() { this.m = new Map(); }
  async get(k) { return this.m.has(k) ? this.m.get(k) : null; }
  async put(k, v) { this.m.set(k, v); }
  async delete(k) { this.m.delete(k); }
}

const env = { PAIR_KV: new KV(), REPORT_KV: new KV(), ARDA_KEY: 'secret-key', REPORT_REQUIRE_KEY: '0' };
const U = (p) => new URL('https://w.example' + p);
let pass = 0, fail = 0;
function chk(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : JSON.stringify(extra)); }
}

// ---------- pairing (madrid-live) ----------
let r = await handlePair(new Request('https://w.example/v1/pair/code', { method: 'POST' }), env, U('/v1/pair/code'));
let j = await r.json();
chk('code created', r.status === 200 && /^[A-HJ-NP-Z2-9]{6}$/.test(j.code), j);
const code = j.code;
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
chk('pending 202', r.status === 202, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code, payload: { url: 'x' } }) }), env, U('/v1/pair'));
chk('phone submit', r.status === 200, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code, payload: { url: 'y' } }) }), env, U('/v1/pair'));
chk('second submit 409 used', r.status === 409, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
j = await r.json();
chk('tv receives payload once', r.status === 200 && j.payload.url === 'x', j);
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
chk('code burned -> 410', r.status === 410, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code=ABC'), env, U('/v1/pair?code=ABC'));
chk('bad code 400', r.status === 400, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code: 'ZZZZZZ', payload: 1 }) }), env, U('/v1/pair'));
chk('unknown code 410', r.status === 410, r.status);
r = await handlePairPage(new Request('https://w.example/pair?code=' + code), env, U('/pair?code=' + code));
let html = await r.text();
chk('page renders code', r.headers.get('content-type').includes('text/html') && html.includes(code), r.status);
r = await handlePairPage(new Request('https://w.example/pair'), env, U('/pair'));
chk('page without code', (await r.text()).includes('id="code"'), r.status);

// ---------- report ingest (madrid-control) ----------
const post = (body, key) => new Request('https://w.example/report', {
  method: 'POST',
  headers: Object.assign({ 'cf-connecting-ip': '203.0.113.7', 'user-agent': 'okhttp/4' }, key ? { 'x-arda-key': key } : {}),
  body: typeof body === 'string' ? body : JSON.stringify(body),
});

r = await handleReport(new Request('https://w.example/report'), env);
chk('GET /report is 404 like today', r.status === 404 && (await r.json()).ok === false, r.status);

r = await handleReport(post('not json'), env);
j = await r.json();
chk('garbage body: 400, nothing stored', r.status === 400 && j.ok === false && j.stored === false && !j.id, j);
chk('garbage body is not mistakable for a stored one', j.error === 'bad_json', j);

r = await handleReport(post({ v: '0.1.19', build: 'v0.1.19', screen: 'live', exc: 'NullPointerException',
  msg: 'boom', stack: 'x'.repeat(4000), model: 'Chromecast HD', sdk: 34, ts: '2026-12-07T01:00:00Z',
  dev: 'installABC123', extra1: 1, extra2: 2 }), env);
j = await r.json();
chk('oversize body 413', r.status === 413, r.status);

r = await handleReport(post({ v: '0.1.19', build: 'v0.1.19', screen: 'live', exc: 'NullPointerException',
  msg: 'boom', stack: 'x'.repeat(900), model: 'Chromecast HD', sdk: 34, ts: '2026-12-07T01:00:00Z',
  dev: 'installABC123', extra1: 1, extra2: 2 }), env);
j = await r.json();
chk('report stored', r.status === 200 && j.ok && j.stored === true && j.id && j.ignored === 2, j);
let row = JSON.parse(await env.REPORT_KV.get('report:row:' + j.id));
chk('row carries the fields', row.dev === 'installABC123' && row.exc === 'NullPointerException'
  && row.stack.length === 900 && row.sdk === '34' && row.raw.length > 0, row);

r = await handleReport(post({ msg: 'no device id' }), env);
j = await r.json();
row = JSON.parse(await env.REPORT_KV.get('report:row:' + j.id));
chk('no device id still gets a stable anon bucket', /^anon-[0-9a-f]{16}$/.test(row.dev), row.dev);

let capped = null;
for (let i = 0; i < 30; i++) {
  r = await handleReport(post({ dev: 'installABC123', msg: 'loop' }), env);
  j = await r.json();
  if (r.status === 429) { capped = i; break; }
}
chk('per-device cap at 20/day (one stored above + 19)', capped === 19, capped);
chk('a capped reply is a distinct shape', j.ok === false && j.stored === false && j.error === 'cap', j);

const locked = Object.assign({}, env, { REPORT_REQUIRE_KEY: '1' });
r = await handleReport(post({ dev: 'installXYZ99', msg: 'm' }), locked);
chk('require-key on: no key 401', r.status === 401, r.status);
r = await handleReport(post({ dev: 'installXYZ99', msg: 'm' }, 'wrong'), locked);
chk('require-key on: wrong key 401', r.status === 401, r.status);
r = await handleReport(post({ dev: 'installXYZ99', msg: 'm' }, 'secret-key'), locked);
j = await r.json();
row = JSON.parse(await env.REPORT_KV.get('report:row:' + j.id));
chk('require-key on: right key stored and marked keyed', r.status === 200 && row.keyed === true, row.keyed);

console.log(`pass ${pass} fail ${fail}`);
if (fail) process.exit(1);

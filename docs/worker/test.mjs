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

// the app's own rule, quoted from the diagnostics code: 200 + ok:true + no "ignored" key at all
const accepted = (status, body) => status === 200 && body.ok === true && !('ignored' in body);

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
  headers: Object.assign({ 'content-type': 'application/json', 'cf-connecting-ip': '203.0.113.7', 'user-agent': 'okhttp/4' }, key ? { 'x-arda-key': key } : {}),
  body: typeof body === 'string' ? body : JSON.stringify(body),
});
const boot = (device, extra) => Object.assign({ kind: 'boot', device, events: [{ app_version: '0.1.19', model: 'Chromecast HD', android: '12', density: '1.5', px: '1920x1080', t: '2026-12-07T01:00:00Z' }] }, extra || {});
const fault = (device) => ({ kind: 'fault', device, events: [{ app_version: '0.1.19', model: 'Chromecast HD', android: '12', density: '1.5', px: '1920x1080', t: '2026-12-07T01:00:00Z', what: 'live', error: 'NullPointerException', log: 'x'.repeat(1500) }] });

r = await handleReport(new Request('https://w.example/report'), env);
chk('GET /report is 404 like today', r.status === 404 && (await r.json()).ok === false, r.status);

r = await handleReport(post(boot('0123456789abcdef')), env);
j = await r.json();
chk('boot report is accepted by the app rule', accepted(r.status, j), j);
chk('stored reply is exactly {ok:true}', JSON.stringify(j) === '{"ok":true}', j);
let rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
chk('one row written', rows.length === 1, rows.length);
let row = JSON.parse(await env.REPORT_KV.get(rows[0]));
chk('row keeps kind, device, event', row.kind === 'boot' && row.device === '0123456789abcdef'
  && row.events.length === 1 && row.events[0].app_version === '0.1.19', row);

r = await handleReport(post(fault('FEDCBA9876543210')), env);
j = await r.json();
rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
row = JSON.parse(await env.REPORT_KV.get(rows[rows.length - 1]));
chk('fault report accepted', accepted(r.status, j), j);
chk('fault row keeps what/error/log clipped', row.kind === 'fault' && row.device === 'fedcba9876543210'
  && row.events[0].what === 'live' && row.events[0].error === 'NullPointerException' && row.events[0].log.length === 1500, row.events[0]);

r = await handleReport(post({ kind: 'boot', device: '0123456789abcdef' }), env);
j = await r.json();
chk('no events -> 400 bad_shape, not accepted', r.status === 400 && j.error === 'bad_shape' && !accepted(r.status, j), j);

r = await handleReport(post({ kind: 'other', device: '0123456789abcdef', events: [{}] }), env);
chk('unknown kind -> 400', r.status === 400 && (await r.json()).error === 'bad_shape', r.status);

r = await handleReport(post('not json'), env);
chk('not json -> 400', r.status === 400 && (await r.json()).error === 'bad_shape', r.status);

r = await handleReport(post({ kind: 'fault', device: '0123456789abcdef', events: [{ log: 'x'.repeat(5000) }] }), env);
chk('body over 4096 bytes -> 413', r.status === 413 && (await r.json()).error === 'too_large', r.status);

const before = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:')).length;
r = await handleReport(post({ kind: 'boot', device: '0123456789abcdef', events: ['nope', 7] }), env);
j = await r.json();
const after = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:')).length;
chk('nothing usable -> 200 with ignored, so the device keeps it', r.status === 200 && j.ok === true && j.ignored === 2 && !accepted(r.status, j), j);
chk('nothing usable writes no row but records the drop', before === after && [...env.REPORT_KV.m.keys()].some((k) => k.startsWith('report:drop:boot:')), after);

r = await handleReport(post(boot('not-a-hash')), env);
j = await r.json();
rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
row = JSON.parse(await env.REPORT_KV.get(rows[rows.length - 1]));
chk('a device without a 16-hex hash is still stored, bucketed anon', accepted(r.status, j) && row.device_shape === 'anon' && /^anon-/.test(row.device), row.device);

let capped = null;
for (let i = 0; i < 30; i++) {
  r = await handleReport(post(boot('0123456789abcdef')), env);
  j = await r.json();
  if (r.status === 429) { capped = i; break; }
}
chk('per-device cap at 20/day', capped === 19, capped);
chk('cap reply is 429 cap', j.error === 'cap' && !accepted(r.status, j), j);

const locked = Object.assign({}, env, { REPORT_REQUIRE_KEY: '1' });
r = await handleReport(post(boot('1111222233334444')), locked);
chk('require-key on: no key 401', r.status === 401, r.status);
r = await handleReport(post(boot('1111222233334444'), 'secret-key'), locked);
chk('require-key on: right key accepted', accepted(r.status, await r.json()), r.status);

console.log(`pass ${pass} fail ${fail}`);
if (fail) process.exit(1);

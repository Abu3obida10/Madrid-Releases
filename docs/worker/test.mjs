import { handlePair, handlePairPage } from './pairing-route.js';
import { handleErrorReport } from './error-ingest.js';

class KV {
  constructor(){ this.m = new Map(); }
  async get(k){ return this.m.has(k) ? this.m.get(k) : null; }
  async put(k,v){ this.m.set(k,v); }
  async delete(k){ this.m.delete(k); }
}
const env = { PAIR_KV: new KV(), ARDA_KEY: 'secret-key' };
const U = (p) => new URL('https://w.example' + p);
let pass = 0, fail = 0;
function chk(name, cond, extra){ if (cond) { pass++; } else { fail++; console.log('FAIL', name, extra === undefined ? '' : JSON.stringify(extra)); } }

// pairing
let r = await handlePair(new Request('https://w.example/v1/pair/code', {method:'POST'}), env, U('/v1/pair/code'));
let j = await r.json();
chk('code created', r.status === 200 && /^[A-HJ-NP-Z2-9]{6}$/.test(j.code), j);
const code = j.code;
r = await handlePair(new Request('https://w.example/v1/pair?code='+code), env, U('/v1/pair?code='+code));
chk('pending 202', r.status === 202, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', {method:'POST', body: JSON.stringify({code, payload:{url:'x'}})}), env, U('/v1/pair'));
chk('phone submit', r.status === 200, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', {method:'POST', body: JSON.stringify({code, payload:{url:'y'}})}), env, U('/v1/pair'));
chk('second submit 409 used', r.status === 409, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code='+code), env, U('/v1/pair?code='+code));
j = await r.json();
chk('tv receives payload once', r.status === 200 && j.payload.url === 'x', j);
r = await handlePair(new Request('https://w.example/v1/pair?code='+code), env, U('/v1/pair?code='+code));
chk('code burned -> 410', r.status === 410, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code=ABC', {}), env, U('/v1/pair?code=ABC'));
chk('bad code 400', r.status === 400, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', {method:'POST', body: JSON.stringify({code:'ZZZZZZ', payload:1})}), env, U('/v1/pair'));
chk('unknown code 410', r.status === 410, r.status);
r = await handlePairPage(new Request('https://w.example/pair?code='+code), env, U('/pair?code='+code));
let html = await r.text();
chk('page renders code', r.headers.get('content-type').includes('text/html') && html.includes(code), r.status);
r = await handlePairPage(new Request('https://w.example/pair'), env, U('/pair'));
chk('page without code', (await r.text()).includes('id="code"'), r.status);

// error ingest
const post = (body, key='secret-key') => new Request('https://w.example/v1/err', {method:'POST', headers: key ? {'x-arda-key': key} : {}, body: JSON.stringify(body)});
r = await handleErrorReport(post({dev:'abcdefgh'}, ''), env);
chk('no key 401', r.status === 401, r.status);
r = await handleErrorReport(post({dev:'abcdefgh'}, 'wrong'), env);
chk('wrong key 401', r.status === 401, r.status);
r = await handleErrorReport(post({dev:'x'}), env);
chk('short dev 400', r.status === 400, r.status);
r = await handleErrorReport(post({dev:'deviceAAA', exc:'E', stack:'s'.repeat(5000)}), env);
chk('oversize body 413', r.status === 413, r.status);
r = await handleErrorReport(post({dev:'deviceAAA', v:'0.1.19', exc:'E', msg:'m', stack:'s'.repeat(900)}), env);
j = await r.json();
chk('first report ok', r.status === 200 && j.ok && j.id, j);
const row = JSON.parse(await env.PAIR_KV.get('err:row:'+j.id));
chk('row clipped', row.stack.length === 900 && row.exc === 'E' && row.dev === 'deviceAAA', row.stack.length);
let capped = null;
for (let i = 0; i < 25; i++) {
  r = await handleErrorReport(post({dev:'deviceAAA', exc:'E'}), env);
  if (r.status === 429) { capped = i; break; }
}
chk('device cap at 20/day (first ok + 19 more)', capped === 19, capped);
console.log(`pass ${pass} fail ${fail}`);

// Crash ingest for the madrid-live worker. NOT DEPLOYED - this is a reviewed patch.
//
// One route: POST /v1/err
//   header  X-Arda-Key: <the shared key baked into the app>
//   body    <= 4096 bytes of JSON: {v, build, screen, exc, msg, stack, model, sdk, ts, dev}
//   reply   {ok:true, id}  |  {ok:false, error:'unauthorized'|'bad_json'|'too_large'|'bad_device'|'cap'}
//
// No accounts, no per-user auth, no cookies: a shared key plus a per-device write cap, exactly as asked.
// Needs the KV binding PAIR_KV (the same namespace is fine) and the secret ARDA_KEY (see README.md).

const MAX_BODY_BYTES = 4096;
const PER_DEVICE_PER_DAY = 20;
const GLOBAL_PER_HOUR = 2000;
const ROW_TTL_SECONDS = 30 * 24 * 3600;

// field -> longest string we keep. Everything else in the body is dropped: this endpoint takes no free-form data.
const FIELDS = {
  v: 32, build: 64, screen: 64, exc: 120, msg: 500, stack: 1536, model: 64, sdk: 32, ts: 40,
};
const DEVICE_RE = /^[A-Za-z0-9_-]{8,64}$/;

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

// length-independent comparison: a shared key must not leak through timing
function sameKey(given, expected) {
  if (typeof given !== 'string' || typeof expected !== 'string' || !expected) return false;
  let diff = given.length ^ expected.length;
  const n = Math.max(given.length, expected.length);
  for (let i = 0; i < n; i++) diff |= (given.charCodeAt(i) || 0) ^ (expected.charCodeAt(i) || 0);
  return diff === 0;
}

function clip(v, max) {
  if (v === null || v === undefined) return null;
  const s = typeof v === 'string' ? v : String(v);
  return s.length > max ? s.slice(0, max) : s;
}

async function bump(env, key, limit, ttlSeconds) {
  // best effort, not atomic: two writes in the same instant can both read the old count, so the cap is a
  // ceiling in practice, not a promise. It is there to stop a loop, not to meter exactly.
  const now = parseInt((await env.PAIR_KV.get(key)) || '0', 10);
  if (now >= limit) return false;
  await env.PAIR_KV.put(key, String(now + 1), { expirationTtl: ttlSeconds });
  return true;
}

export async function handleErrorReport(request, env) {
  if (request.method !== 'POST') return json({ ok: false, error: 'method' }, 405);

  if (!sameKey(request.headers.get('x-arda-key'), env.ARDA_KEY)) {
    return json({ ok: false, error: 'unauthorized' }, 401);
  }

  const raw = await request.text();
  if (raw.length > MAX_BODY_BYTES) return json({ ok: false, error: 'too_large' }, 413);

  let body;
  try { body = JSON.parse(raw); } catch { return json({ ok: false, error: 'bad_json' }, 400); }
  if (!body || typeof body !== 'object') return json({ ok: false, error: 'bad_json' }, 400);

  const dev = typeof body.dev === 'string' ? body.dev : '';
  if (!DEVICE_RE.test(dev)) return json({ ok: false, error: 'bad_device' }, 400);

  const now = new Date();
  const day = now.toISOString().slice(0, 10);
  const hour = now.toISOString().slice(0, 13);

  const devKey = `err:dev:${dev}:${day}`;
  if (!(await bump(env, devKey, PER_DEVICE_PER_DAY, 24 * 3600))) {
    return json({ ok: false, error: 'cap' }, 429);
  }
  if (!(await bump(env, `err:global:${hour}`, GLOBAL_PER_HOUR, 2 * 3600))) {
    return json({ ok: false, error: 'cap' }, 429);
  }

  const row = { received: now.toISOString(), dev };
  for (const [name, max] of Object.entries(FIELDS)) row[name] = clip(body[name], max);

  const id = `${now.toISOString()}-${crypto.randomUUID().slice(0, 8)}`;
  await env.PAIR_KV.put(`err:row:${id}`, JSON.stringify(row), { expirationTtl: ROW_TTL_SECONDS });
  return json({ ok: true, id });
}

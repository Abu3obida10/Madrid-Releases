// Crash/report ingest for the madrid-control worker. NOT DEPLOYED - this is a reviewed patch.
//
// The app already posts to POST /report, one event per body, with only `Content-Type: application/json` and no
// key header, from a device-side queue capped at 20 bodies:
//
//   {"kind":"boot|fault","device":"<16 hex chars, a hash>",
//    "events":[{"app_version","model","android","density","px","t", and on a fault "what","error","log"}]}
//
// The app clears a report from its queue ONLY when the reply is 200 AND the JSON has ok:true AND no "ignored"
// key at all:  o.optBoolean("ok", false) && !o.has("ignored"). So:
//
//   stored                      200  {"ok":true}
//   nothing from the body stored 200  {"ok":true,"ignored":N}   <- the device keeps it queued, by design
//   body does not match the shape 400  {"ok":false,"error":"bad_shape"}
//   body over 4096 bytes         413  {"ok":false,"error":"too_large"}
//   over a cap                   429  {"ok":false,"error":"cap"}
//   wrong key (flag on only)     401  {"ok":false,"error":"unauthorized"}
//
// The stored reply is exactly {"ok":true} - no extra keys. Anything named "ignored" in a stored reply would send
// the body back to the queue, which is the bug that kept every report on the device until now.
//
// Needs the KV binding REPORT_KV. ARDA_KEY / REPORT_REQUIRE_KEY are off by default because the app sends no key.

const MAX_BODY_BYTES = 4096;
const PER_DEVICE_PER_DAY = 20;
const GLOBAL_PER_HOUR = 2000;
const ROW_TTL_SECONDS = 30 * 24 * 3600;
const KINDS = new Set(['boot', 'fault']);
const DEVICE_RE = /^[0-9a-fA-F]{16}$/;

// what one event carries, and the longest string kept for each
const EVENT_FIELDS = {
  app_version: 32, model: 64, android: 32, density: 16, px: 32, t: 40,
  what: 120, error: 500, log: 1536,
};

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

function clip(v, max) {
  if (v === null || v === undefined) return null;
  const s = typeof v === 'string' ? v : String(v);
  return s.length > max ? s.slice(0, max) : s;
}

function clipEvent(e) {
  const out = {};
  for (const [name, max] of Object.entries(EVENT_FIELDS)) {
    out[name] = e[name] === undefined ? null : clip(e[name], max);
  }
  return out;
}

// length-independent comparison: a shared key must not leak through timing
function sameKey(given, expected) {
  if (typeof given !== 'string' || typeof expected !== 'string' || !expected) return false;
  let diff = given.length ^ expected.length;
  const n = Math.max(given.length, expected.length);
  for (let i = 0; i < n; i++) diff |= (given.charCodeAt(i) || 0) ^ (expected.charCodeAt(i) || 0);
  return diff === 0;
}

async function anonId(request) {
  // a device that sends no usable hash still gets a stable bucket, so one client cannot spend the global budget
  const basis = (request.headers.get('cf-connecting-ip') || '0.0.0.0') + '|' + (request.headers.get('user-agent') || '');
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(basis));
  return 'anon-' + Array.from(new Uint8Array(digest).slice(0, 8), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function bump(env, key, limit, ttlSeconds) {
  // best effort, not atomic: two writes in the same instant can both read the old count, so the cap is a
  // ceiling in practice, not exact metering. It is there to stop a crash loop, not to bill anyone.
  const now = parseInt((await env.REPORT_KV.get(key)) || '0', 10);
  if (now >= limit) return false;
  await env.REPORT_KV.put(key, String(now + 1), { expirationTtl: ttlSeconds });
  return true;
}

export async function handleReport(request, env) {
  if (request.method !== 'POST') return json({ ok: false }, 404);

  const keyed = sameKey(request.headers.get('x-arda-key'), env.ARDA_KEY);
  // the app sends no key at all, so this stays off; turn it on only when every build in the field sends one
  if (env.REPORT_REQUIRE_KEY === '1' && !keyed) {
    return json({ ok: false, error: 'unauthorized' }, 401);
  }

  const raw = await request.text();
  if (raw.length > MAX_BODY_BYTES) return json({ ok: false, error: 'too_large' }, 413);

  let body;
  try { body = JSON.parse(raw); } catch { return json({ ok: false, error: 'bad_shape' }, 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    return json({ ok: false, error: 'bad_shape' }, 400);
  }
  if (!KINDS.has(body.kind) || !Array.isArray(body.events) || body.events.length === 0) {
    return json({ ok: false, error: 'bad_shape' }, 400);
  }

  const device = (typeof body.device === 'string' && DEVICE_RE.test(body.device))
    ? body.device.toLowerCase()
    : await anonId(request);

  const events = body.events.filter((e) => e && typeof e === 'object' && !Array.isArray(e)).map(clipEvent);
  const dropped = body.events.length - events.length;

  const now = new Date();
  const day = now.toISOString().slice(0, 10);
  const hour = now.toISOString().slice(0, 13);

  if (events.length === 0) {
    // nothing usable in the body: the device should keep it, so the reply carries "ignored" and we record the
    // drop as a counter - a silent void is exactly what this endpoint was before
    await bump(env, `report:drop:${body.kind}:${day}`, 1e9, 24 * 3600);
    return json({ ok: true, ignored: dropped });
  }

  if (!(await bump(env, `report:dev:${device}:${day}`, PER_DEVICE_PER_DAY, 24 * 3600))
      || !(await bump(env, `report:global:${hour}`, GLOBAL_PER_HOUR, 2 * 3600))) {
    return json({ ok: false, error: 'cap' }, 429);
  }

  const id = `${now.toISOString()}-${crypto.randomUUID().slice(0, 8)}`;
  const row = {
    received: now.toISOString(),
    kind: body.kind,
    device,
    device_shape: DEVICE_RE.test(body.device || '') ? 'hash' : 'anon',
    keyed,
    dropped,
    events,
    raw: clip(raw, MAX_BODY_BYTES),
  };
  await env.REPORT_KV.put(`report:row:${id}`, JSON.stringify(row), { expirationTtl: ROW_TTL_SECONDS });

  // exactly this body: the app clears its queue on ok:true with no "ignored" key
  return json({ ok: true });
}

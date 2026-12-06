// Crash/report ingest for the madrid-control worker. NOT DEPLOYED - this is a reviewed patch.
//
// Why this shape: madrid-control v1.2.0 already answers POST /report - but it parses nothing and stores nothing.
// Measured 2026-12-07 01:50 EET: POST /report with any body (a crash-shaped object, an empty object, even
// text/plain) returns `{"ok":true,"ignored":1}`, and GET /reports is 401 while every other path is 404. So the
// app's diagnostics code is posting into a void. This keeps the route and its reply shape the app already
// handles, and makes it actually store the report.
//
//   POST /report   body <= 4096 bytes of JSON
//
// Every reply says whether a row was written, and `ok:true` never appears without `stored:true`:
//   stored       200  {ok:true,  stored:true,  ignored:N, id}
//   bad body     400  {ok:false, stored:false, error:'bad_json'}
//   over a cap   429  {ok:false, stored:false, error:'cap'}
//   too large    413  {ok:false, stored:false, error:'too_large'}
//   wrong key    401  {ok:false, stored:false, error:'unauthorized'}   (only when REPORT_REQUIRE_KEY=1)
//
// The old route answered {ok:true, ignored:1} for everything, stored or not, which is why nobody noticed that
// reports were being discarded. A caller can now tell a stored report from a dropped one by `stored` alone.
//
// The caller's exact payload is unknown (the launcher source is not in any repo I can read, and APK v0.1.19 has
// no madrid-control string), so nothing is rejected for shape: a known set of field names is pulled out when
// present, the whole object is kept clipped, and `ignored` counts the top-level keys that were dropped.
//
// Needs the KV binding REPORT_KV, and optionally the secret ARDA_KEY (see README.md).

const MAX_BODY_BYTES = 4096;
const MAX_STORED_BYTES = 8192;
const PER_DEVICE_PER_DAY = 20;
const GLOBAL_PER_HOUR = 2000;
const ROW_TTL_SECONDS = 30 * 24 * 3600;
const DEVICE_RE = /^[A-Za-z0-9_-]{8,64}$/;

// what we keep when the caller uses one of these names -> longest string kept
const FIELDS = {
  v: ['v', 'version', 32],
  build: ['build', 'build_id', 'buildId', 'app_version', 64],
  screen: ['screen', 'route', 'screen_name', 64],
  exc: ['exc', 'exception', 'error', 'type', 120],
  msg: ['msg', 'message', 'detail', 500],
  stack: ['stack', 'stacktrace', 'trace', 1536],
  model: ['model', 'device_model', 'deviceModel', 64],
  sdk: ['sdk', 'sdk_int', 'os', 32],
  ts: ['ts', 'timestamp', 'time', 40],
};
const DEVICE_KEYS = ['dev', 'device', 'device_id', 'deviceId', 'install_id', 'installId'];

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

// length-independent comparison: a shared key must not leak through timing
function sameKey(given, expected) {
  if (typeof given !== 'string' || typeof expected !== 'string' || !expected) return false;
  let diff = given.length ^ expected.length;
  const n = Math.max(given.length, expected.length);
  for (let i = 0; i < n; i++) diff |= (given.charCodeAt(i) || 0) ^ (expected.charCodeAt(i) || 0);
  return diff === 0;
}

async function anonId(request) {
  // a caller with no device id still gets a stable bucket, so one noisy client cannot spend the global budget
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
  // the key is a filter for known builds, not a lock: turn it into a lock only when the caller is known to send it
  if (env.REPORT_REQUIRE_KEY === '1' && !keyed) {
    return json({ ok: false, stored: false, error: 'unauthorized' }, 401);
  }

  const raw = await request.text();
  if (raw.length > MAX_BODY_BYTES) return json({ ok: false, stored: false, error: 'too_large' }, 413);

  let body;
  try { body = JSON.parse(raw); } catch { return json({ ok: false, stored: false, error: 'bad_json' }, 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    return json({ ok: false, stored: false, error: 'bad_json' }, 400);
  }

  const devGiven = DEVICE_KEYS.map((k) => body[k]).find((v) => typeof v === 'string' && DEVICE_RE.test(v));
  const dev = devGiven || (await anonId(request));

  const now = new Date();
  const day = now.toISOString().slice(0, 10);
  const hour = now.toISOString().slice(0, 13);

  if (!(await bump(env, `report:dev:${dev}:${day}`, PER_DEVICE_PER_DAY, 24 * 3600))
      || !(await bump(env, `report:global:${hour}`, GLOBAL_PER_HOUR, 2 * 3600))) {
    return json({ ok: false, stored: false, error: 'cap' }, 429);
  }

  const row = { received: now.toISOString(), dev, keyed, raw: clip(JSON.stringify(body), MAX_STORED_BYTES) };
  const used = new Set([...DEVICE_KEYS]);
  for (const [name, aliases] of Object.entries(FIELDS)) {
    const hit = aliases.find((k) => body[k] !== undefined);
    if (!hit) { row[name] = null; continue; }
    row[name] = clip(body[hit], aliases[2]);
    used.add(hit);
  }
  const ignored = Object.keys(body).filter((k) => !used.has(k)).length;

  const id = `${now.toISOString()}-${crypto.randomUUID().slice(0, 8)}`;
  await env.REPORT_KV.put(`report:row:${id}`, JSON.stringify(row), { expirationTtl: ROW_TTL_SECONDS });
  return json({ ok: true, stored: true, ignored, id });
}

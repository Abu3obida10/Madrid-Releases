// Pairing routes for the madrid-live worker. NOT DEPLOYED - this is a reviewed patch.
//
// The shipped launcher (v0.1.19) contains no pairing URL at all, and the worker answers every unknown path
// with the same 11-byte catch-all, so nothing serves a pairing page today. This file is the worker side of
// that feature; the app side (a screen that shows the code and polls) belongs to the launcher build lane.
//
// Routes:
//   POST /v1/pair/code        the TV asks for a code            -> {ok, code, expires_in}
//   GET  /pair?code=CODE      the phone page (HTML)
//   POST /v1/pair             the page submits {code, payload}  -> {ok}
//   GET  /v1/pair?code=CODE   the TV polls                      -> {ok, payload} once, then the code burns
//
// One KV binding is required: PAIR_KV (see README.md).
// No accounts and no auth: a code is a capability that lives 10 minutes, and the payload is capped at 4 KB.

const TTL_SECONDS = 600;
const MAX_PAYLOAD_BYTES = 4096;
// no O/0/I/1: a person reads this off a TV screen and types it on a phone
const ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
const CODE_LEN = 6;

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

function newCode() {
  const bytes = crypto.getRandomValues(new Uint8Array(CODE_LEN));
  return Array.from(bytes, (b) => ALPHABET[b % ALPHABET.length]).join('');
}

function validCode(c) {
  if (typeof c !== 'string' || c.length !== CODE_LEN) return false;
  for (const ch of c) if (!ALPHABET.includes(ch)) return false;
  return true;
}

const keyFor = (code) => `pair:code:${code}`;

export async function handlePair(request, env, url) {
  if (url.pathname === '/v1/pair/code') {
    if (request.method !== 'POST') return json({ ok: false, error: 'method' }, 405);
    const code = newCode();
    await env.PAIR_KV.put(keyFor(code), JSON.stringify({ state: 'pending', created: Date.now() }),
      { expirationTtl: TTL_SECONDS });
    return json({ ok: true, code, expires_in: TTL_SECONDS });
  }

  if (url.pathname !== '/v1/pair') return json({ ok: false, error: 'not_found' }, 404);

  if (request.method === 'POST') {
    const raw = await request.text();
    if (raw.length > MAX_PAYLOAD_BYTES + 512) return json({ ok: false, error: 'too_large' }, 413);
    let body;
    try { body = JSON.parse(raw); } catch { return json({ ok: false, error: 'bad_json' }, 400); }
    const code = String((body && body.code) || '').toUpperCase();
    if (!validCode(code)) return json({ ok: false, error: 'bad_code' }, 400);
    const payload = body && body.payload !== undefined ? body.payload : null;
    if (JSON.stringify(payload).length > MAX_PAYLOAD_BYTES) return json({ ok: false, error: 'too_large' }, 413);
    const held = await env.PAIR_KV.get(keyFor(code));
    if (!held) return json({ ok: false, error: 'expired' }, 410);
    if (JSON.parse(held).state !== 'pending') return json({ ok: false, error: 'used' }, 409);
    await env.PAIR_KV.put(keyFor(code), JSON.stringify({ state: 'filled', payload, filled: Date.now() }),
      { expirationTtl: TTL_SECONDS });
    return json({ ok: true });
  }

  if (request.method === 'GET') {
    const code = String(url.searchParams.get('code') || '').toUpperCase();
    if (!validCode(code)) return json({ ok: false, error: 'bad_code' }, 400);
    const held = await env.PAIR_KV.get(keyFor(code));
    if (!held) return json({ ok: false, error: 'expired' }, 410);
    const rec = JSON.parse(held);
    if (rec.state !== 'filled') return json({ ok: false, error: 'pending' }, 202);
    // best effort, not atomic: KV is eventually consistent, so a second poll within the same second can still
    // see the payload. If the payload must be delivered exactly once, back this with a Durable Object instead.
    await env.PAIR_KV.delete(keyFor(code));
    return json({ ok: true, payload: rec.payload });
  }

  return json({ ok: false, error: 'method' }, 405);
}

export function handlePairPage(request, env, url) {
  const asked = String(url.searchParams.get('code') || '').toUpperCase();
  const pre = validCode(asked) ? asked : '';
  const html = `<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ربط التلفاز</title>
<style>
 body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;padding:24px;background:#0f1115;color:#f2f3f5}
 h1{font-size:20px;margin:0 0 16px}
 p{color:#a8adb8;font-size:14px;line-height:1.6}
 label{display:block;margin:16px 0 6px;font-size:14px;color:#c9cdd6}
 input,textarea{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #2b303b;
   background:#171a21;color:#f2f3f5;font-size:16px;letter-spacing:2px}
 textarea{letter-spacing:normal;height:96px}
 button{margin-top:16px;width:100%;padding:14px;border:0;border-radius:10px;background:#3b82f6;color:#fff;
   font-size:16px;font-weight:600}
 #out{margin-top:16px;font-size:14px;min-height:20px}
 .ok{color:#4ade80}.bad{color:#f87171}
</style>
</head>
<body>
<h1>ربط التلفاز</h1>
<p>اكتب الكود الظاهر على شاشة التلفاز، ثم أرسل. الكود صالح عشر دقائق.</p>
<label for="code">الكود</label>
<input id="code" inputmode="latin" autocapitalize="characters" maxlength="6" value="${pre}" ${pre ? 'readonly' : ''}>
<label for="payload">بيانات الربط (اختياري)</label>
<textarea id="payload" placeholder="الصق البيانات هنا إن وُجدت"></textarea>
<button id="send">إرسال</button>
<div id="out"></div>
<script>
document.getElementById('send').addEventListener('click', async function () {
  var out = document.getElementById('out');
  var code = document.getElementById('code').value.trim().toUpperCase();
  var payload = document.getElementById('payload').value.trim();
  out.textContent = 'جارٍ الإرسال...';
  out.className = '';
  try {
    var r = await fetch('/v1/pair', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ code: code, payload: payload || null })
    });
    var j = await r.json();
    if (j.ok) { out.textContent = 'تم. ارجع إلى التلفاز.'; out.className = 'ok'; }
    else { out.textContent = 'لم ينجح: ' + (j.error || 'خطأ'); out.className = 'bad'; }
  } catch (e) {
    out.textContent = 'تعذر الاتصال.'; out.className = 'bad';
  }
});
</script>
</body>
</html>`;
  return new Response(html, {
    headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' },
  });
}

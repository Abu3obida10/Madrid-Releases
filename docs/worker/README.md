# Worker patches: pairing and crash ingest

Two self-contained worker modules, written to be applied by whoever holds the worker source. **Nothing here is
deployed.** The launcher app side of both features is a separate lane and is not in this folder.

Why this folder exists, measured 2026-12-07 01:48 EET against
`https://madrid-live.mostafahassan1582000.workers.dev`:

| path | answer |
| --- | --- |
| `/`, `/pair`, `/pair/`, `/health`, `/pair?code=TEST123` | `200` with the same 11-byte body `madrid-live` (catch-all) |
| `/v1/file/nope.json` | `404` `{"ok":false,"error":"unknown_file"}` |
| `/v1/err` (POST) | catch-all, so not a route |

So there is no pairing page and no crash ingest today. The shipped launcher (v0.1.19, `com.uobidah.madridlauncher`)
contains exactly one backend host - this worker - used for `/v1/file/{match_center,match_stats,news,team_crests}.json`
plus `/live_ticks.json` and `/player_names_ar.json`. No `pair` path, no error endpoint, no second host.

## Files

* `pairing-route.js` - `handlePair()` for `/v1/pair*`, `handlePairPage()` for `/pair`.
* `error-ingest.js` - `handleErrorReport()` for `POST /v1/err`.

## Wiring

Import both and route them **before** the catch-all that answers `madrid-live`:

```js
import { handlePair, handlePairPage } from './pairing-route.js';
import { handleErrorReport } from './error-ingest.js';

// inside the fetch handler, after `const url = new URL(request.url)`:
if (url.pathname === '/pair') return handlePairPage(request, env, url);
if (url.pathname === '/v1/pair' || url.pathname === '/v1/pair/code') return handlePair(request, env, url);
if (url.pathname === '/v1/err') return handleErrorReport(request, env);
```

## Bindings

```toml
# wrangler.toml
[[kv_namespaces]]
binding = "PAIR_KV"       # one namespace serves both patches: pair:code:* and err:*
id = "<from: wrangler kv namespace create PAIR_KV>"
```

The shared key is a secret, never a repo value:

```sh
wrangler secret put ARDA_KEY      # must equal the key baked into the app build
```

`ARDA_KEY` has to be the same string the launcher ships. That makes it public in the APK by design - it stops
background noise and dumb loops, not a determined attacker. Treat the endpoint as public and untrusted: it stores
nothing but clipped strings, and the per-device cap is what protects the worker.

## Pairing flow

1. The TV calls `POST /v1/pair/code` and gets `{ok, code, expires_in: 600}` - six characters from an alphabet
   without `O/0/I/1`, because a person reads it off a screen.
2. The TV shows `https://madrid-live.mostafahassan1582000.workers.dev/pair?code=CODE` (or a QR of it).
   **That is the URL shape: the code goes in the `code` query parameter.** Opening `/pair` with no parameter
   still works - the page asks for the code.
3. The phone page posts `{code, payload}` to `POST /v1/pair`. Payload is optional and capped at 4 KB.
4. The TV polls `GET /v1/pair?code=CODE`: `202 {error:'pending'}`, then `200 {ok, payload}` once, then the code
   is deleted. `410 {error:'expired'}` after ten minutes.

Caveat: KV is eventually consistent, so "returned once" is best effort - a second poll inside the same second can
still see the payload. If the payload must be delivered exactly once, move the record to a Durable Object; the
route shapes stay the same.

## Crash ingest

`POST /v1/err`, header `X-Arda-Key`, body at most 4096 bytes:

```json
{"v":"0.1.19","build":"v0.1.19","screen":"live","exc":"NullPointerException","msg":"...",
 "stack":"...","model":"Chromecast HD","sdk":34,"ts":"2026-12-07T01:48:00Z","dev":"aB3dE9fG"}
```

`dev` is a random per-install id (8-64 chars of `A-Za-z0-9_-`), not a hardware id. Every field is clipped to a
fixed length and anything else in the body is dropped.

Caps: 20 reports per device per UTC day (`err:dev:<dev>:<yyyy-mm-dd>`, TTL 24h) and 2000 per hour across all
devices (`err:global:<yyyy-mm-hh>`, TTL 2h). Over a cap: `429 {"ok":false,"error":"cap"}`. Rows are stored at
`err:row:<iso>-<random>` with a 30-day TTL and can be read back with `wrangler kv key list --prefix err:row:`.

The counters are read-modify-write on KV, so they are a ceiling in practice, not exact metering. That is the right
trade for a crash reporter; it stops a crash loop and cannot be used to bill anyone.

## Not in this patch

* The app side of either feature: a pairing screen, and the reporter that posts to `/v1/err`. Both need a new APK.
* Deployment, the KV namespace creation, and the `ARDA_KEY` value.

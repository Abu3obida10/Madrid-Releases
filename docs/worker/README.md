# Worker patches: pairing and report ingest

Two self-contained modules, written to be applied by whoever holds the worker source. **Nothing here is
deployed.** The launcher app side of both features is a different lane and is not in this folder.

The two routes live on **two different workers**, because that is what the app already talks to.

## What the two workers answer today

Measured 2026-12-07 01:48-01:50 EET with plain `curl`.

`madrid-live.mostafahassan1582000.workers.dev` - the data worker:

| path | answer |
| --- | --- |
| `/`, `/pair`, `/pair/`, `/health`, `/pair?code=TEST123` | `200` with the same 11-byte body `madrid-live` (catch-all) |
| `/v1/file/nope.json` | `404` `{"ok":false,"error":"unknown_file"}` |

So there is no pairing page: `/pair` is the catch-all, not a route.

`madrid-control.mostafahassan1582000.workers.dev` - the control worker, `v1.2.0`:

| path | answer |
| --- | --- |
| `GET /` and `GET /health` | `200` `{"ok":true,"service":"madrid-control","version":"1.2.0","config_version":1,"storage":true,...}` |
| `GET /config` | `200` real config: `screens`, `flags`, `refresh_seconds`, `data_base`, `data_files` |
| `POST /report` | `200` `{"ok":true,"ignored":1}` - **for any body**: a crash-shaped object, `{}`, even `text/plain` |
| `GET /reports` | `401` `{"ok":false}` - a read route exists behind some auth |
| everything else tried (`/devices`, `/stats`, `/status`, `/debug`, `/v1/err`, `/ingest`, `/v1/report`) | `404` `{"ok":false}` |

So a report endpoint exists and stores nothing: the app's diagnostics are posting into a void, and `/reports`
is where stored reports would be read from once there is something to read.

Worth knowing from `GET /config`: `data_base` is
`https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/`, and `data_files` maps `live`,
`state`, `cycle_stamp`, `alerts`, `favorites` to files in this repo. The control worker is pointed at the repo,
not at the data worker, for those five.

## Files

* `pairing-route.js` - `handlePair()` for `/v1/pair*` and `handlePairPage()` for `/pair`, on **madrid-live**.
* `error-ingest.js` - `handleReport()` for `POST /report`, on **madrid-control**.
* `test.mjs` - every route against a fake KV. `node docs/worker/test.mjs`.

## Wiring

`madrid-live`, before the catch-all that answers `madrid-live`:

```js
import { handlePair, handlePairPage } from './pairing-route.js';

// after `const url = new URL(request.url)`:
if (url.pathname === '/pair') return handlePairPage(request, env, url);
if (url.pathname === '/v1/pair' || url.pathname === '/v1/pair/code') return handlePair(request, env, url);
```

`madrid-control`, replacing the body of the existing `/report` branch (keep `GET /reports` where it is):

```js
import { handleReport } from './error-ingest.js';

if (url.pathname === '/report') return handleReport(request, env);
```

## Bindings

```toml
# madrid-live/wrangler.toml
[[kv_namespaces]]
binding = "PAIR_KV"
id = "<wrangler kv namespace create PAIR_KV>"

# madrid-control/wrangler.toml
[[kv_namespaces]]
binding = "REPORT_KV"
id = "<wrangler kv namespace create REPORT_KV>"

[vars]
REPORT_REQUIRE_KEY = "0"   # set to "1" only when every app build in the field sends the header
```

```sh
wrangler secret put ARDA_KEY   # optional; must equal the key baked into the app build
```

`REPORT_REQUIRE_KEY` defaults to off on purpose: I cannot see the app's diagnostics code, so I do not know
whether it sends a key. With it off, a report is stored either way and the row records `keyed: true|false`, so
you can count how many callers send the header before turning the lock on. With it on, a request without the
matching header gets `401`.

## Pairing flow

1. TV calls `POST /v1/pair/code` -> `{ok, code, expires_in: 600}`. Six characters, alphabet without `O/0/I/1`,
   because a person reads it off a screen.
2. TV shows `https://madrid-live.mostafahassan1582000.workers.dev/pair?code=CODE` or a QR of it.
   **That is the URL shape: the code goes in the `code` query parameter.** `/pair` with no parameter still
   works; the page asks for the code.
3. The phone page posts `{code, payload}` to `POST /v1/pair`. The payload is optional, capped at 4 KB.
4. The TV polls `GET /v1/pair?code=CODE`: `202 {error:'pending'}`, then `200 {ok, payload}` once, then the code
   is deleted. `410 {error:'expired'}` after ten minutes.

KV is eventually consistent, so "returned once" is best effort: a second poll inside the same second can still
see the payload. If the payload must be delivered exactly once, move that record to a Durable Object; the route
shapes stay the same.

## Report contract

`POST /report`, body at most 4096 bytes of JSON. **Every reply says whether a row was written**, and `ok:true`
never appears without `stored:true`:

| case | status | body |
| --- | --- | --- |
| stored | `200` | `{"ok":true,"stored":true,"ignored":N,"id":"..."}` |
| body is not a JSON object | `400` | `{"ok":false,"stored":false,"error":"bad_json"}` |
| over a cap | `429` | `{"ok":false,"stored":false,"error":"cap"}` |
| body over 4096 bytes | `413` | `{"ok":false,"stored":false,"error":"too_large"}` |
| wrong key (only when `REPORT_REQUIRE_KEY=1`) | `401` | `{"ok":false,"stored":false,"error":"unauthorized"}` |

The route it replaces answered `{"ok":true,"ignored":1}` for every body, stored or not - which is exactly why
nobody noticed reports were being thrown away. A caller can now tell the two apart from `stored` alone.

A build that treats a non-200 as failure will retry; the per-device cap is what stops such a loop from filling
storage. If a caller must never retry, have it treat `429` as final.

Payload example:

```json
{"v":"0.1.19","build":"v0.1.19","screen":"live","exc":"NullPointerException","msg":"...",
 "stack":"...","model":"Chromecast HD","sdk":34,"ts":"2026-12-07T01:48:00Z","dev":"aB3dE9fG"}
```

* Field names are matched through aliases (`msg`/`message`, `exc`/`error`/`exception`/`type`, `stack`/`trace`,
  `dev`/`device_id`/`install_id`, ...), each clipped to a fixed length. The whole object is also stored clipped,
  so a payload shape I have not seen is still readable later.
* `ignored` in the reply counts top-level keys that were dropped.
* `dev` is a random per-install id, 8-64 chars of `A-Za-z0-9_-`, never a hardware id. A caller with no device id
  gets a stable `anon-<16 hex>` bucket derived from IP + user agent, so one noisy client cannot spend the global
  budget.
* Caps: 20 per device per UTC day (`report:dev:<dev>:<yyyy-mm-dd>`, TTL 24h) and 2000 per hour across all
  devices (`report:global:<yyyy-mm-hh>`, TTL 2h). Over a cap: `429` with `error:"cap"`.
* Rows are `report:row:<iso>-<random>`, 30-day TTL, readable with
  `wrangler kv key list --prefix report:row:` then `wrangler kv key get <key>`.

The counters are read-modify-write on KV, so they are a ceiling in practice, not exact metering. That is the
right trade for a crash reporter: it stops a crash loop and cannot be used to bill anyone.

## Reading stored reports

Two ways, and the second one works today:

* `GET /reports` exists on the control worker and is **guarded**: measured 2026-12-07 01:50 EET it answers a
  uniform `401 {"ok":false}` to every method and every credential shape tried (`Authorization: Bearer`,
  `x-arda-key`, `x-api-key`, `?key=`, `?token=`, `OPTIONS`, `POST`), with no `WWW-Authenticate` header. So the
  credential is a secret held in the worker's source or its env, not something discoverable from outside. This
  patch does not touch that route or its guard. Whoever holds the source should document which header it reads
  and what the response shape is; until then it cannot be used to read errors.
* KV, which needs no route: `wrangler kv key list --prefix report:row:` then
  `wrangler kv key get report:row:<id>`. Each row is `{received, dev, keyed, raw, v, build, screen, exc, msg,
  stack, model, sdk, ts}`, where `raw` is the whole clipped object the app sent - so a payload shape I have
  never seen is still readable after the fact. `report:dev:*` and `report:global:*` are counters, not reports.

## Not in this patch

* The app side of either feature: a pairing screen, and a reporter that posts to `/report`. Both need a new APK.
* Deployment, the KV namespaces, and the `ARDA_KEY` value.
* Whatever auth already guards `GET /reports`. This patch does not touch it.

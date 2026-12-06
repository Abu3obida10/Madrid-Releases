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

## Report contract - the app's shape, quoted from its diagnostics code

The app posts one event per body to `POST /report`, with `Content-Type: application/json` and **no key header**,
from a device-side queue capped at 20 bodies:

```json
{"kind":"boot|fault","device":"<16 hex chars, a hash>",
 "events":[{"app_version":"0.1.19","model":"Chromecast HD","android":"12","density":"1.5",
            "px":"1920x1080","t":"2026-12-07T01:00:00Z",
            "what":"live","error":"NullPointerException","log":"...last 1500 chars..."}]}
```

A fault event adds `what`, `error` and `log`; a boot event carries the rest.

The app clears a report from its queue **only** when the reply is 200 **and** the JSON has `ok:true` **and** no
`ignored` key at all (`o.optBoolean("ok", false) && !o.has("ignored")`). The reply shapes follow that rule:

| case | status | body | app clears the queue? |
| --- | --- | --- | --- |
| stored | 200 | `{"ok":true}` - exactly this, no other keys | yes |
| nothing in the body was usable | 200 | `{"ok":true,"ignored":N}` | no, it stays queued |
| body does not match the shape | 400 | `{"ok":false,"error":"bad_shape"}` | no |
| body over 4096 bytes | 413 | `{"ok":false,"error":"too_large"}` | no |
| over a cap | 429 | `{"ok":false,"error":"cap"}` | no |
| wrong key (flag on only) | 401 | `{"ok":false,"error":"unauthorized"}` | no |

The deployed route answered `{"ok":true,"ignored":1}` for every body, so every report the app ever sent is still
sitting on the device and none of them was ever stored. That is the bug this closes: a stored report gets the one
body the app accepts, and nothing else.

`ignored` appears **only** when nothing from the body was stored, so the device keeps it. A partly usable body
(one bad event among good ones) is stored with the bad event counted in the row's `dropped` field and still
answered `{"ok":true}` - otherwise the device would resend the same body forever.

What is kept: each event's `app_version, model, android, density, px, t, what, error, log`, clipped to a fixed
length each, plus the whole body in `raw` so a shape nobody anticipated is still readable later. `device` is a
16-hex hash; a caller without one is bucketed as `anon-<16 hex>` from IP + user agent, so one client cannot spend
the global budget.

Caps: 20 per device per UTC day (`report:dev:<device>:<yyyy-mm-dd>`, TTL 24h) and 2000 per hour across all
devices (`report:global:<yyyy-mm-hh>`, TTL 2h). Over a cap: `429` with `error:"cap"`. The counters are
read-modify-write on KV, so they are a ceiling in practice, not exact metering.

`REPORT_REQUIRE_KEY` stays off: the app sends no key header, so requiring one would reject every real report.

## Reading stored reports

Two ways, and the second one works today:

* `GET /reports` exists on the control worker and is **guarded**: measured 2026-12-07 01:50 EET it answers a
  uniform `401 {"ok":false}` to every method and every credential shape tried (`Authorization: Bearer`,
  `x-arda-key`, `x-api-key`, `?key=`, `?token=`, plus `OPTIONS` and `POST`), with no `WWW-Authenticate` header.
  The guard runs before the method check, so the credential is a secret in the source or its env and is not
  discoverable from outside. This patch does not touch that route or its guard; whoever holds the source should
  say which header it reads and what the response shape is.
* KV, which needs no route: `wrangler kv key list --prefix report:row:` then
  `wrangler kv key get report:row:<id>`. A row is
  `{received, kind, device, device_shape, keyed, dropped, events[], raw}`. `report:drop:<kind>:<day>` counts
  bodies that arrived with nothing usable in them - the counter that makes a silent void impossible to miss.
  `report:dev:*` and `report:global:*` are cap counters, not reports.

## Not in this patch

* The app side of either feature: a pairing screen, and a reporter that posts to `/report`. Both need a new APK.
* Deployment, the KV namespaces, and the `ARDA_KEY` value.
* Whatever auth already guards `GET /reports`. This patch does not touch it.

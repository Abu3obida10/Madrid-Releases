# The madrid-live worker

`madrid-live.deployed` is the worker exactly as it runs today, taken from the Cloudflare API and
committed byte for byte. `madrid-live.meta.json` records when it was taken, the endpoint it came from,
its sha256 and the modules inside it.

## Why the file is not a tidy .js

The API does not return a single script. It returns multipart form-data with one part per module
(`rss.js`, then the rest), and that payload is what a deploy uploads. Re-formatting it into one .js file
would mean the repo file and the deployed payload could differ while both look right, which is the
failure this file exists to prevent. So it is stored as the payload, unmodified.

A module's hash in `madrid-live.meta.json` is taken over its part body with the closing multipart delimiter
removed. The boundary string is random in every response, so a hash that includes the delimiter moves on every
pull of unchanged code - which is how `worker.js`, the one module a deploy replaces, was recorded under a hash no
fresh pull could match.

## Three things that cost a night (2026-12-16)

1. **The deploy source is the repo file, never the body the API returns.** A `GET /workers/scripts/<name>`
   body is not a full module: on 2026-12-16 the pulled copy of `madrid-centre-dispatch` was missing every
   `const` at the top and the worker answered `error code: 1101` on every route that read one. The repo file
   is the source; the API pull is what you compare against afterwards.
2. **The upload metadata part must carry `main_module` and `compatibility_date`, plus every non-secret
   binding.** Omitting `compatibility_date` silently resets the field; omitting a binding detaches it - on
   `madrid-live` that dropped `HUB` (Durable Object) and `LIVE` (KV) and every DO-backed route answered
   `1101` while the KV-served files stayed 200, which reads like a partial outage and is not one.
3. **The CPU budget is 10 ms per invocation on Workers Free**, not the wall time `tick_ms` reports (that is
   mostly network wait). Anything added to the request path is measured in CPU: one `JSON.parse` of a
   served document on the serve path took the whole worker down - the tick died, and with it every route
   that reads the Durable Object, while the one file too large to parse still answered 200.

## Before a deploy, two commands

```sh
node tests/worker_harness.mjs --payload worker/madrid-live.deployed   # smoke: every route answers, nothing throws
python3 scripts/guard_no_new_parse_on_the_serve_path.py               # ratchet: no new JSON.parse in the serve layer
```

The harness is a **smoke test, not a gate**: it runs the real `Hub` against a storage shim and stubs the
network, so it catches a route that throws or answers a generic stub, and it cannot catch a CPU budget
breach (node has no 10 ms ceiling; measured on production-sized bodies the good payload burns 11-26 ms
of node CPU on two routes). Do not tune its thresholds until it separates a good payload from a bad one.

The ratchet **is** a gate. `JSON.parse` inside the served-file layer is charged to every read, and one
added site took the worker down on 2026-12-16. The sites that exist are recorded in the script with the
reason each is safe; a new one fails with its function and its line, and the fix is to parse where the
document is already being parsed, not to add the site to the list.

## Deploy rule

1. Start from this file, never from a local copy someone happens to have.
2. A change that has not been deployed is a patch in `worker/pending/`, against this payload, **additions
   only**: it may add names and change lines, and it may not remove a name the live worker has. The test
   `tests/test_live_worker_payload_is_the_live_one.py` fails if a pending patch removes one, and fails if
   the committed payload is a payload the meta already recorded as superseded. Every patch must also apply on top
   of the others, in filename order, because a deploy applies the stack and not one patch at a time; the same test
   fails when the stack does not apply, and fails when a module here is not the module the live worker returns (it
   skips that comparison only where no Cloudflare token exists to ask).
3. Deploy the payload with every pending patch applied, using the Cloudflare API token in the vault, then
   take a fresh copy from the API, commit it here, move the now-deployed patch out of `pending/`, and
   update `madrid-live.meta.json` (`sha256`, `bytes`, `modules`, `taken_at_utc`, and the superseded entry).

4. **Do not call a deploy failed before four minutes.** The edge keeps serving the previous build for
   **3-5 minutes** after a `PUT` answers 200, and `/debug`'s `build` tag is the only thing that proves which
   build is running. Measured twice on 2026-12-13: the 18:41:10Z upload was still answering
   `2026-12-13T19:28Z#waaz-is-served` at 18:43 and first answered the new tag at 18:46:13Z (5:03); the
   18:49:29Z upload was still answering the previous tag at 18:52 and first answered
   `2026-12-13T20:49Z#files-503-on-failed-audit` at 18:53:20Z (3:51). Reading the old tag as "the deploy did
   not happen" is how a successful deploy gets re-uploaded, and a second upload of an older body is how a fix
   disappears. Wait four minutes, then read the tag.

   Two mechanics that cost a failed upload each, learned the same day: the module parts need
   `Content-Disposition: form-data; name="worker.js"; filename="worker.js"` - without the `filename` the API
   answers `Uncaught Error: No such module: worker.js` - and the `metadata` part must come first with
   `main_module: worker.js`, the `HUB` and `LIVE` bindings, `keep_bindings: ["secret_text"]` and
   `compatibility_date: 2025-01-01`.

Only the publisher deploys this worker. Any other lane that needs a change sends a patch; it does not
deploy. A fix that disappears in the next deploy from an older local copy is worse than no fix, because
nobody goes looking for it again.

## Why rule 2 exists

Measured 2026-12-10 13:55Z, pulling the payload from the Cloudflare API and comparing it with the file
committed here: they were two different workers. The file was 192,508 bytes with sha256 `4025d42e`; the
live payload was 215,891 bytes with sha256 `1505a8c1`. Four modules were identical (`detail.js`,
`parse.js`, `rss.js`, `sources.js`); `livescore.js` and `worker.js` differed. At the top level the live
worker carried 11 names the file did not have - `liveRoutes` among them - and the file carried 6 the live
worker did not have, `staleFlag` among them. So the file had become a fork: lanes edited it on top of a
snapshot nobody re-took, and tests pinned the fork's unpublished code as if it were running.

Nothing in this repo deploys this worker: no workflow and no script calls `wrangler`, `workers/scripts` or
`api.cloudflare.com`. The only way it changes is a person holding the token and calling the API, which is
exactly why the file must be the live payload and not a draft of it.

The fork is kept byte-exact at `worker/attic/madrid-live.fork-2026-12-09.bin` so the work inside it is not
lost. It is not a deploy base and must never be one.

## Deploys

| when (UTC) | by | change | payload sha256 |
|---|---|---|---|
| 2026-12-07T23:49:57Z | publisher | cycle_stamp + match_live stamps (`cycle_stamp.json` joins `__REPO_FRESH`; `match_live` keeps its own `updated_at` and adds `served_utc`/`derived_at`; repo-fresh `x-published-at` no longer falls back to the request clock) | see meta |
| 2026-12-10T13:55:02Z | publisher | no deploy - the committed payload was replaced with the live one pulled from the API, and the file it replaced was found to be a fork (see "Why rule 2 exists") | `1505a8c1` |
| 2026-12-13T15:34:27Z | publisher | no-read-is-not-a-dead-feed: `source_read_utc`/`source_read_ok` on the served ticks, `score_365_state` on the live rows, and a lineups request in the hyphen spelling answers 301 to the underscore file on disk | `80e172b8f855` |
| 2026-12-11T16:02:29Z | publisher | temporary `/v1/probe` route (one GET, browser headers, locked by a secret, no cache, no write), called once, then removed at 16:03:11Z and its key secret deleted. Payload back to the committed bytes (six module hashes identical). Answer: x.com/Fotball_Today 200 / 163,176 bytes from the worker's egress | unchanged `fc7c7abf` |
| 2026-12-11T16:12:42Z | publisher | x wire: `GET /v1/x-read` (locked by PUBLISH_KEY, 404 without it), `x_wire.json` written only when a round read something, `x_wire_status.json` every round, tick on the five-minute scheduled handler. worker.js 194,444 -> 201,455 bytes | see meta |
| 2026-12-13T16:15:41Z | publisher | debug-says-what-the-centre-says: `/debug` gains `mc_served_generated_utc`, `mc_served_age_s`, `mc_served_at`, `mc_fetch_failures`, `mc_fetch_last_ok_at`, `mc_fetch_last_fail_at`, `mc_fetch_last_error`, so a centre route serving an old body is a number and not silence (measured: served 15:29:51Z for 35 min after the repo published 16:01:41Z). Only `worker.js` changed | `48dddc673a1af31e` |
| 2026-12-13T17:28:26Z | publisher | waaz-is-served: `waaz.json` was deleted from the repo at 01:49Z and had already left the served-file set, so `/waaz.json` answered 404 `unknown_file` and the app's waaz screen said the manifest never arrived. The file is restored (241,528 bytes, 1605 lectures) and the name is back in `__LV_FILES`, `__REPO_FRESH` and `__LV_REPO_FILES`. Verified `/waaz.json` 200 with the repo's own bytes. Only `worker.js` changed | `6fa03dd3d6eef2f6` |
| 2026-12-13T18:41:09Z | publisher | rotation-and-lane-blocked: the payload from origin/main (5383675 rotation + 813523116 lane_blocked/alerted_ids_seen), NOT 5383675 alone - main is ahead of it and deploying the older blob would have removed both fields. node --check passed, six module hashes match the pulled payload byte for byte | `3b1f6634100e3759` |

## What is waiting to be deployed, and where it lives

`worker/pending/` is where a written-but-not-deployed change goes. The directory is not in the tree because git
does not carry an empty directory, and `tests/test_live_worker_payload_is_the_live_one.py` requires that it holds
patches and nothing else - so the first pending patch creates it, and the rule lives here rather than in a README
inside it. The rule is rule 2 above: additions only, applies to the committed payload, applies on top of the other
patches in filename order, and the deployed patch leaves the directory when the fresh copy is committed.

Measured 2026-12-13 11:52Z: nothing is waiting. Forty-two patch files in that session's downloads name
`worker/madrid-live.deployed`; `git apply --check -p1` against the committed payload (284,727 bytes, sha256
`b9e8630b…`, build `2026-12-13T11:37Z#ml-base-after-__b+cards-merge`) rejects all forty-two - each was written
against an older payload and either shipped or was superseded. The Python-lane patches from the same session are
commits on `main`, not worker patches, and do not belong in `worker/pending/`.

`worker/madrid-live.meta.json` is generated, never typed: `python3 scripts/worker_meta_from_payload.py` derives
`sha256`, `bytes`, `modules` and `build` from the committed payload, and
`tests/test_the_worker_meta_matches_the_payload.py` fails if the committed meta is not what that module produces.
It cannot be deleted - `scripts/feed_gate/validate_feeds.py` measures the payload against it and
`scripts/verify_worker_build.py` reads its build tag - so the answer to a stale meta is to regenerate it, not to
remove it.
| 2026-12-13T18:49:29Z | publisher | files-503-on-failed-audit: `/v1/files` answered 200 with `ok:false` in the body when the audit could not read the repo tree, so a caller that reads only the status read a failure as success. 503 (not 500: the tree is an external dependency that is not there, and the caller should retry) whenever the audit failed, 200 only when it passed. The only in-repo caller, `check_served_matches_committed.py`, already catches every exception from this route and reports `could_not_read` - nothing compared, nothing claimed - so it needed no change. Only `worker.js` changed | `2df15bf67a8384ba` |
| 2026-12-13T20:19:27Z | publisher | score-is-current-for-325: `score_is_current` goes back to the 2026-12-11 definition (`score_source` set and not `365_goal_events`) because build 325 (v0.1.225, 86fbb4e) is the build on the owner's TV and reads `!scoreIsCurrent` - 366 of 366 finished rows served `false` after the 11:59Z read-age change, so every finished match read as unconfirmed on his screen. The digest's `stale` now measures `score_read_age_s > 180` directly instead of reading a field that means "source". Only `worker.js` changed | `0a5458301e3abdfc` |
| 2026-12-13T20:41:23Z | publisher | score-home-follows-the-tick: the live overlay wrote the tick's score into `score` and left `score_home`/`score_away` stale, so the served centre carried `{"home":2,"away":1}` beside `score_home 2 score_away 0` on `2026-12-13|19:00|ys:9826|ys:10260` (Crystal Palace, screen 2-0, tick 2-1, minute 74 vs 84). The flat pair now moves with the object it was derived from, and `minute`/`status_note` move with the tick when it has one. Only `worker.js` changed; six module hashes match the pulled payload | `8e8c96c9efddbe0d` |
| 2026-12-13T20:43:23Z | publisher | the-pace-counts-the-live-rows-it-serves: `detailTick` paced itself from rows whose `status365` was LIVE/HT while the idle guard used `status365 || status`, so the served document's seven live rows were read 31.9 s apart - the pace of two - and a live row could sit past the app's 120 s gate. One definition of live, and `live_n` on `/debug`. Only `worker.js` changed; six module hashes match the pulled payload | `c8c5f130482a7a70` |
| 2026-12-13T20:48:30Z | publisher | the-pace-counts-the-rows-it-reads: the pace counted rows still marked live with no read for hours - `/debug` read `live_n` 13 while the document served 7, the gap was set for thirteen and the oldest served row sat at 145 s (app gate 120 s). The pace now counts live rows read in the last hour, the idle guard's own definition; `/debug` publishes `live_n` and `live_n_all`. Only `worker.js` changed | `c144423a070bae66` |
| 2026-12-13T23:50:05Z | publisher | two-conditions-and-no-unknown: a row is live only if its last read is under 30 min old AND its kickoff under 210 min, a live claim ends on the kickoff bound and not on the read, UNKNOWN is never published (4 rows became `finished` with `score_stale`, 2 left the document, 0 published), and a challenge pause is a ladder of 30 s/1/2/4/8 min capped at 8 instead of 12 h. Deployed from `origin/main` at `bc28533bb`; BUILD bumped at deploy time; pulled back byte for byte, all six module hashes match the upload. |
| 2026-12-14T00:17:44Z | publisher | the-finished-word-belongs-to-the-document: the word a row is retired with belongs to the document (`FT` in `live_ticks`, `finished` in `match_live`), a `match_live` row with no `status` reads its word from `match_status`, and the guard names the file it counted (`unknown_published_live_ticks` / `unknown_published_match_live`). Deployed from `origin/main` at `359129f04b`; BUILD bumped at deploy time; pulled back byte for byte, all six module hashes match the upload. |

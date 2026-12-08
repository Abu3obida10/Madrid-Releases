# Worker request: a hash per nested file in `/v1/files`

From: the feed-gate lane. To: the publisher (only the publisher deploys `worker/madrid-live.deployed`).
Asked for by main on 2026-12-08 17:05 EET. Nothing here is deployed by this lane.

## What it costs today

`scripts/check_served_matches_committed.py` compares every path the worker would answer with the committed file.
The route table answers 1,893 paths: 89 root files and **1,804 nested ones** (`match_details/` 1,263, `lineups/` 297,
`player_stats/` 244). Each nested path is one request to the worker, because `/v1/files` says nothing about them.

- before 2026-12-08: 1,893 requests a run, twice an hour = **90,864 a day**
- after the manifest change (`849c9ed`): the 89 root files are decided from one `/v1/files` request and only a
  disagreeing hash is fetched; the 1,804 nested paths still cost one request each, at hourly cadence =
  **~43,400 a day**
- with this change: **1 request a run, 24 a day**

The worker's plan allows 100,000 requests a day. At 43,400 this guard alone spends 43% of it, and every lane that
needs the worker competes with it. That is why the guard itself reads 429 and reports "not a pass".

## What the guard needs

In the `/v1/files` response, beside `files`, a `nested_files` array with one row per nested path the worker serves:

```json
{ "path": "match_details/2026_12_01_12_15_ys_165228_ys_133900.json",
  "served": "kv",            // kv | repo | live-route - where the bytes for this path come from
  "sha256": "…64 hex…",      // sha256 of the bytes a GET of that path returns, null when served is not kv
  "size": 12345,             // BYTES (TextEncoder().encode(text).length), not text.length
  "modified": "2026-12-08T14:49:10Z" }
```

Two rules that make it usable, and both are the same rule the root list already follows:

1. **`sha256` is the hash of what a request returns**, not of the store record. `live_route` and `repo` paths must
   not report the KV hash - the comment at v8.6 in the handler says exactly why (`match_live.json` sat in the store
   at a two-day-old size while `/v1/file` served the repo copy).
2. **A path the worker serves from the repo is listed with `served: "repo"`, not left out.** The guard then skips it
   without a request, because the worker reads the repo on the request and there is nothing that can drift. Omission
   would be read as "not served", which is a different claim.

`size` in bytes matters: Arabic JSON is not one byte per character, and a UTF-16 length compared with a file on disk
would disagree on every file that carries Arabic.

## Sketch

Inside the `if (p === "/v1/files")` handler, after the root loop builds `out` (the shape below is the shape already
used for roots; the KV read is the same `__lvLoad` the file route uses):

```js
// nested trees: one row per path under __LV_DIR_PATH, so a client can compare hashes locally instead of
// asking for 1,804 files. served says where the bytes come from; sha256 is the hash of what a GET returns.
const nested = [];
for (const tree of ["match_details", "lineups", "player_stats"]) {
  let cursor;
  do {
    const page = await env.<FILES_KV>.list({ prefix: tree + "/", cursor });   // <FILES_KV> = the binding __lvLoad reads
    for (const k of page.keys) {
      if (!__LV_DIR_PATH.test(k.name)) continue;
      const r = await __lvLoad(env, k.name);
      nested.push({ path: k.name, served: r ? "kv" : "repo",
                    sha256: r ? r.sha256 : null, size: r ? r.bytes : null,
                    modified: r ? r.updated_at : null });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
}
// ... and in the response object, beside files: out, add: nested_files: nested
```

If the three trees are served from the repo rather than KV (no records in the store), the same loop still answers the
question, with `served: "repo"` on every row and no hashes - that is enough for the guard to stop fetching them, and
it is one line of the sketch that matters most.

## How to accept it

```sh
curl -s "$WORKER/v1/files" | jq '{root: (.files|length), nested: (.nested_files|length),
                                   hashed: ([.nested_files[]|select(.sha256)]|length)}'
```

- `nested` should be 1,804 today (1,263 + 297 + 244), and it grows with the trees.
- every row served from KV carries a 64-character `sha256` and a byte `size`
- `curl -s "$WORKER/v1/files"` still answers 200 with `files` unchanged, so nothing that reads the root list breaks

## What this lane does when it lands

`check_served_matches_committed.py` reads `nested_files` in the same single request, compares each committed file's
sha256 locally, fetches only the paths whose hash disagrees, and the run costs 1 request instead of 1,807. Until then
the hourly cadence stays, and the rotating slice (150 nested paths a run, ~3,700 requests a day, a full sweep every
~12 hours) is the fallback main already approved.

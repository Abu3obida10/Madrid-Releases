# The madrid-live worker

`madrid-live.deployed` is the worker exactly as it runs today, taken from the Cloudflare API and
committed byte for byte. `madrid-live.meta.json` records when it was taken, the endpoint it came from,
its sha256 and the modules inside it.

## Why the file is not a tidy .js

The API does not return a single script. It returns multipart form-data with one part per module
(`rss.js`, then the rest), and that payload is what a deploy uploads. Re-formatting it into one .js file
would mean the repo file and the deployed payload could differ while both look right, which is the
failure this file exists to prevent. So it is stored as the payload, unmodified.

## Deploy rule (owner, 2026-12-08)

1. Start from this file, never from a local copy someone happens to have.
2. Edit the module that needs the change inside it.
3. Deploy the result with the Cloudflare API token in the vault, then take a fresh copy from the API and
   commit it here with an updated `madrid-live.meta.json`.

Only the publisher deploys this worker. Any other lane that needs a change sends a patch; it does not
deploy. A fix that disappears in the next deploy from an older local copy is worse than no fix, because
nobody goes looking for it again.

## Deploys

| when (UTC) | by | change | payload sha256 |
|---|---|---|---|
| 2026-12-07T23:49:57Z | publisher | cycle_stamp + match_live stamps (`cycle_stamp.json` joins `__REPO_FRESH`; `match_live` keeps its own `updated_at` and adds `served_utc`/`derived_at`; repo-fresh `x-published-at` no longer falls back to the request clock) | see meta |

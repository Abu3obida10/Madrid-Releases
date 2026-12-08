# pipeline/ - the kickoff_map build

This tree is the schedule lane's build, ready to run in an Action. Nothing here needs a sandbox, a
credential, a browser or a device: it reads public day pages, writes JSON, and exits non-zero when a
source does not answer with a day page.

The scripts run from this directory. `out/` is state and is committed. The published file goes to the
repo root, not from here.

## Scripts (no state, safe to read)

| file | what it does | what breaks without it |
| --- | --- | --- |
| `cycle_all.py` | the entry point: fetch, then build, then archive, then cross-check | nothing runs |
| `cycle.py` | FilGoal day pages, four dates, Cairo times | no first source |
| `p3.py` | the FilGoal page parser (and an unused ysscores list parser) | cycle.py cannot parse |
| `arb.py` | arbkoora day pages, four dates, GMT | no second source; every verdict falls to single_source |
| `window.py` | the window: today..today+3 Cairo, in one place | the window would have to be typed into six files again |
| `compare_arb.py` | prints the FilGoal-vs-arbkoora time differences | the disagreement record goes quiet |
| `build_merge.py` | merges FilGoal rows with the published channel file, applies overrides | no rows at all |
| `dedupe.py` | collapses duplicate fixtures from one source | the map doubles fixtures |
| `unk.py` | names the rows with no channel | channel coverage numbers go missing |
| `reconcile_live.py` | joins the map to the publisher's match_live.json | no match_key, no status, no score |
| `kickmap.py` | the three-state verdict, the ledgers, ruler_history, the atomic write | no kickoff_map.json |
| `xcheck.py` | the final cross-check print | nothing fails, but the pass is unreadable |
| `freshcheck.py` | how stale the two published input files are | staleness of the inputs is invisible |
| `test_null_guards.py` | 17 checks over injected broken shapes; exits non-zero on failure | a bad parse could publish |

## State beside the scripts (committed, the build reads and rewrites these)

| file | what it is | what breaks without it |
| --- | --- | --- |
| `fg_all2.json` | last good FilGoal read, 173 rows | a failed FilGoal pass has nothing to fall back on and the pass dies |
| `ak_days.json` | last good arbkoora read, four days, 641/536/90/121 rows | same for the second source |
| `mc_live3.json` | last good copy of the published match_channels.json | channels vanish from every row when the fetch fails |
| `ml_live.json` | last good copy of the published match_live.json | no status, no score, no match_key |
| `channel_fill.json` | the commentator lane's file, as last read | commentator data disappears |
| `ys_list_links2.json` | the ysscores match-id map | match ids cannot be resolved |
| `ys_check1.jsonl`, `ys_check2.jsonl` | the recorded ysscores JSON-LD page reads (21 reads, 2026-12-04) | the "plain ysscores agreement has a read at that minute" check has nothing to check against |
| `fg_all2_meta.json` | when the last FilGoal read happened and how many rows | the freshness of the first source is unrecorded |

## State under `out/` (committed)

| file | what it is | what breaks without it |
| --- | --- | --- |
| `kickoff_confirmed.json` | 208 confirmed minutes | a source tidying up after full time demotes confirmed rows, and the counts move for no reason |
| `postponed_ledger.json` | postponed fixtures and their original slot | postponed matches leave the feeds and disappear from the record entirely |
| `added_rows.json` | fixtures this lane added by hand | those fixtures leave the map |
| `kickoff_overrides.json` | kickoff corrections with their evidence | corrected kickoffs revert |
| `name_overrides.json` | opponent-name corrections with their sources | wrong names return |
| `name_spelling_overrides.json` | the Arabic spellings the owner settled | أورلاندو بايرتس reverts to أورلاندو بايرتس/بايرتس mixed |
| `kickoff_conflicts.json` | the conflict record with both values | disputes become invisible |
| `schedule_merge_dec4_7.json` | the merge output, kept as a recorded input for the test | the test cannot run on a fresh checkout before the first build |
| `live_recon.json` | the live join output, kept for the same reason | same |
| `archive/` | one JSON per build, newest 72 kept | ruler_history and every kickoff change note lose the build they compare against |

`archive/` holds 12 builds today (2.6 MB). At 24 builds a day, 72 builds is three days and about 15 MB.
Older builds belong in a workflow artifact, not in git: 30 days would be 149 MB, a year 1.77 GB.

## What it needs from the runner

- `python3` 3.11 or newer, standard library only, plus `curl` (the two raw.githubusercontent fetches).
- No secrets for the build itself. The publish step needs `contents: write`.
- Network egress to `www.filgoal.com`, `www.arbkoora.com`, `raw.githubusercontent.com`,
  `api.github.com`. All four answered a GitHub runner on 2026-12-06 (FilGoal 200 / 23 blocks / 84
  rows, arbkoora 200 / 641 fixture links / 1,282 team spans).

## Environment

- `MAP_WINDOW_FIRST` pins the first day (the test sets it to 2026-12-05 so its recorded inputs match).
- `MAP_WINDOW_START_OFFSET` moves the first day off today: `0` is today..today+3, `-1` keeps yesterday
  in the file (yesterday..today+2). This is the one product decision left open, and it is one line in
  the workflow.
- `MAP_WINDOW_DAYS` sets how many days the window holds, today included. Default `4` (today..today+3,
  what the pinned tests recorded). The workflow sets `8` so the map covers the same span
  `scripts/ys_day_fixtures.py` reads (`--days 8`); below `1` the build stops rather than publishing an
  empty window.

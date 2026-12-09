# A reader that has not read its source is not healthy

Owner 2026-12-08. Written after the third time the same defect showed up in one night.

## The defect

Every lane reports the health of the *work it did*, never the health of the *read that should have happened*.
So a lane whose source fetch failed keeps its last good file, exits zero or warns, and the health line reads ok.
The file is fine. The data in it is stale. Nothing says so.

Three sightings, same shape:

1. The news health field said `ok: true` while two desks were down, because it judged the file it had written,
   not whether the desks had answered.
2. A gate judged a stale file and passed it, because "valid" was asked of the bytes, not of their age.
3. The day-listing reader (scripts/ys_day_fixtures.py, added 2026-12-07) stopped regenerating its layer at
   2026-12-07T11:47Z while refresh-live completed successfully three times the next morning. The workflow treats a
   failed fetch as a warning by design, so the lane looked healthy with a dead source read. The centre kept
   serving rows from an eighteen-hour-old layer and nothing in the run said so.

## The rule

Every reader writes the time it last read its source, in the file it writes:

    "source_read_at": "2026-12-08T03:41:00Z"      # the last successful read, never the write time
    "source_read_ok": true|false                   # the last attempt's outcome

Health fails, it does not warn, when either:

* `now - source_read_at > stale_after_hours`, or
* `source_read_ok` is false for the most recent attempt.

`stale_after_hours` is a number in a config file next to the limits the feed gate already reads
(`scripts/feed_gate/limits.json`), per feed, never a judgement made in code:

    "match_channels.json": {"source_read_stale_after_hours": 3}

## Why a number and not a judgement

A judgement ("looks fresh enough") is what let all three sightings through. A number can be tested, printed in the
run page, and argued about once instead of every cycle. It also gives the gate something to fail on that does not
depend on anyone remembering to look.

## What it does not do

It does not retry, and it does not fix the fetch. It makes a dead source read visible in the same place the app's
health is already read, which is the part that was missing.

## Known files with no writer (2026-12-09)

Owner 2026-12-09 (parent): three files are read as evidence by `scripts/build_match_details_feed.py` and have no
producer anywhere in this repo. No script writes them, no workflow names them, and `git log` shows one commit each
(`bf1d9335`, the flattened snapshot) and nothing since. These are not stale in the sense this note usually means - a
reader that failed and kept its last good file. Nobody has ever refreshed them.

Their age is published: `source_stamps` in `match_details/index.json`, and `checked_at_utc` /
`read_verified.read_at_utc` on the match documents carry the file's own stamp, not the build time. Measured on the
served feed at 2026-12-09: `checked_at_utc 2026-12-07T23:31:47Z` and `read_verified.read_at_utc 2026-12-08T01:40:00Z`.
So the published claim says the true age. What is missing is anything that fails on it.

They are recorded here rather than in `source_read_stale_after_hours`, because a 24-hour limit on a file with no writer
is a gate that is red forever, and a gate that is always red hides the next red.

| file | readers | writer | age at 2026-12-09 | what its age decides |
|---|---|---|---|---|
| `data/fotmob_cited_ids.json` | `build_match_details_feed.py:2778` | none | 2 days (`generated_at 2026-12-07T23:28:43Z`) | `withhold_contradicted_block`: a stats block is withheld when its citation names another match. The class of every cited id comes from this file. |
| `data/ys_citation_reads.json` | `build_match_details_feed.py:2772`, `tests/test_build_match_details_feed.py` | none | 1 day (`read_at_utc 2026-12-08T01:40:00Z`) | `read_verified` on every ysscores source: this is what turns a url built from an id into a page that was read. |
| `ys_match_page.json` | `build_match_details_feed.py:2779,2848`, `make_state.py` | none | 4 days (`ingested_at 2026-12-05T12:33:12Z`) | the ysscores match page block (round, venue, referee); published in `source_stamps` of the details index. |

### The writer each one needs

* `ys_match_page.json` and `data/ys_citation_reads.json` both need a page actually read: the first is a match page
  block, the second is a per-url read result. The details build cannot invent either, so the lane that fetches
  ysscores pages has to write them, and that is a producer outside this build.
* `data/fotmob_cited_ids.json` is a class over ids the tree already holds: every cited FotMob id is in
  `data/fotmob_match_ids.json`. It can be rebuilt inside the build that reads it, so the reader becomes the writer,
  provided the page behind each id is read rather than the map consulted. If it cannot be rebuilt that way, it has to
  leave `withhold_contradicted_block` instead of being read forever.

## A key shape that turns "tried and failed" into "never tried"

Owner 2026-12-09 (parent): `data/fotmob_id_fixes.json` carries one record keyed
`2026-12-04|12:45|h2dd7acbe|h5ec90146` - `h` and eight hex digits per side, a hash of the team pair, where every other
record uses the `ys:` composite. It is a tombstone: `status no_team_ids`, no id, no evidence, written when the
resolver could not find the two team ids.

The fixture it belongs to is served (عجمان v يونايتد إف سي, finished, `fotmob_id: null`). A reader that looks the row
up by its `ys:` composite key does not find the tombstone, so the row reads **never tried** where the truth is
**tried and failed**. That is a state difference, not a number: it decides whether the next pass spends a read on the
fixture at all. Until the shapes agree, a record keyed by a hash says nothing about the composite key it mirrors.

## `team_stats.json`: no writer, the live team numbers are in `match_team_numbers.json`

Owner 2026-12-09 (parent 12:12): no writer. Last build 2026-12-06T01:16:35Z (commit `06c6918c4`); no script in
`scripts/` builds it and no workflow runs one. The app does not read it (`grep team_stats` over the app source: 0).
The live team numbers are `match_team_numbers.json`, built every 30 minutes by `refresh-team-numbers.yml`. The file
is recorded as dead, not removed: `build_player_stats.py`, `audit_unkeyed.py`, `centre_legacy_map.py` and
`make_state.py` still name it, and deleting a published file is the owner's call.

## `lineups_index.json`: written every cycle, read by nothing

Owner 2026-12-09 (parent 13:00): recorded as dead, not removed - deleting a published file is the owner's call.
The app reads `expected_lineups.json` and only that: `feature/lineups/LineupsSection.kt:120` (the asset name), `:235`
(cache, then fetch), and `ui/screens/MatchDetailScreen.kt:1243` (the same repository). `lineup_type` is read nowhere:
the screen decides a lineup exists from `home.starters` / `away.starters` being non-empty, and `grep lineups_index`
over 152 Kotlin files returns nothing.

So the index is written, published and pushed with no reader: `refresh-lineups.yml` rebuilds it every ~9 minutes
(`index_lineups_window.py --write`), it is in that lane's `git add`, and `file_manifest_guard.py` counts it as a
served file. Measured on the served copy at 2026-12-09: 589 entries, `updated_at 07:35:12Z`, `lineup_standard 319`,
`predicted 26` - while `expected_lineups.json` held 53 fixtures with both sides' starters parsed. The index counts 26
predicted because a live read does not write a shard under `lineups/`: that directory carried 0 files for
`2026-12-10` and 1 for `2026-12-09`. The half-count is real and is not corrected here; a file nothing reads does not
need a right count before it needs a reader or a decision.

Its `updated_at` is a content stamp, not a read time: `index_lineups_window.py:392` keeps the marker when the
comparable content is unchanged and prints `nothing added`. An hours-old stamp there means hours without a new entry,
never a stopped writer.

Not connected: the app already has a working path to the same fact, and a second source for one fact is the shape
this note exists to close.

## A moving `updated_at` is a content stamp, not a read time

Measured 2026-12-09 on a temporary copy of `match_stats.json` (the published file was not touched), through
`feed_stamp.save_feed`, the writer `build_match_stats.py` ends with: the same body written again returns
`changed False` and keeps `updated_at 2026-12-09T05:06:09Z`; one field added to one row returns `changed True` and
moves it to the clock of that write. So `updated_at` on `match_stats.json` is the time of the last content change.
`refresh-stats` ran every ~20 minutes and succeeded through the same hours (six runs 08:32Z to 10:00Z), so
"7 hours" there is seven hours without a change in the body, and the file carries no stamp that says when it was last
read. A reader that finds nothing new is indistinguishable, from the file alone, from a reader that is not running.

## `team_blocks/`: written by `build_match_details.py --teams-only`, rebuilt once a day by `refresh-lineups`

Owner 2026-12-09 (parent 12:26): until today no workflow rebuilt these blocks. The only workflow that runs
`build_match_details.py` is `refresh-lineups.yml`, and it passes `--skip-teams`, so the last rebuild was a manual one
on 2026-12-06 (`477f2052a`) and every change to the block writer froze the moment it was pushed. `refresh-lineups`
now rebuilds them when `team_blocks_index.json`'s `updated_at` is more than 24 hours old: 410 pages, about 75 seconds,
one read per team, and the blocks are kept across the lane's push retries. `state.json`'s `teams` entry is written by
the same run, after the rebuild, so it describes the index that run publishes.

## `data/fotmob_match_ids.json`: a writer that exists and has not fired since it was fixed

Owner 2026-12-09 (parent 12:34): recorded, not removed - deleting a published file is the owner's call. Measured on
HEAD: `generated_at 2026-12-07T23:31:47Z`, 796 ids. Readers: `build_match_details_feed.py` (`ID_MAP_FILE`, the load at
2761, the stamp it publishes at 3794), `build_match_h2h.py:258`, `build_match_stats.py:837`.

The writer is `id_map_should_write` in `build_match_details_feed.py:2461`, live since `762f536ef` (patch 0060, pushed
2026-12-09): before it the write asked `resolved_now and write`, so a build that filled the map from
`data/fotmob_id_fixes.json` and resolved nothing of its own wrote nothing and the merge died with the process. So the
file is not the `team_stats.json` shape (a file nobody writes); it is a file whose writer has not had a build to fire
on since it was fixed. The stamp to watch is the one it publishes, `fotmob_match_ids.json` under the details feed's
own freshness block: if it stays at 2026-12-07 while the details lane runs, the condition is wrong, not the reader.

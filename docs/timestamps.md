# Timestamps: what a stamp inside a file means, and how to read "last written"

Owner 2026-12-09 (parent 13:56Z, after three files in one day raised false staleness alarms).

A stamp inside a published file does not always mean "this file was written at that time". Some files are
rewritten on every run whether or not anything changed; some are only rewritten when their content changed. If you
check freshness against the wrong one you get a false alarm, and a false alarm teaches people to ignore the check.

**Read "last written" from the commit history, not from a field inside the file.**

    git log -3 --format='%h %ci %s' -- match_stats.json

That answers "when was this file written" with evidence nobody can disagree with. A field answers a different
question, and this page says which one.

## The two kinds of stamp

| Kind | Means | Moves when |
|---|---|---|
| content stamp | the file's content changed | a row, a score, a name actually changed |
| read stamp | a run looked at the source | every run that completed, changed or not |

## Per file, measured 2026-12-09

**`match_live.json` is an input, not a display surface.** Nothing the app draws comes from it: the launcher reads
`match_center.json` and `live_ticks.json` (`MatchRepository.kt:43` calls it deprecated and does not touch it). What
reads it are the builders - `scripts/build_match_center.py:83-89` takes referee, stadium, commentator, status and
score from its rows, `pipeline/kickmap.py:245-252` joins its status and score into the kickoff map, and
`scripts/build_crests.py:87` reads its ys team ids. So it must keep being published, and a measurement taken on it
is a measurement of an input: names and statuses in this file do not reach the screen, and a defect found here is
not a defect the owner can see.

| File | Field | Kind | Evidence |
|---|---|---|---|
| `match_live.json` | `updated_at` | **content** | `scripts/live_from_lane.py:744-752` keeps `updated_at` at "the content changed" and gives the body to `save_feed` without the read. In the repo copy at 11:56Z `updated_at` read `11:07:19Z` while `rows[].read_at_utc` read `11:56:16Z` - both correct, different questions. |
| `match_live.json` | `rows[].read_at_utc` | **read** | per row, the moment that row's page was read. This is the field to measure freshness with. |
| `match_stats.json` | `updated_at` / `updated` | **content** | `scripts/build_match_stats.py:1735` writes through `feed_stamp.save_feed` (`scripts/feed_stamp.py:71-90`: the marker moves "if and only if the content changed"). Measured: the stamp sat at `05:06:09Z` through green `refresh-stats` runs at 11:13Z, 11:26Z and 11:41Z while no row changed. The file itself was last rewritten at `07:43:20Z` by a rekey commit (`scripts/rekey_match_stats.py:150` writes the JSON directly), so on this file the stamp can be older than the last write. |
| `live_ticks.json` | `generated_utc` | **read** | rewritten every mirror run: the repo copy carried `11:52:07Z` while the mirror commits every ~3 minutes. |
| `live_ticks.json` | `served_at_utc` | **read** | the moment the worker composed the response. |

## The rule

1. **"Last written" = the last commit that touched the file.** Not a field.
2. **A content stamp that looks old is not evidence of a dead writer.** Check the workflow's recent runs before
   calling a file stale: a green run that changed nothing leaves a content stamp where it was.
3. **A stamp is not even a reliable "last written".** A tool that rewrites the file directly can leave the stamp
   behind (`match_stats.json` above: stamp `05:06:09Z`, last write `07:43:20Z`). The commits are the only record
   that covers every writer.
4. **A writer is alive when its workflow has recent successful runs**, not when a file's stamp moved.
5. **Name the level you measured at.** "The file has not changed since 07:43Z" and "the file was not read since
   07:43Z" are different claims; say which one the number supports.

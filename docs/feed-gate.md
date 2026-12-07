# The feed gate

`scripts/feed_gate/validate_feeds.py` checks the JSON files the launcher reads, every push, and
writes `health/health.json`. It is standard library only and runs in about a second.

    python3 scripts/feed_gate/validate_feeds.py --dir . \
        --health health/health.json --baseline health/baseline.json

Exit 0 = ok, 1 = a check failed, 2 = coverage regressed against the baseline.

## What it blocks and what it only reports

| severity | meaning | examples |
| --- | --- | --- |
| **error** (fails the run) | something wrong reaches a screen | a file whose content changed since the last run while its stamp stayed identical, a stamp later than the commit that carries the content, em/en dash where a value belongs, `غير معروف` or `unknown` or `-` or `N/A`, empty string instead of null, duplicate match key, timestamp that does not parse or falls outside the window, score/minute/shirt that is not an integer in range (a `-1` goal), a stat that is a number in one row and `"59%"` in the next, a crest or photo that is not an http(s) URL, a crest URL that does not answer with an image, a broadcast frequency that is not in `channels_frequencies.json` for that channel, a channel name that does not resolve, a builder template leaked into a line (`• [ ]`) |
| **metric** (fails only when it gets worse than the baseline) | a backlog, not a bad refresh | past matches with no score, empty `stats[]` sections, team ids with no crest, headlines cut with an ellipsis, stale statuses |
| **warning** | freshness and prose | a stamp older than the file's allowance, a dash used as punctuation inside a note or a headline, a file that is announced but not published |

Two calls worth knowing:

* A dash in **prose** (a `note`, a `rule`, a news headline) is punctuation and only warns. A dash in
  a **rendered field** (channel, team, competition, score, name) is a missing value and fails.
* `null` is how this pipeline says "not announced". A placeholder string, an empty string, or a `-1`
  is not `null` and fails.

## Files checked

`match_center.json`, `match_stats.json`, `match_satellite_verified.json`, `team_crests.json`,
`crests_by_id.json`, `live_ticks.json`, `news.json`, `player_names_ar.json`,
`channels_frequencies.json`, `expected_lineups.json`, `match_details/index.json`,
`competition_standings.json`, `competition_scorers.json`, `satellites.json`, `match_scorers.json`.

`competition_assists.json` is not a file: assists live inside `competition_scorers.json` as
`competitions[].assists`, and that list is checked with the scorers.

`match_satellite_verified.json` is in the list because it is the only served file that carries a
per-match frequency; the frequency rule cannot be checked without it. `crests_by_id.json` is in the
list because it is the file the app reads for crests. `expected_lineups.json` is announced but not
published yet: absent is reported, not fatal, until the file lands (then delete `required_present`
from its entry in the registry).

## The frequency rule, and why it is split

A served frequency can be wrong in three different ways, and they are not the same size of problem:

| check | severity | meaning |
| --- | --- | --- |
| `frequency_not_in_file` | error | no channel in `channels_frequencies.json` carries that transponder at all |
| `frequency_on_other_channel` | warning | the transponder is in the file, under another channel: an attribution difference between two of the owner's files, not an invented number |
| `satellite_position_drift` | warning | same satellite, same frequency, different position string (Eutelsat 7 West A served at 7.0W where the file records 7.3W) |
| `transponder_unsourced` | error | a transponder in the frequency file with an empty `sources` list: published with no provenance |
| `frequency_missing` | error | the frequency file does give that channel a sourced transponder, and the served row carries no frequency: the number was knowable and is absent |
| `channel_no_sourced_transponder` | warning | the frequency file lists no transponder with provenance for that channel (MBC, «بي إن سبورت» unnumbered), so no number may be published there and the gap is in that file |
| `frequency_precision_drift` | warning | the served number is the file's own transponder written to another precision (12131.2 served where the file reads 12130), so the carrier matches and only the rounding differs |
| `channel_id_drift` | warning | the broadcast resolves by name but its `channel_id` is not the one the file uses (`thmanyah` against `thmanyahapp`) |

Satellite names are normalised before the comparison (`Arabsat Badr 8` = `Badr 8`, `Es'hail 2` =
`Es'hail-2`, vendor prefix dropped), because comparing the raw strings shows one spacecraft as two.

A broadcast resolves to its channel by `channel_id` first, then by name through `channel_ar`,
`aliases_ar` and `ledger_name`, so a row that prints `ON Sport` where the file prints `أون سبورت`
is the same channel. An app or terrestrial platform carries no transponder by rule (`kind` in the
frequency file), so a missing frequency there is skipped rather than failed. A line with an empty
`sources` list is not publishable, so its absence on a served row is not a defect either: only a
sourced line makes a number knowable. Two numbers on the same satellite within 1.5 MHz are treated
as one carrier, because transponders sit 5 MHz or more apart and only the written precision differs.

## A stamp that does not move

A file can change without saying so. On 2026-12-07 the served `match_channels.json` changed its
content while `updated_at` stayed at exactly `2026-12-07T00:14:06Z`, `announced` went from 273 to
279 under an unchanged marker, and every consumer caching on that marker was silently wrong. A
freshness check that trusts the stamp inherits the stamp's lie, so the gate checks the stamp against
the bytes instead.

Each run records, in `health/history.json`, every file's `sha256` and its stamp value. The next run
compares: if the bytes differ from the previous run while the stamp reads exactly the same, the file
is failing `stamp_frozen` (an error, not a warning), because the one thing it is telling the reader
about itself is untrue. If the bytes moved and the stamp moved with them, there is nothing to say.

The opposite lie is checked too, and it is the one nobody looks for: a stamp later than the content
it describes. In a git checkout the gate reads the commit that last changed each file and fails
`stamp_ahead` when the stamp sits more than ten minutes after it, because a file cannot have been
written after the commit that carries it. Files with uncommitted changes are skipped, since a stamp
ahead of the last commit is normal while a file is still being written, and a directory that is not
a checkout skips the check entirely.

Two limits worth knowing. A file with no stamp at all cannot be checked this way (`crests_by_id.json`
carries none), and the first run after a fresh history has nothing to compare against, so the check
starts on the second run. Re-fetching is still the only honest answer to a file you do not trust:
this catches a frozen stamp after the fact, it does not prevent one.

## The lineup shards

`lineups_YYYYMMDD.json` is checked as one group, `lineups_shards`, for the seven days from today (Africa/Cairo). It fails
on `shard_window_missing` (a day in the window has no file), `shard_behind_index` (the shard's `index_updated_at` is older
than `lineups_index.json`'s `updated_at`, so it was built from a stale index), `shard_state` (a `standard` match with no
lineup, or any other state carrying one), `shard_counts` (the counts do not equal the matches by state) and `shard_date`
(the date inside the file is not the one in its name), `shard_dead_key` (a match whose key `match_center.json` no longer carries). `shard_state` also fails a `predicted` match whose `predicted` block carries no XI, and any other state carrying one. Past days are not checked. The check lives in
`check_lineup_shards` and is covered by `tests/test_lineup_shards.py`.

## The fail lines, and where they come from

Every number in `limits.json` was measured against the last six commits of each file
(2026-12-06 19:21Z to 2026-12-07 00:30Z), by running this same script over those versions.

| what | measured spread | fail line |
| --- | --- | --- |
| records | live_ticks 154..160 (4%), match_center 405..406, match_stats 367, team_crests 742, news 40 | 15% plus a 25-row floor |
| complete ratio | flat: match_center 0.941, match_stats 0.997, live_ticks 1.0 | 0.02 |
| empty stats sections | match_stats 0.183..0.194 (0.011) | 0.03 |
| past matches without a score | match_center 0.292..0.294 (0.002) | 0.03 |
| truncated headlines | news 0.200..0.325 (0.125: one headline is 2.5% of the file) | 0.15 |

## Accepting a baseline or a backlog

* Re-baseline only on a green run. A baseline taken from a run that is red makes that state the
  reference, and every later run is then measured against a defect. The tool enforces it:
  `--update-baseline` refuses to write when the run is not green, says so, and leaves the previous
  baseline byte for byte untouched. The escape hatch is `--force-baseline`, for a defect that has
  been accepted on purpose, and the baseline's own note records that it was used, so a forced
  baseline can never be read as a clean one.
* Re-baseline after a deliberate change: run the workflow by hand with `rebaseline: true`, which
  passes `--update-baseline`. The written file records when it was accepted, against which commit,
  and the counts of the run that was accepted (files, errors, warnings, regressions), so a jump in
  coverage can be read back to the run that caused it without asking anyone.
* `health/history.json` keeps the last 50 runs (commit, verdict, per-file records, complete ratio and
  metric ratios). It is appended on every run and committed with `health/health.json`, so a slow
  drift is visible without reading git history.
* Acknowledge a backlog you have decided to live with, without turning the check off:
  `limits.json` → `allow` → `{"file.json": {"check_name": <count>}}`. The check passes while the
  count stays at or under the allowance and fails as soon as it grows. The health file records the
  allowance next to the count so it stays visible.

## Where `limits.json` is read from

The file is resolved as `limits.json` beside the script itself, not beside the feeds. A copy of the
validator run from anywhere else therefore reads nothing and falls back to the built-in limits, whose
`allow` list is empty. That made a correct tree fail once: same commit, same bytes, one run green and
one red, because only one of them could see the allowances.

Two things now prevent it. A run with no `limits.json` beside the script prints one line to stderr
naming the script, saying the built-in limits are in use and that the allow list is empty. And
`--limits PATH` names the file explicitly; a path that does not exist stops the run with exit 3
instead of quietly using the built-ins. `health.json` records `limits.limits_file` and
`limits.allow_files`, so two runs can be compared on the configuration they actually read.

When you compare two runs, compare the commit and the limits path as well as the verdict. Two
instruments agreeing only counts if they are reading the same configuration.

## Making it block the publish

The gate cannot stop a file from landing: `pub_api.py` pushes with a credential the workflow does
not have, and the workflow runs after the push. To block, run the same check in the publish step,
before `pub_api.py` pushes:

    python3 scripts/feed_gate/validate_feeds.py --dir . --no-http \
        --health health/health.json --baseline health/baseline.json || exit 1

`--no-http` keeps the publish path off the network; the URL sampling still runs in CI, where a
minute does not matter.

## Why `health/` and not the repo root

`scripts/make_state.py` counts every root `*.json` and reports an unregistered one as a fallback
warning; `scripts/file_manifest_guard.py` fails on a root data file the worker does not serve. A
`health/` subdirectory touches neither. `health/health.json` is committed by the gate itself, under
a `feed-gate:` commit message the workflow skips so it cannot start itself.
